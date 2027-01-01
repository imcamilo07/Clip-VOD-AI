"""Comprobaciones locales de una instalación. No inicia servicios ni contacta con Kick."""
import argparse
import importlib
import importlib.metadata
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--datos", type=Path, default=Path("/var/lib/clipvod/biblioteca"))
    parser.add_argument("--modelo", type=Path)
    parser.add_argument("--vm", action="store_true", help="Comprobar systemd y archivos instalados")
    parser.add_argument("--completo", action="store_true", help="Exigir OCR español y modelo Whisper CPU")
    args = parser.parse_args()
    failures = []

    def check(name, fn, required=True):
        try:
            detail = fn()
            if not detail:
                raise ValueError("ausente")
            print(f"OK {name}: {detail}")
        except Exception as exc:
            print(f"{'FALLO' if required else 'OPCIONAL'} {name}: {exc}")
            if required:
                failures.append(name)

    def versions():
        root = Path(__file__).resolve().parent
        lock = root / "deploy/requirements-vm.txt"
        if not lock.is_file():
            lock = root / "requirements-vm.txt"
        for line in lock.read_text().splitlines():
            name, expected = line.split("==")
            installed = importlib.metadata.version(name)
            if installed != expected:
                raise ValueError(f"{name} {installed}, esperado {expected}")
        return "versiones coincidentes"

    def storage():
        with tempfile.TemporaryDirectory(dir=args.datos) as scratch:
            with sqlite3.connect(Path(scratch)/"probe.sqlite") as db:
                db.execute("CREATE TABLE probe(n INTEGER)")
                db.execute("INSERT INTO probe VALUES(json_extract('[1]','$[0]'))")
            os.link(Path(scratch)/"probe.sqlite",Path(scratch)/"alias")
        return f"{shutil.disk_usage(args.datos).free//(1024**3)} GiB libres"

    def ffmpeg():
        with tempfile.TemporaryDirectory() as scratch:
            path = str(Path(scratch)/"probe.mp4")
            subprocess.run(["ffmpeg","-loglevel","error","-f","lavfi","-i","color=s=64x64:d=0.2",
                            "-f","lavfi","-i","anullsrc","-shortest","-c:v","libx264","-c:a","aac",path],check=True)
            import referencias
            return referencias.audiovisual(Path(path))["duration"]

    check("Python >=3.10", lambda: sys.version.split()[0] if sys.version_info >= (3,10) else None)
    check("Dependencias CPU", versions)
    for mod in ("clips","kick","importar","referencias","editorial","informe","montaje","cv2"):
        check(mod,lambda mod=mod: importlib.import_module(mod).__name__)
    check("SQLite JSON, escritura y enlaces físicos",storage)
    check("FFmpeg, ffprobe, H.264, AAC y escenas",ffmpeg)
    check("OCR español",lambda: "spa" if "spa" in subprocess.check_output(["tesseract","--list-langs"],text=True).splitlines() else None,args.completo)
    def whisper():
        from referencias import load_model
        import numpy as np
        model = load_model(args.modelo)
        segments,_ = model.transcribe(np.zeros(16000,dtype=np.float32), language="es",vad_filter=True)
        list(segments)
        return "CPU int8 y VAD operativos"
    check("Whisper español",whisper,args.completo or bool(args.modelo))
    if args.vm:
        for name in ("panel","batch","monitor"):
            check("systemd "+name,lambda name=name: subprocess.check_output(
                ["systemctl","show","-p","LoadState","--value",f"clipvod-{name}"],text=True).strip()=="loaded")
        check("Entrada autorizada",lambda: os.access(args.datos.parent/"autorizados",os.R_OK|os.X_OK))
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())
