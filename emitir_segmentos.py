"""Fragmenta una grabación o FIFO local autorizada y entrega cada MP4 cerrado al receptor."""
import argparse
import csv
import json
from pathlib import Path
import subprocess



def publish(path, payload):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False))
    tmp.replace(path)


def emit(source, inbox, seconds, chat):
    # A fresh spool identifies a single source timeline. Refuse to replace earlier deliveries.
    inbox.mkdir(parents=True, exist_ok=False)
    events = sorted(chat,key=lambda e:float(e["segundo"]))
    count = cursor = 0
    start = 0.
    with subprocess.Popen([
        "ffmpeg","-nostdin","-v","error","-i",str(source.resolve()),"-map","0:v:0","-map","0:a:0?",
        "-vf","scale=trunc(iw/2)*2:trunc(ih/2)*2","-c:v","libx264","-preset","veryfast","-bf","0",
        "-force_key_frames",f"expr:gte(t,n_forced*{seconds})","-c:a","aac","-f","segment",
        "-segment_time",str(seconds),"-reset_timestamps","1","-segment_list","pipe:1",
        "-segment_list_type","csv","-segment_list_size","0",str(inbox/"%08d.mp4")
    ],stdout=subprocess.PIPE,text=True) as proc:
        for row in csv.reader(proc.stdout):
            path = inbox/f"{count:08}.mp4"
            if Path(row[0]).name != path.name:
                raise ValueError("Secuencia de FFmpeg inesperada")
            duration = float(row[2])-float(row[1])
            batch = []
            while cursor<len(events) and float(events[cursor]["segundo"])<start+duration:
                e=events[cursor]
                batch.append(dict(e,segundo=float(e["segundo"])-start))
                cursor+=1
            publish(path.with_suffix(".json"),{"chat":batch,"duracion":duration})
            start+=duration
            count+=1
        if proc.wait():
            raise RuntimeError("FFmpeg interrumpido; se conservan las entregas cerradas")
    publish(inbox/"fin.json",{"segmentos":count})


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("fuente",type=Path)
    p.add_argument("entrada",type=Path)
    p.add_argument("--segmento",type=int,default=10)
    p.add_argument("--chat",type=Path,help="JSON de eventos locales con segundo absoluto, id y texto")
    a=p.parse_args()
    if a.segmento<1:
        p.error("El segmento debe ser positivo")
    emit(a.fuente,a.entrada,a.segmento,json.loads(a.chat.read_text()) if a.chat else [])
