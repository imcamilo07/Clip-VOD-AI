"""Entrega progresiva local de un VOD con contexto del segmento anterior."""
import argparse
import fcntl
import hashlib
import json
from pathlib import Path
import math
import tempfile
import time

import clips
import kick


def similar(a,b,c,d):
    return max(0,min(b,d)-max(a,c)) >= .5*min(b-a,d-c)


def deliver(folder,source,segment,length,limit,delay):
    with source.open("rb") as reader:
        digest=kick.file_digest(reader)
    transcript=source.with_suffix(".asr.json")
    speech_digest=hashlib.sha256(transcript.read_bytes()).hexdigest() if transcript.is_file() else None
    session=hashlib.sha256(json.dumps([digest,segment,length,speech_digest]).encode()).hexdigest()
    queue=folder/"entregas"/session
    queue.mkdir(parents=True,exist_ok=True)
    duration,has_audio=clips.probe(source)
    speech=clips.speech_segments(transcript,duration) if speech_digest else []
    with clips.database(folder) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS deliveries(session TEXT,offset INTEGER,PRIMARY KEY(session,offset));
            CREATE TABLE IF NOT EXISTS stream_candidates(session TEXT,a REAL,b REAL,clip INTEGER,
                PRIMARY KEY(session,a,b));
        """)
        processed=0
        for offset in range(0,math.ceil(duration),segment):
            if db.execute("SELECT 1 FROM deliveries WHERE session=? AND offset=?",(session,offset)).fetchone():
                continue
            kick.check_pause(db)
            path=queue/f"{offset}.mp4"
            size=min(segment,duration-offset)
            with tempfile.TemporaryDirectory(dir=queue) as tmp:
                temp=Path(tmp).resolve()
                if not path.exists():
                    part=temp/"part.mp4"
                    clips.run("ffmpeg","-v","error","-ss",str(offset),"-i",str(source),"-t",str(size),
                              "-map","0:v:0","-map","0:a:0?","-vf","scale=trunc(iw/2)*2:trunc(ih/2)*2",
                              "-c:v","libx264","-c:a","aac",str(part))
                    part.replace(path)
                beginning=max(0,offset-segment)
                parts=[queue/f"{beginning}.mp4",path] if offset else [path]
                listing=temp/"parts.txt"
                # Filenames in the list are generated numeric offsets under our private queue.
                for i,part in enumerate(parts):
                    (temp/f"{i}.mp4").symlink_to(part.resolve())
                listing.write_text("".join(f"file '{i}.mp4'\n" for i in range(len(parts))))
                window=temp/f"ventana-{beginning}-{offset}.mp4"
                audio_opts=["-af","asetpts=N/SR/TB","-c:a","aac"] if has_audio else ["-an"]
                clips.run("ffmpeg","-v","error","-f","concat","-safe","1","-i",str(listing),
                          "-c:v","copy",*audio_opts,str(window))
                observed,audio=clips.probe(window)
                span=min(observed,offset+size-beginning)
                rows=clips.features(window,span,audio)
                local_speech=[dict(start=max(0,s["start"]-beginning),end=min(span,s["end"]-beginning),text=s["text"])
                              for s in speech if s["start"]<beginning+span and s["end"]>beginning]
                if local_speech:
                    window.with_suffix(".asr.json").write_text(json.dumps(local_speech,ensure_ascii=False))
                scores,details=clips.candidate_batch(db,window,rows,span,length,5,0,bool(speech))
                known=list(db.execute("SELECT a,b FROM stream_candidates WHERE session=?",(session,)))
                for (a,b),score in scores.items():
                    absolute=(beginning+a,beginning+b)
                    if absolute[1]<=offset or any(similar(*absolute,c,d) for c,d in known):
                        continue
                    key=f"sim:{session}:{beginning}:{offset}"
                    clips.add(folder,window,[(a,b)],content_digest=key,scores={(a,b):score},
                              details=details)
                    identity=json.dumps(["sha256",key,float(a),float(b)])
                    name=hashlib.sha256(identity.encode()).hexdigest()+".mp4"
                    db.execute("INSERT OR IGNORE INTO stream_candidates SELECT ?,?,?,id FROM clips WHERE name=?",
                               (session,*absolute,name))
                    db.commit()
                    known.append(absolute)
                db.execute("INSERT INTO deliveries VALUES(?,?)",(session,offset))
                db.commit()
                print(f"Entrega {offset:g}–{offset+size:g} s; contexto desde {beginning:g} s; {len(known)} candidatos acumulados.",flush=True)
            processed+=1
            if limit and processed>=limit:
                break
            if delay:
                time.sleep(delay)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("vod",type=Path)
    p.add_argument("--datos",type=Path,required=True)
    p.add_argument("--segmento",type=int,default=60)
    p.add_argument("--duracion",type=int,default=30)
    p.add_argument("--max-entregas",type=int)
    p.add_argument("--espera",type=float,default=0)
    a=p.parse_args()
    if min(a.segmento,a.duracion)<1 or a.espera<0 or (a.max_entregas is not None and a.max_entregas<1):
        p.error("Intervalo inválido")
    a.datos.mkdir(parents=True,exist_ok=True)
    with (a.datos/"simulacion.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        deliver(a.datos.resolve(),a.vod,a.segmento,a.duracion,a.max_entregas,a.espera)
