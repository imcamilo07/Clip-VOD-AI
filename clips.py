"""Selección local de momentos destacados y revisión de clips de un VOD."""
import argparse
import contextlib
import functools
import hashlib
import html
import json
import math
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import editorial
import informe
import montaje
import random
from contexto import reference_length, speech_segments, preserve_speech

import numpy as np
from sklearn.ensemble import IsolationForest


def run(*args):
    return subprocess.run(args, check=True, capture_output=True).stdout


def probe(path):
    metadata = json.loads(run("ffprobe", "-v", "error", "-show_format", "-show_streams",
                              "-of", "json", str(path)))
    streams = metadata["streams"]
    if not any(s["codec_type"] == "video" for s in streams):
        raise ValueError("El archivo debe contener vídeo.")
    return float(metadata["format"]["duration"]), any(s["codec_type"] == "audio" for s in streams)


def features(path, duration, audio, offset=0):
    # One row per second. Decode incrementally to bound memory on long broadcasts.
    rows = np.zeros((math.ceil(duration), 4))
    def decode(options, size):
        with subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-ss", str(offset), "-i", str(path),
                               "-t", str(duration), *options, "pipe:1"], stdout=subprocess.PIPE) as proc:
            while block := proc.stdout.read(size):
                yield block
            if proc.wait():
                raise ValueError("FFmpeg no pudo leer el VOD.")
    previous = None
    for i, block in enumerate(decode(["-map", "0:v:0", "-vf", "fps=1,scale=32:18",
                                      "-pix_fmt", "gray", "-f", "rawvideo"], 576)):
        if i < len(rows) and len(block) == 576:
            frame = np.frombuffer(block, np.uint8).astype(float)
            rows[i, 0] = frame.std()
            rows[i, 1] = 0 if previous is None else np.abs(frame - previous).mean()
            previous = frame
    if audio:
        for i, block in enumerate(decode(["-map", "0:a:0", "-ac", "1", "-ar", "8000",
                                          "-f", "s16le"], 16000)):
            if i < len(rows):
                samples = np.frombuffer(block, "<i2").astype(float)
                rows[i, 2:] = np.sqrt(np.mean(samples ** 2)), np.abs(samples).max()
    return rows


