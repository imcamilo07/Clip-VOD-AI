"""Revisión editorial por contenido y diagnóstico visual independiente de los detectores."""
import argparse
import json
import math
from pathlib import Path
import re

import cv2
import numpy as np

import clips
from editorial import tokens
from revision_escenas import movement

TYPES = {"corte_temporal","reencuadre","zoom","vibracion","movimiento_camara","movimiento_protagonistas"}
FORMATS = {"setup","irl","vehiculo","pantalla_dividida","indeterminado"}


def suggested_format(description):
    words = " " + " ".join(tokens(description)) + " "
    cues = {"vehiculo":[" vehiculo "," carro "," automovil "], "setup":[" setup "," escritorio "],
            "pantalla_dividida":[" pantalla dividida "],"irl":[" irl "," camarografo caminando "]}
    found = [name for name, phrases in cues.items() if any(p in words for p in phrases)]
    return found[0] if len(found)==1 else "indeterminado"


def import_reviews(db, records):
    db.execute("CREATE TABLE IF NOT EXISTS editorial_reviews(digest TEXT PRIMARY KEY, payload TEXT NOT NULL)")
    seen = set()
    for r in records:
        prefix = r["id"].lower()
        if not re.fullmatch("[a-f0-9]{8,64}",prefix):
            raise ValueError("Se necesita SHA-256 o prefijo de ocho caracteres como mínimo")
        matches = db.execute("SELECT DISTINCT digest FROM reference_files WHERE digest GLOB ?",(prefix+"*",)).fetchall()
        if len(matches)!=1 or matches[0][0] in seen:
            raise ValueError(f"Referencia ausente, ambigua o repetida: {prefix}")
        digest = matches[0][0]
        seen.add(digest)
        if type(r["revisado"]) is not bool or not isinstance(r["dictado"],str) or not isinstance(r["eventos"],list):
            raise ValueError("Revisión inválida")
        fmt = r.get("formato","indeterminado")
        if fmt not in FORMATS:
            raise ValueError("Formato desconocido")
        for event in r["eventos"]:
            if event["tipo"] not in TYPES:
                raise ValueError("Tipo desconocido")
            t = event.get("segundo")
            if t is None and event["tipo"]=="corte_temporal":
                raise ValueError("Falta el instante aproximado del corte")
            if t is not None and (type(t) not in (int,float) or not math.isfinite(t) or t<0):
                raise ValueError("Segundo inválido")
        payload = dict(r,id=digest,formato=fmt,formato_sugerido=suggested_format(r["dictado"]))
        db.execute("INSERT OR REPLACE INTO editorial_reviews VALUES(?,?)",(digest,json.dumps(payload,ensure_ascii=False)))


def visual(path):
    cap = cv2.VideoCapture(str(path))
    previous = last_shift = None
    events = []
    borders = [[],[]]
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if not math.isfinite(fps) or fps<=0 or n<1:
            raise ValueError("Vídeo ilegible")
        for index in range(0,n,max(1,round(fps/4))):
            cap.set(cv2.CAP_PROP_POS_FRAMES,index)
            ok,frame = cap.read()
            if not ok:
                raise ValueError(f"Fotograma ilegible {index}")
            gray = cv2.cvtColor(cv2.resize(frame,(256,192)),cv2.COLOR_BGR2GRAY)
            for i,view in enumerate((gray,gray.T)):
                edge=np.abs(np.diff(view.astype(float),axis=1)).mean(axis=0)
                lo,hi=len(edge)//4,len(edge)*3//4
                k=lo+int(np.argmax(edge[lo:hi]))
                borders[i].append(k if edge[k]>max(24,4*np.median(edge)) else -1)
            if previous is not None:
                hint = movement(previous,gray)
                shift,quality = cv2.phaseCorrelate(previous.astype("float32"),gray.astype("float32"))
                delta = np.array(shift)
                label = {"posible cámara":"movimiento_camara","posible zoom":"zoom",
                         "posible movimiento local":"movimiento_protagonistas","posible corte":"corte_o_reencuadre"}.get(hint)
                if hint in ("incierto","posible cámara") and quality>.5 and last_shift is not None and delta@last_shift < -4:
                    label = "vibracion"
                if label:
                    events.append(dict(segundo=round(index/fps,3),hipotesis=label))
                last_shift = delta if quality>.5 else None
            previous = gray
    finally:
        cap.release()
    split = any(len(axis)>=4 and any(sum(abs(v-k)<=1 for v in axis)>.85*len(axis)
                                      for k in set(axis) if k>=0) for axis in borders)
    return dict(hipotesis_formato="pantalla_dividida" if split else "indeterminado",eventos=events)


