"""Procesa segmentos MP4 cerrados de un productor autorizado, en orden y con reanudación."""
import argparse
from collections import Counter
from datetime import datetime
import fcntl
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import tempfile
import time

import clips
import kick
import editorial
import informe
from simular import similar


def schema(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS live_config(session TEXT PRIMARY KEY, config TEXT);
        CREATE TABLE IF NOT EXISTS live_parts(session TEXT, seq INTEGER, a REAL, b REAL, done INTEGER,
            PRIMARY KEY(session,seq));
        CREATE TABLE IF NOT EXISTS live_chat(session TEXT, id TEXT, t REAL, emoji INTEGER,
            PRIMARY KEY(session,id));
        CREATE TABLE IF NOT EXISTS live_speech(session TEXT,seq INTEGER,a REAL,b REAL,text TEXT);
        CREATE INDEX IF NOT EXISTS live_speech_time ON live_speech(session,a);
        CREATE INDEX IF NOT EXISTS live_chat_time ON live_chat(session,t);
        CREATE TABLE IF NOT EXISTS live_picks(session TEXT,a REAL,b REAL,PRIMARY KEY(session,a,b));
    """)


def utc(value):
    stamp = datetime.fromisoformat(value.replace("Z","+00:00"))
    if stamp.utcoffset() is None:
        raise ValueError("La hora del directo debe incluir zona")
    return stamp


def segment_events(manifest):
    yield from manifest.get("chat", [])
    for event in manifest.get("kick_chat", []):
        # The producer supplies verified chat.message.sent v1 payloads only.
        if event["broadcaster"]["channel_slug"].lower() != "westcol":
            raise ValueError("El evento corresponde a otro canal")
        t = (utc(event["created_at"])-utc(manifest["inicio_utc"])).total_seconds()
        yield dict(id=event["message_id"],segundo=t,texto=event["content"])


def ingest(db, args, cache, seq, start):
    marker = args.entrada / f"{seq:08}.json"
    if not marker.exists():
        return False
    manifest = json.loads(marker.read_text())
    events = segment_events(manifest)
    source = marker.with_suffix(".mp4")
    target = cache / f"{seq}.mp4"
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        copy = Path(tmp)/"part.mp4"
        shutil.copyfile(source, copy)
        measured, has_audio = clips.probe(copy)
        duration = float(manifest.get("duracion", measured))
        if abs(measured-duration) > .25:
            raise ValueError("El reloj declarado difiere del MP4")
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("Duración de segmento inválida")
        messages = []
        for e in events:
            t = float(e["segundo"])
            if not 0 <= t < duration or not isinstance(e["id"], str) or not e["id"]:
                raise ValueError("ID o segundo de chat inválido")
            emoji = len(re.findall(r"[\U0001f300-\U0001faff\u2600-\u27bf]|\[emote:\d+:[^\]]+\]",e["texto"]))
            messages.append((args.sesion,e["id"],start+t,emoji))
        speech = []
        cues = manifest.get("voz")
        model = getattr(args,"modelo",None)
        if cues is None and model and has_audio:
            from referencias import transcript
            cues = [dict(start=max(0,c["start"]),end=min(duration,c["end"]),text=c["text"])
                    for c in transcript(copy,kick.cpu_model(model.resolve())) if c["start"]<duration and c["end"]>0]
        for cue in cues or []:
            a,b = cue["start"],cue["end"]
            if not 0<=a<b<=duration+.001 or not isinstance(cue["text"],str):
                raise ValueError("Intervención fuera del segmento")
            speech.append((args.sesion,seq,start+a,start+min(b,duration),cue["text"]))
        copy.replace(target)
        with db:
            db.executemany("INSERT INTO live_speech VALUES(?,?,?,?,?)",speech)
            db.executemany("INSERT OR IGNORE INTO live_chat VALUES(?,?,?,?)",messages)
            db.execute("INSERT INTO live_parts VALUES(?,?,?,?,0)", (args.sesion,seq,start,start+duration))
    return True


def process_part(db,args,cache,part,frontier):
    seq,start,end = part
    path = cache/f"{seq}.mp4"
    duration,audio = clips.probe(path)
    rows = clips.features(path,duration,audio)
    def speech_between(left,right):
        return [dict(start=a,end=b,text=t) for a,b,t in db.execute(
            "SELECT a,b,text FROM live_speech WHERE session=? AND b>? AND a<? ORDER BY a",
            (args.sesion,left,right))]
    speech = [dict(start=max(0,s["start"]-start),end=min(duration,s["end"]-start),text=s["text"])
              for s in speech_between(start,end)]
    scores,details = clips.candidate_batch(db,path,rows,duration,args.duracion,1,0,bool(speech),
                                           speech=speech,selection_key=f"{args.sesion}:{seq}")
    (a,b),score = next(iter(scores.items()))
    counts = Counter()
    emoji_counts = Counter()
    for t,emoji in db.execute("SELECT t,emoji FROM live_chat WHERE session=? AND t>=? AND t<?",
                              (args.sesion,start+args.retraso,end+args.retraso)):
        bucket = math.floor((t-args.retraso-start)/args.ventana_chat)
        counts[bucket] += 1
        emoji_counts[bucket] += emoji
    peak = max(counts, key=lambda k:(counts[k]+min(counts[k],emoji_counts[k]),-k), default=None)
    center = start+(a+b)/2
    signals = dict(details[a,b][0])
    signals.setdefault("audiovisual",score)
    if peak is not None and counts[peak] >= args.min_mensajes:
        center = min(end,start+(peak+.5)*args.ventana_chat)
        signals.update(mensajes=counts[peak],emojis=emoji_counts[peak],retraso=args.retraso)
    left = max(0,center-args.antes)
    right = min(frontier,center+args.despues)
    observed = speech_between(left,right)
    caption = ""
    if observed:
        score,updated,caption = editorial.signals(left,right,observed,editorial.topics(db),signals["audiovisual"],signals.get("reaccion",0))
        cats = informe.categories(" ".join(s["text"] for s in observed))
        bonuses = dict(db.execute("SELECT category,bonus FROM editorial_bonus")) if informe.exists(db,"editorial_bonus") else {}
        bonus = max((bonuses.get(c,0) for c in cats),default=0)
        score = min(1,score+bonus)
        signals.update(updated,subtitulos=observed,categorias=cats,bono_resultados=bonus)
    else:
        score = signals["audiovisual"]
        signals = {k:v for k,v in signals.items() if k in ("audiovisual","mensajes","emojis","retraso","experimental")}
    with db:
        known = db.execute("SELECT a,b FROM live_picks WHERE session=? AND b>? AND a<?",
                           (args.sesion,left,right))
        if not any(similar(left,right,c,d) for c,d in known):
            chunks = list(db.execute("SELECT seq,a FROM live_parts WHERE session=? AND b>? AND a<? ORDER BY seq",
                                     (args.sesion,left,right)))
            with tempfile.TemporaryDirectory(dir=cache) as tmp:
                temp = Path(tmp)
                listing = temp/"parts.txt"
                for n,_ in chunks:
                    (temp/f"{n}.mp4").symlink_to((cache/f"{n}.mp4").resolve())
                listing.write_text("".join(f"file '{n}.mp4'\n" for n,_ in chunks))
                window = temp/"ventana.mp4"
                clips.run("ffmpeg","-v","error","-f","concat","-safe","1","-i",str(listing),
                          "-map","0:v:0","-map","0:a:0?","-c","copy",str(window))
                origin = chunks[0][1]
                local = (left-origin,right-origin)
                clips.add(args.datos,window,[local],content_digest=f"live:{args.sesion}:{seq}",
                          scores={local:score},details={local:(signals,caption)},connection=db,time_offset=origin)
                db.execute("INSERT INTO live_picks VALUES(?,?,?)",(args.sesion,left,right))
        db.execute("UPDATE live_parts SET done=1 WHERE session=? AND seq=?",(args.sesion,seq))


def cycle(db,args,cache):
    seq,frontier = db.execute("SELECT count(*),coalesce(max(b),0) FROM live_parts WHERE session=?",
                              (args.sesion,)).fetchone()
    if args.consumir and seq:
        # Clean both after commit and on restart if the process died after committing.
        for suffix in (".mp4",".json"):
            (args.entrada/f"{seq-1:08}{suffix}").unlink(missing_ok=True)
    arrived = ingest(db,args,cache,seq,frontier)
    if arrived:
        frontier = db.execute("SELECT b FROM live_parts WHERE session=? AND seq=?",(args.sesion,seq)).fetchone()[0]
    end_marker = args.entrada/"fin.json"
    closed = end_marker.exists() and json.loads(end_marker.read_text())["segmentos"] == seq+int(arrived)
    for part in db.execute("SELECT seq,a,b FROM live_parts WHERE session=? AND done=0 ORDER BY seq",(args.sesion,)).fetchall():
        if not closed and part[2]+max(args.despues,args.retraso)>frontier:
            break
        kick.check_pause(db)
        process_part(db,args,cache,part,frontier)
    pending = db.execute("SELECT coalesce(min(a),?) FROM live_parts WHERE session=? AND done=0",
                         (frontier,args.sesion)).fetchone()[0]
    cutoff = min(frontier-args.retencion,pending-args.antes)
    for file in cache.glob("*.mp4"):
        old = db.execute("SELECT b FROM live_parts WHERE session=? AND seq=?",(args.sesion,int(file.stem))).fetchone()
        if old and old[0]<=cutoff:
            file.unlink()
    if args.consumir and arrived:
        for suffix in (".mp4",".json"):
            (args.entrada/f"{seq:08}{suffix}").unlink(missing_ok=True)
    return arrived,closed


def run(args):
    cache = args.datos/"buffer"/hashlib.sha256(args.sesion.encode()).hexdigest()
    cache.mkdir(parents=True,exist_ok=True)
    options = [args.antes,args.despues,args.retraso,args.duracion,args.min_mensajes,args.ventana_chat]
    if getattr(args,"modelo",None):
        options.append(str(args.modelo.resolve()))
    config = json.dumps(options)
    with (cache/"worker.lock").open("a") as lock, clips.database(args.datos) as db:
        fcntl.flock(lock,fcntl.LOCK_EX)
        schema(db)
        with db:
            db.execute("INSERT OR IGNORE INTO live_config VALUES(?,?)",(args.sesion,config))
            if db.execute("SELECT config FROM live_config WHERE session=?",(args.sesion,)).fetchone()[0]!=config:
                raise ValueError("La sesión ya usa otra configuración de selección")
        while True:
            arrived,closed = cycle(db,args,cache)
            if closed or (not arrived and not args.seguir):
                return
            if not arrived:
                time.sleep(args.intervalo)


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("entrada","datos"):
        p.add_argument("--"+key,type=Path,required=True)
    p.add_argument("--sesion",required=True)
    p.add_argument("--modelo",type=Path,help="Modelo Whisper multilingüe CTranslate2 local en CPU")
    p.add_argument("--seguir",action="store_true")
    p.add_argument("--consumir",action="store_true",help="Borra de una cola dedicada cada entrega ya copiada")
    for key,default in (("antes",12),("despues",8),("retraso",4),("duracion",12),("retencion",120),
                        ("min-mensajes",3),("ventana-chat",2),("intervalo",2)):
        p.add_argument("--"+key,type=int,default=default)
    args=p.parse_args()
    if min(args.antes,args.despues,args.duracion,args.retencion,args.min_mensajes,args.ventana_chat,args.intervalo)<1 or args.retraso<0:
        p.error("Intervalo o umbral fuera de rango")
    run(args)