def ranked_ranges(rows, duration, length, count, minimum=0, segments=(), terms=frozenset(), details=None, experiment=0, bonuses=None, seed=42):
    width = min(length, duration)
    last = duration - width
    starts = sorted(set([*range(0, math.ceil(last), max(1, length // 4)), last]))
    windows = [rows[int(s):math.ceil(s + width)] for s in starts]
    vectors = np.array([np.r_[w.mean(axis=0), w.max(axis=0)] for w in windows])
    model = IsolationForest(n_estimators=80, random_state=42)
    rarity = -model.fit(vectors).score_samples(vectors)
    activity = vectors[:, [1, 2]]
    active = ((activity - activity.min(axis=0)) / np.maximum(np.ptp(activity, axis=0), 1)).mean(axis=1)
    selected = []
    scores = (rarity + .35 * active) / 1.35
    if segments:
        cursor = 0
        active_segments = []
        for i,start in enumerate(starts):
            active_segments = [s for s in active_segments if s["end"] > start]
            while cursor < len(segments) and segments[cursor]["start"] < start+width:
                if segments[cursor]["end"] > start:
                    active_segments.append(segments[cursor])
                cursor += 1
            audio = windows[i][:,2]
            reaction = float((audio.max()-audio.mean()) / max(1,audio.max()))
            scores[i], metrics, caption = editorial.signals(start,start+width,active_segments,terms,scores[i],reaction)
            cats = informe.categories(" ".join(s["text"] for s in active_segments))
            bonus = max(((bonuses or {}).get(c,0) for c in cats),default=0)
            scores[i] = min(1,scores[i]+bonus)
            if details is not None:
                metrics.update(categorias=cats,bono_resultados=bonus)
                details[start,start+width] = (metrics,caption)
    for i in np.argsort(-scores, kind="stable"):
        if scores[i] < minimum:
            break
        start = starts[i]
        if all(start + width <= a or start >= b for a, b, _ in selected):
            selected.append((start, start + width, float(scores[i])))
            if len(selected) == count:
                break
    quota = int(len(selected)*experiment/100+.5)
    if len(selected)==1 and seed!=42:
        quota = int(random.Random(seed).random()*100 < experiment)
    if quota:
        original = selected[:]
        selected = selected[:-quota]
        pool = [i for i in range(len(starts)) if scores[i]>=minimum and
                all(starts[i]!=a for a,_,_ in original)]
        random.Random(seed).shuffle(pool)
        for i in pool:
            a,b = starts[i],starts[i]+width
            if all(b<=left or a>=right for left,right,_ in selected):
                selected.append((a,b,float(scores[i])))
                if details is not None:
                    m,cap = details.get((a,b),({"audiovisual":float(scores[i])},""))
                    m["experimental"] = True
                    details[a,b]=m,cap
                if len(selected)==len(original):
                    break
        if len(selected)<len(original):
            for a,b,_ in selected:
                if details is not None and (a,b) in details:
                    details[a,b][0].pop("experimental",None)
            selected = original
    return sorted(selected)


def candidate_batch(db, source, rows, duration, length, count, minimum, contextual, speech=None, selection_key=None):
    details = {}
    segments = speech if speech is not None else (speech_segments(source.with_suffix(".asr.json"),duration) if contextual else [])
    if contextual:
        length = reference_length(db,length)
    experiment = db.execute("SELECT experiment FROM worker_control").fetchone()[0]
    bonuses = dict(db.execute("SELECT category,bonus FROM editorial_bonus")) if segments and informe.exists(db,"editorial_bonus") else {}
    seed = int.from_bytes(hashlib.sha256(str(selection_key or source.name).encode()).digest()[:8],"big")
    ranked = ranked_ranges(rows,duration,length,count,minimum,segments,editorial.topics(db) if segments else set(),details,experiment,bonuses,seed)
    adjusted = preserve_speech(ranked,[(s["start"],s["end"]) for s in segments],duration)
    final_details = {(a,b):details.get((old_a,old_b),({"audiovisual":score},""))
                     for (a,b,score),(old_a,old_b,_) in zip(adjusted,ranked)}
    for a,b in final_details:
        final_details[a,b][0]["subtitulos"] = [s for s in segments if s["end"]>a and s["start"]<b]
    return {(a,b):score for a,b,score in adjusted}, final_details


def select(rows, duration, length, count):
    return [(a, b) for a, b, _ in ranked_ranges(rows, duration, length, count)]


def preview(source, target, start, end, vertical=False):
    layout = ("scale=720:1280:force_original_aspect_ratio=decrease:force_divisible_by=2,"
              "pad=720:1280:(ow-iw)/2:(oh-ih)/2,setsar=1" if vertical else "scale=trunc(iw/2)*2:trunc(ih/2)*2")
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".clipvod-render-", suffix=".mp4") as tmp:
        run("ffmpeg", "-v", "error", "-nostdin", "-y", "-ss", str(start), "-i", str(source),
            "-t", str(end - start), "-map", "0:v:0", "-map", "0:a:0?", "-vf",
            layout, "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-preset", "veryfast", "-c:a", "aac", "-movflags", "+faststart", tmp.name)
        # Keep the temp name for its context manager while publishing atomically.
        os.link(tmp.name, target)


@contextlib.contextmanager
def database(folder):
    with contextlib.closing(sqlite3.connect(folder / "clips.sqlite", timeout=30)) as db, db:
        db.row_factory = sqlite3.Row
        db.executescript("""
          CREATE TABLE IF NOT EXISTS stream_superseded(clip INTEGER PRIMARY KEY,replacement INTEGER NOT NULL);
          CREATE TABLE IF NOT EXISTS worker_control(id INTEGER PRIMARY KEY,paused INTEGER,experiment REAL);
          INSERT OR IGNORE INTO worker_control VALUES(1,0,20);
          CREATE TABLE IF NOT EXISTS job_status(source TEXT PRIMARY KEY,seconds REAL,total REAL,status TEXT,updated TEXT);
          CREATE TABLE IF NOT EXISTS edit_recipes(clip INTEGER PRIMARY KEY,original INTEGER,mode TEXT,
              width INTEGER,title TEXT,cues TEXT);
          CREATE TABLE IF NOT EXISTS decision_notes(decision INTEGER PRIMARY KEY,note TEXT);
          CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY, auto INTEGER NOT NULL);
          INSERT OR IGNORE INTO settings VALUES (1,0);
          CREATE TABLE IF NOT EXISTS review_policy(id INTEGER PRIMARY KEY, threshold REAL NOT NULL);
          INSERT OR IGNORE INTO review_policy VALUES(1,0.60);
          CREATE TABLE IF NOT EXISTS decisions(id INTEGER PRIMARY KEY, clip INTEGER,
              previous TEXT, current TEXT, changed TEXT DEFAULT CURRENT_TIMESTAMP);
          CREATE TABLE IF NOT EXISTS candidate_evidence(clip INTEGER PRIMARY KEY, score REAL, signals TEXT, caption TEXT);
          CREATE TABLE IF NOT EXISTS revisions(parent INTEGER, child INTEGER UNIQUE);
          CREATE TABLE IF NOT EXISTS clips(id INTEGER PRIMARY KEY, source TEXT, name TEXT UNIQUE,
              start REAL, end REAL, state TEXT);
        """)
        db.execute("""CREATE VIEW IF NOT EXISTS review_examples AS
            SELECT d.id AS decision_id,d.clip,d.previous,d.current,d.changed,c.start,c.end,
                   r.parent AS original_clip,c.start-p.start AS start_adjustment,c.end-p.end AS end_adjustment,
                   e.score,e.signals,e.caption FROM decisions d JOIN clips c ON c.id=d.clip
                   LEFT JOIN revisions r ON r.child=c.id LEFT JOIN clips p ON p.id=r.parent
                   LEFT JOIN candidate_evidence e ON e.clip=coalesce(r.parent,c.id)""")
        yield db


def add(folder, source, ranges, content_digest=None, scores=None, details=None, connection=None, time_offset=0):
    source = source.resolve()
    stat = source.stat()
    source_key = ["sha256", content_digest] if content_digest else [str(source), stat.st_size, stat.st_mtime_ns]
    for start, end in ranges:
        identity = json.dumps([*source_key, float(start), float(end)])
        name = hashlib.sha256(identity.encode()).hexdigest() + ".mp4"
        target = folder / name
        if not target.exists():
            try:
                preview(source, target, start, end)
            except FileExistsError:
                pass
        with (database(folder) if connection is None else contextlib.nullcontext(connection)) as db:
            db.execute("""INSERT OR IGNORE INTO clips(source,name,start,end,state)
                SELECT ?,?,?,?,CASE WHEN auto=1 OR (auto=2 AND ? >= (SELECT threshold FROM review_policy))
                THEN 'aprobado' ELSE 'pendiente' END FROM settings""",
                       (source.name, name, start+time_offset, end+time_offset, (scores or {}).get((start, end))))
            if details and (start,end) in details:
                metrics,caption = details[start,end]
                db.execute("""INSERT OR IGNORE INTO candidate_evidence SELECT id,?,?,? FROM clips WHERE name=?""",
                           (scores[start,end],json.dumps(metrics),caption,name))


def panel(db, token):
    auto = db.execute("SELECT auto FROM settings").fetchone()[0]
    def form(fields, buttons):
        inputs = "".join(f'<input type="hidden" name="{k}" value="{v}">' for k,v in fields.items())
        note = '<label>Motivo (opcional) <input name="nota" maxlength="240"></label>' if 'id' in fields else ''
        return (f'<form method="post"><input type="hidden" name="token" value="{token}">{inputs}{note}'
                + "".join(f'<button name="action" value="{v}">{label}</button>' for v,label in buttons)
                + "</form>")
    modes = [('manual', 'Manual'), ('auto', 'Automática'), ('semi', 'Semiautomática')]
    threshold = db.execute("SELECT threshold FROM review_policy").fetchone()[0]
    body = f'<h1>Revisión de clips</h1><p>Aprobación de nuevos clips: <b>{modes[auto][1]}</b></p>'
    body += form({}, [mode for i, mode in enumerate(modes) if i != auto])
    body += (f'<form method="post"><input type="hidden" name="token" value="{token}">'
             '<label>Umbral audiovisual para el modo semiautomático '
             f'<input name="threshold" type="number" min="0" max="1" step="0.01" value="{threshold}"></label>'
             '<button name="action" value="threshold">Guardar umbral</button></form>')
    control=db.execute("SELECT paused,experiment FROM worker_control").fetchone()
    body += '<h2>Procesamiento</h2>'
    body += form({},[("resume","Continuar procesamiento")] if control[0] else [("pause","Pausar procesamiento")])
    body += (f'<form method="post"><input type="hidden" name="token" value="{token}">'
             f'<label>Exploración (%) <input name="percent" type="number" min="0" max="100" value="{control[1]:g}"></label>'
             '<button name="action" value="experiment">Guardar porcentaje</button></form>')
    for job in db.execute("SELECT * FROM job_status ORDER BY updated DESC LIMIT 20"):
        body += f'<p>{html.escape(job["source"])} · {job["seconds"]:g}/{job["total"]:g} s · {html.escape(job["status"])}</p>'
    body += '<p><a href="/referencias">Consultar referencias y estadísticas</a></p><details><summary>Historial de decisiones</summary>'
    for row in db.execute("""SELECT d.clip,d.previous,d.current,d.changed,n.note FROM decisions d
                             LEFT JOIN decision_notes n ON n.decision=d.id ORDER BY d.id DESC LIMIT 100"""):
        body += '<p>'+html.escape(f'Clip {row[0]} · {row[1]} → {row[2]} · {row[3]} · {row[4] or ""}')+'</p>'
    body += '</details>'
    for state, title in [('pendiente','Pendientes'), ('aprobado','Aprobados'), ('descartado','Descartados')]:
        body += f'<h2>{title}</h2>'
        clips = db.execute('SELECT * FROM clips WHERE state=? AND id NOT IN (SELECT clip FROM stream_superseded) ORDER BY id DESC',(state,)).fetchall()
        if not clips:
            body += '<p>Sin clips.</p>'
        for clip in clips:
            key = clip['id']
            body += (f'<article><h3>{html.escape(clip["source"])}</h3><p>{clip["start"]:.1f}–{clip["end"]:.1f} s</p>'
                     f'<video controls preload="none" src="/video/{key}"></video>')
            caption = ""
            subtitle_lines = ""
            evidence = db.execute("SELECT score,caption,signals FROM candidate_evidence WHERE clip=?", (key,)).fetchone()
            if evidence:
                body += f'<p>Puntuación: {evidence["score"]:.2f}</p>'
                signals=json.loads(evidence["signals"])
                caption=evidence["caption"] or ""
                subtitle_lines="\n".join(f'{max(0,seg["start"]-clip["start"]):.2f}|{min(clip["end"],seg["end"])-clip["start"]:.2f}|{seg["text"]}' for seg in signals.get("subtitulos",[]))
                why = "Exploración de otra ventana" if signals.get("experimental") else "Prioridad por puntuación"
                numeric = [(k,v) for k,v in signals.items() if type(v) in (int,float)]
                reasons = ", ".join(f"{k} {v:.2f}" for k,v in sorted(numeric,key=lambda kv:-kv[1])[:3])
                body += f'<p>{why}. {html.escape(reasons)}</p>'
                if signals.get("categorias"):
                    body += f'<p>{html.escape(", ".join(signals["categorias"]))}</p>'
                if evidence["caption"]:
                    body += f'<p>Texto sugerido: {html.escape(evidence["caption"])}</p>'
            buttons = [(v,label) for v,label in [('aprobado','Aprobar'),('descartado','Descartar'),('pendiente','Revisar después')] if v != state]
            body += form({'id':key}, buttons)
            if state == 'aprobado':
                body += f'<a download="clip-{key}.mp4" href="/video/{key}">Guardar MP4</a>'
            length = clip["end"] - clip["start"]
            recipe = db.execute("SELECT * FROM edit_recipes WHERE clip=?", (key,)).fetchone()
            mode,width = "original",720
            if recipe:
                mode,width,caption = recipe["mode"],recipe["width"],recipe["title"]
                subtitle_lines="\n".join(f"{a:.2f}|{b:.2f}|{text}" for a,b,text in json.loads(recipe["cues"]))
            modes = [("original","Original"),("grupo","Vertical, plano completo"),("auto","Seguir cara o conservar grupo"),
                     ("centro","Centro"),("izquierda","Izquierda"),("derecha","Derecha")]
            framing_options = "".join(f'<option value="{value}" {"selected" if value==mode else ""}>{label}</option>'
                                      for value,label in modes)
            sizes = "".join(f'<option {"selected" if n==width else ""}>{n}</option>' for n in (720,1080))
            body += (f'<details><summary>Editar copia</summary><form method="post">'
                     f'<input type="hidden" name="token" value="{token}"><input type="hidden" name="id" value="{key}">'
                     f'<label>Desde (s) <input type="number" name="start" step="any" value="0" min="0"></label>'
                     f'<label>Hasta (s) <input type="number" name="end" step="any" value="{length}" max="{length}"></label>'
                     f'<label>Encuadre <select name="encuadre">{framing_options}</select></label>'
                     f'<label>Resolución vertical <select name="ancho">{sizes}</select></label>'
                     f'<label>Texto superior <input name="titulo" maxlength="200" value="{html.escape(caption,quote=True)}"></label>'
                     f'<label>Subtítulos (inicio|fin|texto, segundos del clip) <textarea name="cues">{html.escape(subtitle_lines)}</textarea></label>'

                     '<button name="action" value="edit">Crear versión pendiente</button></form></details></article>')

    return ('<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            '<title>Revisión de clips</title><style>body{max-width:760px;margin:3rem auto;padding:0 1rem;'
            'font:17px system-ui;color:#163030;background:#f4f7f4}article{background:white;padding:1rem;'
            'margin:1rem 0;border-radius:12px}video{width:100%;max-height:420px;background:#152120}'
            'button,a{font:inherit;margin:.5rem .5rem .5rem 0;padding:.4rem;cursor:pointer}</style>' + body + '</html>').encode()


def reference_page(db):
    rows=informe.report(db)
    body="<h1>Referencias</h1><p><a href='/'>Volver a revisión</a></p><table><tr><th>Referencia</th><th>Duración (s)</th><th>Cortes/min</th><th>Compartidos/1.000</th><th>Cuenta</th></tr>"
    for r in rows:
        cells=[r["sha256"][:12],r["duracion"],r["cortes_min"],r["compartidos_por_mil"],r["cuenta"]]
        body+="<tr>"+"".join("<td>"+html.escape(str(round(v,2) if isinstance(v,float) else v if v is not None else "—"))+"</td>" for v in cells)+"</tr>"
    return ('<!doctype html><meta charset="utf-8"><title>Referencias</title>'+body+'</table>').encode()


def edit_copy(db, folder, row, start, end, vertical, *, mode=None, width=720, title="", cues=()):
    if not 0 <= start < end <= row['end'] - row['start']:
        raise ValueError("Intervalo fuera del clip")
    if any(not 0<=a<b<=row["end"]-row["start"]+.01 for a,b,_ in cues):
        raise ValueError("Subtítulos fuera del clip")
    root = db.execute("""SELECT c.* FROM edit_recipes r JOIN clips c ON c.id=r.original WHERE r.clip=?""",
                      (row["id"],)).fetchone() or row
    offset = row["start"]-root["start"]
    key = json.dumps(["edit-v1", row["name"], start, end, vertical] if mode is None else
                     ["edit-v3",row["name"],start,end,mode,width,title,cues])
    name = hashlib.sha256(key.encode()).hexdigest() + ".mp4"
    if not (folder / name).exists():
        try:
            if mode is None:
                preview(folder / row["name"], folder / name, start, end, vertical)
            else:
                montaje.render(folder/root["name"],folder/name,start+offset,end+offset,mode,width,title,
                               [(a+offset,b+offset,text) for a,b,text in cues])
        except FileExistsError:
            pass
    db.execute("""INSERT OR IGNORE INTO clips(source,name,start,end,state) VALUES(?,?,?,?,'pendiente')""",
               (row["source"], name, row["start"] + start, row["start"] + end))
    db.execute("INSERT OR IGNORE INTO revisions SELECT ?,id FROM clips WHERE name=?", (row["id"], name))
    if mode:
        local_cues=[(max(start,a)-start,min(end,b)-start,text) for a,b,text in cues if a<end and b>start]
        db.execute("INSERT OR IGNORE INTO edit_recipes SELECT id,?,?,?,?,? FROM clips WHERE name=?",
                   (root["id"],mode,width,title,json.dumps(local_cues),name))


class Review(BaseHTTPRequestHandler):
    def __init__(self, *args, folder, token, **kwargs):
        self.folder, self.token = folder, token
        super().__init__(*args, **kwargs)

    def do_GET(self):
        path = urlsplit(self.path).path
        with database(self.folder) as db:
            if path in ('/','/referencias'):
                data = panel(db, self.token) if path=='/' else reference_page(db)
                self.send_response(200)
                self.send_header('Content-Type','text/html; charset=utf-8')
                self.end_headers()
                self.wfile.write(data)
                return
            parts = path.split('/')
            if len(parts) != 3 or parts[1] != 'video' or not parts[2].isdigit():
                return self.send_error(404)
            row = db.execute('SELECT name FROM clips WHERE id=?',(parts[2],)).fetchone()
        if not row or not (self.folder / row[0]).is_file():
            return self.send_error(404)
        with (self.folder / row[0]).open('rb') as stream:
            self.send_response(200)
            self.send_header('Content-Type','video/mp4')
            self.send_header('Content-Length',str(os.fstat(stream.fileno()).st_size))
            self.end_headers()
            while data := stream.read(65536):
                self.wfile.write(data)

    def do_POST(self):
        if self.path != '/':
            return self.send_error(404)
        length = self.headers.get('Content-Length','')
        if not length.isdecimal() or int(length) > 65536:
            return self.send_error(400)
        data = parse_qs(self.rfile.read(int(length)).decode('ascii', errors='replace'))
        if data.get('token') != [self.token]:
            return self.send_error(403)
        action = data.get('action',[''])[0]
        with database(self.folder) as db:
            if action in ('auto','manual','semi'):
                db.execute('UPDATE settings SET auto=?',({'manual':0,'auto':1,'semi':2}[action],))
            elif action in ('resume','pause'):
                db.execute("UPDATE worker_control SET paused=?",(int(action=="pause"),))
            elif action == 'experiment':
                try:
                    percent=float(data.get("percent",[""])[0])
                    if not 0<=percent<=100:
                        raise ValueError
                except ValueError:
                    return self.send_error(400)
                db.execute("UPDATE worker_control SET experiment=?",(percent,))
            elif action == 'threshold':
                try:
                    threshold = float(data.get('threshold', [''])[0])
                    if not 0 <= threshold <= 1:
                        raise ValueError
                except ValueError:
                    return self.send_error(400)
                db.execute('UPDATE review_policy SET threshold=?', (threshold,))
            elif action == 'edit':
                row = db.execute('SELECT * FROM clips WHERE id=?', (data.get('id',[''])[0],)).fetchone()
                if not row:
                    return self.send_error(404)
                try:
                    cues=[]
                    for line in data.get("cues",[""])[0].splitlines():
                        if line.strip():
                            a,b,text=line.split("|",2)
                            cues.append((float(a),float(b),text))
                    edit_copy(db, self.folder, row, float(data.get('start',[''])[0]),
                              float(data.get('end',[''])[0]), data.get('vertical') == ['1'], mode=data.get("encuadre",[None])[0],
                              width=int(data.get("ancho",["720"])[0]), title=data.get("titulo",[""])[0][:200],cues=cues)
                except ValueError:
                    return self.send_error(400)
                except (OSError, subprocess.CalledProcessError):
                    return self.send_error(500)
            elif action in ('aprobado','descartado','pendiente'):
                decision = db.execute("""INSERT INTO decisions(clip,previous,current)
                            SELECT id,state,? FROM clips WHERE id=? AND state<>?""",
                           (action, data.get('id',[''])[0], action))
                if decision.rowcount and data.get("nota"):
                    db.execute("INSERT INTO decision_notes VALUES(?,?)",(decision.lastrowid,data["nota"][0][:240]))
                if not db.execute('UPDATE clips SET state=? WHERE id=?',(action,data.get('id',[''])[0])).rowcount:
                    return self.send_error(404)
            else:
                return self.send_error(400)
        self.send_response(303)
        self.send_header('Location','/')
        self.end_headers()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--datos', type=Path, default=Path('biblioteca'))
    commands = parser.add_subparsers(dest='command',required=True)
    analyze = commands.add_parser('analizar')
    analyze.add_argument('vod',type=Path)
    analyze.add_argument('--contexto', action='store_true', help='Usar la duración de referencias y el JSON de conversación contiguo')
    analyze.add_argument('--duracion',type=int,default=30)
    analyze.add_argument('--cantidad',type=int,default=5)
    manual = commands.add_parser('marcar')
    manual.add_argument('vod',type=Path)
    manual.add_argument('inicio',type=float)
    manual.add_argument('fin',type=float)
    review = commands.add_parser('revisar')
    review.add_argument('--puerto',type=int,default=3000)
    args = parser.parse_args()
    folder = args.datos.resolve()
    folder.mkdir(parents=True,exist_ok=True)
    if args.command == 'revisar':
        handler = functools.partial(Review, folder=folder, token=secrets.token_urlsafe(32))
        with ThreadingHTTPServer(('127.0.0.1',args.puerto),handler) as server:
            print(f'Panel en http://127.0.0.1:{args.puerto}',flush=True)
            server.serve_forever()
        return
    duration, audio = probe(args.vod)
    if not math.isfinite(duration) or duration <= 0:
        parser.error('El VOD necesita una duración válida.')
    scores, details = {}, {}
    if args.command == 'analizar':
        if min(args.cantidad,args.duracion) < 1:
            parser.error('La cantidad y la duración deben ser positivas.')
        rows = features(args.vod,duration,audio)
        with database(folder) as db:
            scores, details = candidate_batch(db,args.vod,rows,duration,args.duracion,args.cantidad,0,args.contexto)
        ranges = list(scores)
    else:
        if not 0 <= args.inicio < args.fin <= duration:
            parser.error('Comprueba el inicio y el fin del clip en segundos.')
        ranges = [(args.inicio,args.fin)]
    add(folder,args.vod,ranges,scores=scores,details=details)
    print(f'{len(ranges)} fragmento(s) disponibles en el panel de revisión.')


if __name__ == '__main__':
    main()
