"""Análisis privado, incremental y local de referencias importadas."""
import argparse
from collections import defaultdict, deque
from contextlib import contextmanager
import csv
from functools import lru_cache
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

import numpy as np

import clips
from kick import file_digest


def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS observations(digest TEXT, stage TEXT,
        config TEXT, result TEXT NOT NULL, PRIMARY KEY(digest,stage,config))""")
    db.execute("""CREATE VIEW IF NOT EXISTS reference_patterns AS
        SELECT digest, json_extract(result,'$.duration') AS duration,
        json_extract(result,'$.framing') AS framing, json_extract(result,'$.cuts_per_minute') AS cuts_per_minute,
        json_extract(result,'$.late_peak') AS late_peak FROM observations
        WHERE stage='av' AND config='v1' AND digest IN (SELECT digest FROM reference_files)""")


@contextmanager
def local_video(db, digest, folder):
    errors = []
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        for source, member in db.execute("SELECT source,member FROM reference_files WHERE digest=?", (digest,)):
            path = Path(source)
            try:
                if path.is_dir():
                    video = (path / member).resolve()
                    if not video.is_relative_to(path.resolve()):
                        raise ValueError("ruta fuera del origen")
                else:
                    video = Path(tmp) / ("video" + Path(member).suffix)
                    with zipfile.ZipFile(path) as archive, archive.open(member) as src, video.open("wb") as dst:
                        shutil.copyfileobj(src, dst)
                with video.open("rb") as reader:
                    if file_digest(reader) != digest:
                        raise ValueError("contenido cambiado desde la importación")
            except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
                errors.append(str(exc))
                continue
            yield video
            return
    raise ValueError("No se pudo abrir una copia válida: " + " / ".join(errors))


def audiovisual(path):
    duration, audio = clips.probe(path)
    streams = json.loads(clips.run("ffprobe", "-v", "error", "-select_streams", "v:0", "-show_streams",
                                   "-of", "json", str(path)))["streams"]
    video = streams[0]
    width, height = video["width"], video["height"]
    for side in video.get("side_data_list", []):
        if abs(side.get("rotation", 0)) % 180 == 90:
            width, height = height, width
    rows = clips.features(path, duration, audio)
    output = clips.run("ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-an", "-vf",
                       "scale=160:-2,select='gt(scene,0.32)',metadata=print:file=-", "-f", "null", "-")
    cuts = [float(v) for v in re.findall(rb"pts_time:([\d.]+)", output)]
    activity = rows[:, [1, 2]]
    scaled = (activity - activity.min(axis=0)) / np.maximum(np.ptp(activity, axis=0), 1)
    signal = scaled.mean(axis=1)
    peaks = []
    for i in np.argsort(-signal, kind="stable"):
        if signal[i] <= 0 or len(peaks) == 3:
            break
        if all(abs(i-k) > 1 for k in peaks):
            peaks.append(int(i))
    return dict(duration=duration, audio=audio, width=width, height=height,
                framing="vertical" if height>width else "horizontal" if width>height else "cuadrado",
                scene_changes=cuts, cuts_per_minute=len(cuts)*60/duration, activity_peaks=peaks,
                late_peak=next((i for i in peaks if i>=duration*.65), None))


def ocr(path, duration, lang, step):
    segments = []
    for second in range(0, math.ceil(duration), step):
        frame = clips.run("ffmpeg", "-v", "error", "-ss", str(second), "-i", str(path),
                          "-frames:v", "1", "-c:v", "png", "-f", "image2pipe", "-")
        if not frame:
            continue
        result = subprocess.run(["tesseract", "stdin", "stdout", "-l", lang, "--psm", "11", "tsv"],
                                input=frame, check=True, capture_output=True)
        rows = list(csv.DictReader(io.StringIO(result.stdout.decode()), delimiter="\t", quoting=csv.QUOTE_NONE))
        if not rows:
            continue
        height = int(rows[0]["height"])
        zones = defaultdict(list)
        for row in rows:
            if row["level"] == "5" and float(row["conf"]) >= 45 and row["text"].strip():
                y = (float(row["top"])+float(row["height"])/2)/height
                zones["superior" if y<.35 else "inferior" if y>.60 else "centro"].append(row["text"])
        segments.append(dict(second=second, text={k:" ".join(v) for k,v in zones.items()}))
    return segments


def load_model(path):
    if not path or not path.is_dir():
        raise ValueError("Indica la carpeta de un modelo CTranslate2 local con --modelo")
    from faster_whisper import WhisperModel
    return WhisperModel(str(path.resolve()), device="cpu", compute_type="int8", local_files_only=True)


def transcript(path, model):
    if not clips.probe(path)[1]:
        return []
    segments, _ = model.transcribe(str(path), language="es", beam_size=1, vad_filter=True)
    return [dict(start=s.start, end=s.end, text=s.text.strip()) for s in segments]


def run_analysis(db, folder, args):
    schema(db)
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='reference_files'").fetchone():
        raise ValueError("Importa primero al menos una tanda con importar.py")
    jobs = {"av": ("v1", audiovisual)}
    if args.ocr:
        jobs["ocr"] = (f"v1:{args.lang}:{args.paso}", lambda path: ocr(path, clips.probe(path)[0], args.lang, args.paso))
    if args.modelo:
        cached_model = lru_cache(maxsize=1)(load_model)
        jobs["asr"] = (f"v1:{args.modelo.resolve()}", lambda path: transcript(path, cached_model(args.modelo)))
    groups = defaultdict(deque)
    for digest, source in db.execute("SELECT digest,min(source) FROM reference_files GROUP BY digest ORDER BY digest"):
        groups[source].append(digest)
    done = failed = 0
    while any(groups.values()):
        for queue in groups.values():
            if not queue:
                continue
            digest = queue.popleft()
            missing = [(stage, config, fn) for stage,(config,fn) in jobs.items() if not db.execute(
                "SELECT 1 FROM observations WHERE digest=? AND stage=? AND config=?", (digest,stage,config)).fetchone()]
            if not missing:
                continue
            try:
                with local_video(db, digest, folder) as path:
                    for stage, config, fn in missing:
                        result = fn(path)
                        db.execute("INSERT OR IGNORE INTO observations VALUES(?,?,?,?)",
                                   (digest,stage,config,json.dumps(result, ensure_ascii=False)))
                        db.commit()
                done += 1
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                failed += 1
                print(f"{digest[:12]}: {exc}", file=sys.stderr)
            if args.muestra and done + failed >= args.muestra:
                return done, failed
    return done, failed


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--datos", type=Path, default=Path("biblioteca"))
    p.add_argument("--muestra", type=int, help="Máximo de referencias pendientes, alternando orígenes")
    p.add_argument("--ocr", action="store_true")
    p.add_argument("--lang", default="spa")
    p.add_argument("--paso", type=int, default=2, help="Intervalo de muestreo OCR en segundos")
    p.add_argument("--modelo", type=Path, help="Modelo faster-whisper local para transcribir en español")
    p.add_argument("--transcribir-vod", type=Path, help="Escribir un JSON de conversación junto al VOD")
    args = p.parse_args()
    if args.transcribir_vod:
        dest = args.transcribir_vod.with_suffix(".asr.json")
        result = transcript(args.transcribir_vod, load_model(args.modelo))
        with tempfile.NamedTemporaryFile(dir=dest.parent, mode="w", encoding="utf-8") as tmp:
            json.dump(result, tmp, ensure_ascii=False)
            tmp.flush()
            os.link(tmp.name, dest)
        return 0
    if args.paso<1 or (args.muestra is not None and args.muestra<1):
        p.error("Intervalos y tamaños deben ser positivos")
    args.datos.mkdir(parents=True,exist_ok=True)
    with clips.database(args.datos) as db:
        done, failed = run_analysis(db, args.datos, args)
        print(f"Procesadas: {done}. Fallidas: {failed}.")
        for frame,n,duration,cuts in db.execute("SELECT framing,count(*),avg(duration),avg(cuts_per_minute) FROM reference_patterns GROUP BY framing"):
            print(f"{frame}: {n} vídeos, media {duration:.1f} s y {cuts:.1f} cambios/min")
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
