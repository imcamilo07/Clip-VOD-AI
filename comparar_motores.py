"""Comparación aislada por vídeo en Linux. Salida JSONL, una medida por ejecución."""
import argparse
import math
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time


def detect(engine, path):
    if engine == "propios":
        import cv2
        import numpy as np
        import clips
        from referencias import audiovisual
        from revision_escenas import movement
        av = audiovisual(path)
        filtered = []
        for t in av["scene_changes"]:
            frames = []
            for at in (max(0, t - .12), t):
                raw = clips.run("ffmpeg", "-v", "error", "-ss", str(at), "-i", str(path),
                                "-frames:v", "1", "-vf", "scale=320:-2", "-f", "image2pipe",
                                "-c:v", "mjpeg", "-")
                frames.append(cv2.imdecode(np.frombuffer(raw, np.uint8), 0) if raw else None)
            hint = movement(*frames) if all(f is not None for f in frames) else "incierto"
            if hint not in ("posible zoom", "posible cámara", "posible movimiento local"):
                filtered.append(t)
        return dict(fijo=av["legacy_cuts"], adaptativo=av["scene_changes"], geometrico=filtered)
    from importlib.metadata import version
    from scenedetect import detect as scenes, AdaptiveDetector, ContentDetector
    if version("scenedetect") != "0.6.7.1":
        raise ValueError("Se requiere scenedetect 0.6.7.1")
    detector = AdaptiveDetector() if engine == "AdaptiveDetector" else ContentDetector()
    return {engine: [s.get_seconds() for s, _ in scenes(str(path), detector)[1:]]}


def evaluate(predicted, labels, tolerance=.5):
    if not isinstance(labels,list) or any(type(t) not in (float,int) or not math.isfinite(t) or t<0 for t in labels):
        raise ValueError("Se requiere una lista de segundos válidos por vídeo revisado")
    labels = iter(sorted(labels))
    target = next(labels, None)
    hits = missed = 0
    for t in sorted(predicted):
        while target is not None and target < t - tolerance:
            missed += 1
            target = next(labels, None)
        if target is not None and abs(t - target) <= tolerance:
            hits += 1
            target = next(labels, None)
    return dict(tp=hits, fp=len(predicted)-hits, fn=missed+int(target is not None)+sum(1 for _ in labels))


def measure(python, name, path):
    with tempfile.TemporaryFile() as output:
        start = time.monotonic()
        with subprocess.Popen([python, __file__, "--worker", name, path], stdout=output) as p:
            _, status, usage = os.wait4(p.pid, 0)
            p.returncode = os.waitstatus_to_exitcode(status)
            if p.returncode:
                raise RuntimeError(f"{name} terminó con código {p.returncode}")
        elapsed = time.monotonic()-start
        output.seek(0)
        return dict(motor=name, detecciones=json.load(output), segundos=elapsed,
                    local=True, requiere_gpu=False, requiere_api_pago=False,
                    dependencia_opcional=None if name=="propios" else "scenedetect[opencv-headless]==0.6.7.1",
                    cpu_s=usage.ru_utime+usage.ru_stime, max_rss_kib=usage.ru_maxrss)


def main():
    from referencias import local_video
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--datos", type=Path)
    p.add_argument("--python-scene", type=Path)
    p.add_argument("--muestra", type=int, default=257)
    p.add_argument("--previos", action="store_true", help="Limitar a la muestra histórica con AV v1")
    p.add_argument("--anotaciones", type=Path, help="JSON SHA completo -> segundos de cortes revisados")
    p.add_argument("--tolerancia",type=float,default=.5)
    p.add_argument("--reevaluar",type=Path,help="Reutilizar detecciones de un JSONL existente")
    args = p.parse_args()
    if not math.isfinite(args.tolerancia) or args.tolerancia<0:
        p.error("Tolerancia inválida")
    labels = json.loads(args.anotaciones.read_text()) if args.anotaciones else {}
    if args.reevaluar:
        if not labels:
            p.error("Indica --anotaciones con los vídeos revisados")
        totals={}
        seen=set()
        with args.reevaluar.open() as source:
            for line in source:
                row=json.loads(line)
                digest=row["sha256"]
                if digest not in labels:
                    continue
                for method,times in row["detecciones"].items():
                    if (digest,method) in seen:
                        raise ValueError("Detecciones duplicadas en el JSONL")
                    seen.add((digest,method))
                    summary=totals.setdefault(method,dict(tp=0,fp=0,fn=0,videos=0))
                    for k,v in evaluate(times,labels[digest],args.tolerancia).items():
                        summary[k]+=v
                    summary["videos"]+=1
        if not seen:
            raise ValueError("El JSONL no cubre las anotaciones")
        print(json.dumps(dict(revisados=len(labels),tolerancia=args.tolerancia,motores=totals)))
        return
    if not args.datos:
        p.error("Indica --datos para analizar vídeo")
    engines = [("propios", sys.executable)]
    if args.python_scene:
        engines.extend((n,args.python_scene) for n in ("ContentDetector","AdaptiveDetector"))
    if args.muestra < 1:
        p.error("La muestra debe ser positiva")
    with sqlite3.connect((args.datos/"clips.sqlite").resolve().as_uri()+"?mode=ro", uri=True) as db:
        where = "WHERE digest IN (SELECT digest FROM observations WHERE stage='av' AND config='v1')" if args.previos else ""
        for digest, in db.execute(f"SELECT DISTINCT digest FROM reference_files {where} ORDER BY digest LIMIT ?", (args.muestra,)):
            with local_video(db,digest,args.datos) as path:
                for name, python in engines:
                    row = measure(python,name,path)
                    quality = {k:evaluate(v, labels[digest],args.tolerancia) for k,v in row["detecciones"].items()} if digest in labels else None
                    print(json.dumps(dict(sha256=digest,calidad=quality,tolerancia=args.tolerancia,**row)),flush=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        print(json.dumps(detect(sys.argv[2],Path(sys.argv[3]))))
    else:
        main()
