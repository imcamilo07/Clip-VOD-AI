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


def features(path, duration, audio):
    # One row per second. Decode incrementally to bound memory on long broadcasts.
    rows = np.zeros((math.ceil(duration), 4))
    def decode(options, size):
        with subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-i", str(path),
                               *options, "pipe:1"], stdout=subprocess.PIPE) as proc:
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


def select(rows, duration, length, count):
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
    for i in np.argsort(-(rarity + .35 * active), kind="stable"):
        start = starts[i]
        if all(start + width <= a or start >= b for a, b in selected):
            selected.append((start, start + width))
            if len(selected) == count:
                break
    return sorted(selected)


def preview(source, target, start, end):
    with tempfile.NamedTemporaryFile(dir=target.parent, suffix=".mp4") as tmp:
        run("ffmpeg", "-v", "error", "-nostdin", "-y", "-ss", str(start), "-i", str(source),
            "-t", str(end - start), "-map", "0:v:0", "-map", "0:a:0?", "-vf",
            "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-preset", "veryfast", "-c:a", "aac", "-movflags", "+faststart", tmp.name)
        # Keep the temp name for its context manager while publishing atomically.
        os.link(tmp.name, target)


@contextlib.contextmanager
def database(folder):
    with contextlib.closing(sqlite3.connect(folder / "clips.sqlite", timeout=30)) as db, db:
        db.row_factory = sqlite3.Row
        db.executescript("""
          CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY, auto INTEGER NOT NULL);
          INSERT OR IGNORE INTO settings VALUES (1,0);
          CREATE TABLE IF NOT EXISTS clips(id INTEGER PRIMARY KEY, source TEXT, name TEXT UNIQUE,
              start REAL, end REAL, state TEXT);
        """)
        yield db


def add(folder, source, ranges, content_digest=None):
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
        with database(folder) as db:
            db.execute("""INSERT OR IGNORE INTO clips(source,name,start,end,state)
                SELECT ?,?,?,?,CASE auto WHEN 1 THEN 'aprobado' ELSE 'pendiente' END FROM settings""",
                       (source.name, name, start, end))


def panel(db, token):
    auto = db.execute("SELECT auto FROM settings").fetchone()[0]
    def form(fields, buttons):
        inputs = "".join(f'<input type="hidden" name="{k}" value="{v}">' for k,v in fields.items())
        return (f'<form method="post"><input type="hidden" name="token" value="{token}">{inputs}'
                + "".join(f'<button name="action" value="{v}">{label}</button>' for v,label in buttons)
                + "</form>")
    body = '<h1>Revisión de clips</h1><p>Aprobación de nuevos clips: <b>' + ('automática' if auto else 'manual') + '</b></p>'
    body += form({}, [('manual' if auto else 'auto', 'Pasar a revisión manual' if auto else 'Activar aprobación automática')])
    for state, title in [('pendiente','Pendientes'), ('aprobado','Aprobados'), ('descartado','Descartados')]:
        body += f'<h2>{title}</h2>'
        clips = db.execute('SELECT * FROM clips WHERE state=? ORDER BY id DESC',(state,)).fetchall()
        if not clips:
            body += '<p>Sin clips.</p>'
        for clip in clips:
            key = clip['id']
            body += (f'<article><h3>{html.escape(clip["source"])}</h3><p>{clip["start"]:.1f}–{clip["end"]:.1f} s</p>'
                     f'<video controls preload="none" src="/video/{key}"></video>')
            buttons = [(v,label) for v,label in [('aprobado','Aprobar'),('descartado','Descartar'),('pendiente','Revisar después')] if v != state]
            body += form({'id':key}, buttons)
            if state == 'aprobado':
                body += f'<a download="clip-{key}.mp4" href="/video/{key}">Guardar MP4</a>'
            body += '</article>'
    return ('<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            '<title>Revisión de clips</title><style>body{max-width:760px;margin:3rem auto;padding:0 1rem;'
            'font:17px system-ui;color:#163030;background:#f4f7f4}article{background:white;padding:1rem;'
            'margin:1rem 0;border-radius:12px}video{width:100%;max-height:420px;background:#152120}'
            'button,a{font:inherit;margin:.5rem .5rem .5rem 0;padding:.4rem;cursor:pointer}</style>' + body + '</html>').encode()


class Review(BaseHTTPRequestHandler):
    def __init__(self, *args, folder, token, **kwargs):
        self.folder, self.token = folder, token
        super().__init__(*args, **kwargs)

    def do_GET(self):
        path = urlsplit(self.path).path
        with database(self.folder) as db:
            if path == '/':
                data = panel(db, self.token)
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
        if not length.isdecimal() or int(length) > 1024:
            return self.send_error(400)
        data = parse_qs(self.rfile.read(int(length)).decode('ascii', errors='replace'))
        if data.get('token') != [self.token]:
            return self.send_error(403)
        action = data.get('action',[''])[0]
        with database(self.folder) as db:
            if action in ('auto','manual'):
                db.execute('UPDATE settings SET auto=?',(action == 'auto',))
            elif action in ('aprobado','descartado','pendiente'):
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
    if args.command == 'analizar':
        if min(args.cantidad,args.duracion) < 1:
            parser.error('La cantidad y la duración deben ser positivas.')
        ranges = select(features(args.vod,duration,audio),duration,args.duracion,args.cantidad)
    else:
        if not 0 <= args.inicio < args.fin <= duration:
            parser.error('Comprueba el inicio y el fin del clip en segundos.')
        ranges = [(args.inicio,args.fin)]
    add(folder,args.vod,ranges)
    print(f'{len(ranges)} fragmento(s) disponibles en el panel de revisión.')


if __name__ == '__main__':
    main()
