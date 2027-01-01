"""Cuaderno local para anotar escenas completas y evaluar detectores."""
import argparse
import json
from pathlib import Path
import shutil

import numpy as np
import clips
import referencias


def movement(before, after):
    """Sugerencia geométrica. Un fondo estable permite aislar movimiento local."""
    import cv2
    detector = cv2.ORB_create(nfeatures=800)
    a, da = detector.detectAndCompute(before, None)
    b, db = detector.detectAndCompute(after, None)
    if da is None or db is None:
        return "incierto"
    matches = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(da, db, k=2)
    good = [pair[0] for pair in matches if len(pair)==2 and pair[0].distance < .75*pair[1].distance]
    if len(good)<8:
        return "posible corte"
    src = np.float32([a[m.queryIdx].pt for m in good])
    dst = np.float32([b[m.trainIdx].pt for m in good])
    transform, mask = cv2.estimateAffinePartial2D(src,dst,method=cv2.RANSAC,ransacReprojThreshold=3)
    if transform is None or mask.mean()<.55:
        return "incierto"
    points = src[mask.ravel().astype(bool)]
    if np.ptp(points[:,0]) < before.shape[1]*.35 or np.ptp(points[:,1]) < before.shape[0]*.25:
        return "incierto"
    if abs(np.linalg.norm(transform[:,0])-1)>.05:
        return "posible zoom"
    if np.linalg.norm(transform[:,2])>min(before.shape)*.04:
        return "posible cámara"
    delta = cv2.absdiff(before,after)
    fraction = np.mean(delta>30)
    return "posible movimiento local" if .015<fraction<.5 else "incierto"


def notebook(db, folder, out, limit):
    import cv2
    out.mkdir(parents=True, exist_ok=True)
    catalog = []
    rows = db.execute("""SELECT digest,result FROM observations WHERE stage='av' AND config='v2'
        AND digest IN (SELECT digest FROM reference_files) ORDER BY digest LIMIT ?""",(limit,))
    for digest,result in rows:
        av = json.loads(result)
        times = sorted(set(av["legacy_cuts"]+av["scene_changes"]))
        item = dict(id=digest,events=[],duration=av["duration"])
        with referencias.local_video(db,digest,folder) as src:
            name = digest + ".mp4"
            if not (out/name).exists():
                # Render locally to guarantee a seekable HTML5 proxy, including non-MP4 originals.
                import tempfile
                with tempfile.NamedTemporaryFile(dir=out,suffix=".mp4") as tmp:
                    clips.run("ffmpeg","-v","error","-y","-i",str(src),"-map","0:v:0","-map","0:a:0?",
                              "-vf","scale=-2:min(640\\,ih)","-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac",tmp.name)
                    shutil.copyfile(tmp.name,out/name)
            for i,t in enumerate(times):
                frames = []
                for tag,at in [("antes",max(0,t-.12)),("despues",t)]:
                    jpg = clips.run("ffmpeg","-v","error","-ss",str(at),"-i",str(src),"-frames:v","1",
                                    "-vf","scale=320:-2","-f","image2pipe","-c:v","mjpeg","-")
                    (out/f"{digest}-{i}-{tag}.jpg").write_bytes(jpg)
                    frames.append(cv2.imdecode(np.frombuffer(jpg,np.uint8),cv2.IMREAD_GRAYSCALE) if jpg else None)
                hint = movement(*frames) if all(f is not None for f in frames) else "incierto"
                item["events"].append(dict(t=t,hint=hint))
        catalog.append(item)
    template = Path(__file__).with_name("escenas.html").read_text()
    (out/"index.html").write_text(template.replace("/*CATALOG*/[]",json.dumps(catalog)))
    print(f"{len(catalog)} referencias en {out/'index.html'}")


def metrics(db, path):
    records = json.loads(path.read_text())
    labels = {r["id"]:[e["time"] for e in r["labels"] if e["type"]=="corte"] for r in records if r["reviewed"]}
    if not labels:
        raise ValueError("Marca al menos un vídeo completo como revisado")
    for method,(tp,fp,fn) in referencias.evaluate_scenes(db,labels).items():
        div = lambda n,d: round(n/d,4) if d else None
        print(json.dumps(dict(detector=method,videos=len(labels),aciertos=tp,falsas_alarmas=fp,omisiones=fn,
                             precision=div(tp,tp+fp),exhaustividad=div(tp,tp+fn),F1=div(2*tp,2*tp+fp+fn))))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--datos",type=Path,default=Path("biblioteca"))
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preparar",type=Path)
    mode.add_argument("--evaluar",type=Path)
    p.add_argument("--limite",type=int,default=9)
    args = p.parse_args()
    with clips.database(args.datos) as db:
        if args.evaluar:
            metrics(db,args.evaluar)
        else:
            notebook(db,args.datos,args.preparar,args.limite)