def descriptor(path):
    """Color and texture by quadrant, pooled over five frames. Used only for retrieval."""
    cap=cv2.VideoCapture(str(path))
    frames=[]
    try:
        count=int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        for pos in np.linspace(.1,.9,5):
            cap.set(cv2.CAP_PROP_POS_FRAMES,max(0,int((count-1)*pos)))
            ok,frame=cap.read()
            if not ok:
                raise ValueError("Fotograma de referencia ilegible")
            thumb=cv2.resize(frame,(128,96))
            hsv=cv2.cvtColor(thumb,cv2.COLOR_BGR2HSV)
            edges=cv2.Canny(thumb,80,160)
            parts=[]
            for y in (0,48):
                for x in (0,64):
                    tile=hsv[y:y+48,x:x+64]
                    for channel,bins,high in ((0,12,180),(1,4,256),(2,4,256)):
                        hist=np.histogram(tile[:,:,channel],bins,range=(0,high))[0]/(48*64)
                        parts.extend(hist)
                    parts.append(edges[y:y+48,x:x+64].mean()/255)
            frames.append(parts)
    finally:
        cap.release()
    return np.median(frames,axis=0)


def index_formats(db,folder):
    from referencias import local_video
    db.execute("CREATE TABLE IF NOT EXISTS format_vectors(digest TEXT PRIMARY KEY, vector TEXT)")
    for digest,raw in db.execute("SELECT digest,payload FROM editorial_reviews"):
        review=json.loads(raw)
        if not review["revisado"] or review["formato"]=="indeterminado":
            continue
        if not db.execute("SELECT 1 FROM format_vectors WHERE digest=?",(digest,)).fetchone():
            with local_video(db,digest,folder) as path:
                db.execute("INSERT INTO format_vectors VALUES(?,?)",(digest,json.dumps(descriptor(path).tolist())))


def nearest_format(db, path):
    from kick import file_digest
    with path.open("rb") as f:
        digest=file_digest(f)
    feat=descriptor(path)
    neighbors=[]
    for key,raw,vector in db.execute("""SELECT digest,payload,vector FROM format_vectors
            JOIN editorial_reviews USING(digest) WHERE digest!=?""",(digest,)):
        r=json.loads(raw)
        if r["revisado"] and r["formato"]!="indeterminado":
            neighbors.append((float(np.linalg.norm(feat-np.array(json.loads(vector)))),r["formato"],key))
    neighbors.sort()
    top=neighbors[:2]
    # Require corroboration and a runner-up from another labeled format.
    match="indeterminado"
    if len(top)==2 and top[0][1]==top[1][1]:
        rival=next((d for d,label,_ in neighbors if label!=top[0][1]),None)
        if rival is not None and top[1][0]<.8*rival:
            match=top[0][1]
    reviewed=db.execute("SELECT payload FROM editorial_reviews WHERE digest=?",(digest,)).fetchone()
    return dict(sugerido=match,vecinos=top,revision_del_mismo_video=json.loads(reviewed[0]) if reviewed else None)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--datos",type=Path)
    p.add_argument("--importar",type=Path)
    p.add_argument("--cortes",type=Path)
    p.add_argument("--video",type=Path)
    p.add_argument("--indexar-formatos",action="store_true")
    args=p.parse_args()
    if args.video:
        result=visual(args.video)
        if args.datos:
            with clips.database(args.datos) as db:
                result["por_referencias"]=nearest_format(db,args.video)
        print(json.dumps(result,ensure_ascii=False))
        return
    if not args.datos or not args.importar:
        p.error("Indica --datos y --importar")
    with clips.database(args.datos) as db:
        import_reviews(db,json.loads(args.importar.read_text()))
        if args.indexar_formatos:
            index_formats(db,args.datos)
        labels={}
        for digest,payload in db.execute("SELECT digest,payload FROM editorial_reviews"):
            r=json.loads(payload)
            if r["revisado"]:
                labels[digest]=[e["segundo"] for e in r["eventos"] if e["tipo"]=="corte_temporal"]
    if args.cortes:
        args.cortes.write_text(json.dumps(labels,indent=2))
    print(f"{len(labels)} vídeos completos disponibles para evaluación")


if __name__=="__main__":
    main()
