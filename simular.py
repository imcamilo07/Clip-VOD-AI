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


def continuation(previous, boundary, beginning, speech, max_extension):
    """Extend only an unfinished boundary candidate into contiguous, observed speech."""
    start,end,clip=previous
    if start<beginning or not boundary-0.25 <= end <= boundary+0.05:
        return None
    if not any(s["start"]<boundary and s["end"]>=boundary-.75 and s["end"]>start for s in speech):
        return None
    finish=end
    for cue in speech:
        if cue["end"]<=finish or cue["end"]<=boundary:
            continue
        if cue["start"]>finish+1 or cue["end"]>boundary+max_extension:
            break
        finish=cue["end"]
    return (start-beginning,finish-beginning) if finish>end+.25 else None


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
                # A finalised ASR utterance becomes available only after its end.
                observed_speech=[s for s in speech if s["end"]>beginning and s["end"]<=beginning+span+.001]
                local_speech=[dict(start=max(0,s["start"]-beginning),end=min(span,s["end"]-beginning),text=s["text"])
                              for s in observed_speech]
                if local_speech:
                    window.with_suffix(".asr.json").write_text(json.dumps(local_speech,ensure_ascii=False))
                scores,details=clips.candidate_batch(db,window,rows,span,length,5,0,bool(local_speech))
                known=list(map(tuple,db.execute("SELECT a,b,clip FROM stream_candidates WHERE session=?",(session,))))
                # Give completion of a known boundary scene priority over unrelated shorter windows.
                proposals={}
                for previous in known:
                    extended=continuation(previous,offset,beginning,observed_speech,length)
                    if extended:
                        evidence=db.execute("SELECT score FROM candidate_evidence WHERE clip=?",(previous[2],)).fetchone()
                        proposals[extended]=evidence[0] if evidence else 0.0
                proposals.update(scores)
                for (a,b),score in proposals.items():
                    absolute=(beginning+a,beginning+b)
                    if absolute[1]<=offset:
                        continue
                    overlaps=[old for old in known if similar(*absolute,*old[:2])]
                    # Only a strictly longer candidate containing the partial scene at the
                    # delivery boundary may replace it. Other overlaps are duplicates.
                    if overlaps and not all(absolute[0]<=c+.05 and absolute[1]>d+.25 and
                                            offset-.25<=d<=offset+.05 for c,d,_ in overlaps):
                        continue
                    key=f"sim:{session}:{beginning}:{offset}"
                    metrics,caption=details.get((a,b),({"puntuacion_previa":score},""))
                    metrics=dict(metrics,subtitulos=[s for s in observed_speech if s["start"]<absolute[1] and s["end"]>absolute[0]])
                    if overlaps:
                        metrics["continuacion"]=True
                    identity=json.dumps(["sha256",key,float(a),float(b)])
                    name=hashlib.sha256(identity.encode()).hexdigest()+".mp4"
                    with db:
                        clips.add(folder,window,[(a,b)],content_digest=key,scores={(a,b):score},
                                  details={(a,b):(metrics,caption)},connection=db,time_offset=beginning)
                        child=db.execute("SELECT id FROM clips WHERE name=?",(name,)).fetchone()[0]
                        for c,d,old_clip in overlaps:
                            db.execute("INSERT INTO stream_superseded VALUES(?,?)",(old_clip,child))
                            db.execute("DELETE FROM stream_candidates WHERE session=? AND clip=?",(session,old_clip))
                        db.execute("INSERT INTO stream_candidates VALUES(?,?,?,?)",(session,*absolute,child))
                    known=[k for k in known if k not in overlaps]+[(*absolute,child)]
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
