"""Descubrimiento de Westcol y procesamiento local bajo demanda."""
import argparse
import fcntl
from functools import lru_cache
import hashlib
from html.parser import HTMLParser
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen
from uuid import UUID

import numpy as np

import clips

CHANNEL = "westcol"
VIDEOS = "https://kick.com/westcol/videos"
CHANNEL_API = "https://api.kick.com/public/v1/channels?slug=westcol"
MEDIA = {".mp4", ".mkv", ".mov", ".webm"}


def file_digest(reader):
    digest = hashlib.sha256()
    while block := reader.read(1024 * 1024):
        digest.update(block)
    return digest.hexdigest()


def recording_id(url):
    parts = urlsplit(urljoin(VIDEOS, url))
    match = re.fullmatch(r"/westcol/videos/([0-9a-fA-F-]{36})/?", parts.path)
    if parts.scheme == "https" and parts.netloc == "kick.com" and match:
        try:
            return str(UUID(match[1]))
        except ValueError:
            pass


class RecordingLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        href = dict(attrs).get("href")
        if tag == "a" and href:
            key = recording_id(href)
            if key:
                self.ids.add(key)


def token():
    if value := os.getenv("KICK_ACCESS_TOKEN"):
        return value
    client = os.getenv("KICK_CLIENT_ID")
    secret = os.getenv("KICK_CLIENT_SECRET")
    if not client or not secret:
        raise ValueError("Faltan credenciales de Kick para consultar el directo.")
    data = urlencode(dict(client_id=client, client_secret=secret,
                          grant_type="client_credentials")).encode()
    with urlopen("https://id.kick.com/oauth/token", data=data, timeout=20) as res:
        return json.load(res)["access_token"]


def schema(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS transmissions (
            broadcaster TEXT, started TEXT, title TEXT, PRIMARY KEY(broadcaster,started));
        CREATE TABLE IF NOT EXISTS recordings (
            id TEXT PRIMARY KEY, digest TEXT);
        CREATE TABLE IF NOT EXISTS processed_media (
            digest TEXT PRIMARY KEY, path TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS segments(
            transmission TEXT, start_second INTEGER, digest TEXT NOT NULL,
            PRIMARY KEY(transmission,start_second));
        CREATE TABLE IF NOT EXISTS feature_blocks_v1(
            digest TEXT, offset INTEGER, data BLOB NOT NULL, PRIMARY KEY(digest,offset));
        CREATE TABLE IF NOT EXISTS input_cache (
            path TEXT PRIMARY KEY, signature TEXT NOT NULL, digest TEXT NOT NULL);
    """)


def live(db):
    request = Request(CHANNEL_API, headers={"Authorization": "Bearer " + token()})
    with urlopen(request, timeout=20) as res:
        channels = json.load(res)["data"]
    channel = next((c for c in channels if c["slug"].lower() == CHANNEL), None)
    if not channel:
        raise ValueError("Kick no devolvió el canal Westcol.")
    stream = channel["stream"]
    if stream["is_live"] is False:
        return "Westcol está fuera de línea."
    if stream["is_live"] is not True or not stream.get("start_time"):
        raise ValueError("Estado de directo incompleto.")
    db.execute("INSERT INTO transmissions VALUES(?,?,?) ON CONFLICT DO UPDATE SET title=excluded.title",
               (channel["broadcaster_user_id"], stream["start_time"], channel.get("stream_title", "")))
    return f"Directo activo desde {stream['start_time']}: {channel.get('stream_title', '')}"


def listing(db):
    with urlopen(VIDEOS, timeout=20) as res:
        parser = RecordingLinks()
        parser.feed(res.read().decode("utf-8"))
        parser.close()
    if not parser.ids:
        raise ValueError("La página pública no expone enlaces reconocibles. Catálogo sin verificar.")
    db.executemany("INSERT OR IGNORE INTO recordings(id) VALUES(?)", [(i,) for i in parser.ids])
    return f"{len(parser.ids)} enlaces de VOD en la página de Westcol."


def check_pause(db):
    while db.execute("SELECT paused FROM worker_control").fetchone()[0]:
        time.sleep(1)


def resumable_features(db, source, digest, duration, audio, block_seconds=300):
    blocks = []
    for offset in range(0, math.ceil(duration), block_seconds):
        check_pause(db)
        length = min(block_seconds, duration - offset)
        row = db.execute("SELECT data FROM feature_blocks_v1 WHERE digest=? AND offset=?",
                         (digest, offset)).fetchone()
        if row:
            block = np.frombuffer(row[0], dtype="<f8").reshape(-1, 4)
        else:
            # Include the previous frame to retain motion at chunk boundaries.
            overlap = min(offset, 1)
            block = clips.features(source, length + overlap, audio, offset - overlap)[overlap:]
            db.execute("INSERT INTO feature_blocks_v1 VALUES(?,?,?)",
                       (digest, offset, block.astype("<f8").tobytes()))
            db.execute("INSERT OR REPLACE INTO job_status VALUES(?,?,?,'analizando',CURRENT_TIMESTAMP)",
                       (str(source),offset+length,duration))
            db.commit()
            print(f"{source.name}: {offset + length:g}/{duration:g} s analizados", flush=True)
        blocks.append(block)
    return np.concatenate(blocks)


def sources(inbox):
    for source in sorted(inbox.iterdir()):
        if source.is_file() and source.suffix.lower() in MEDIA:
            try:
                key = str(UUID(source.stem))
            except ValueError:
                continue
            yield source, key, None
        elif source.is_dir():
            try:
                session = str(UUID(source.name))
            except ValueError:
                continue
            for part in sorted(source.iterdir()):
                if (part.is_file() and part.suffix.lower() in MEDIA
                        and re.fullmatch(r"[0-9]{1,12}", part.stem)):
                    yield part, session, int(part.stem)


@lru_cache(maxsize=1)
def cpu_model(directory):
    from referencias import load_model
    return load_model(directory)


def automatic_speech(db, source, digest, model):
    from referencias import transcript
    directory = Path(model).resolve()
    db.execute("CREATE TABLE IF NOT EXISTS worker_speech(digest TEXT,model TEXT,payload TEXT,PRIMARY KEY(digest,model))")
    saved = db.execute("SELECT payload FROM worker_speech WHERE digest=? AND model=?",(digest,str(directory))).fetchone()
    if saved:
        return json.loads(saved[0])
    result = transcript(source,cpu_model(directory))
    db.execute("INSERT INTO worker_speech VALUES(?,?,?)",(digest,str(directory),json.dumps(result)))
    db.commit()
    return result


def process(db, folder, inbox):
    if not inbox.is_dir():
        raise ValueError(f"No existe la carpeta de grabaciones autorizadas: {inbox}")
    check_pause(db)
    errors = []
    for source, key, second in sources(inbox):
        try:
            check_pause(db)
            source = source.absolute()
            stat = source.stat()
            signature = f"{stat.st_dev}:{stat.st_ino}:{stat.st_size}:{stat.st_ctime_ns}:{stat.st_mtime_ns}"
            cached = db.execute("SELECT digest FROM input_cache WHERE path=? AND signature=?",
                                (str(source), signature)).fetchone()
            if cached:
                continue
            with source.open("rb") as f:
                digest = file_digest(f)
            if second is None:
                previous = db.execute("SELECT digest FROM recordings WHERE id=?", (key,)).fetchone()
            else:
                previous = db.execute("SELECT digest FROM segments WHERE transmission=? AND start_second=?",
                                      (key, second)).fetchone()
            if previous and previous[0] and previous[0] != digest:
                raise ValueError("el mismo ID ya identifica otro contenido")
            if not db.execute("SELECT 1 FROM processed_media WHERE digest=?", (digest,)).fetchone():
                duration, audio = clips.probe(source)
                if not math.isfinite(duration) or duration <= 0:
                    raise ValueError("duración inválida")
                rows = resumable_features(db, source, digest, duration, audio)
                check_pause(db)
                minimum = os.getenv("CLIP_MIN_SCORE")
                threshold = float(minimum) if minimum else 0
                if not 0 <= threshold <= 1:
                    raise ValueError("CLIP_MIN_SCORE debe estar entre 0 y 1")
                model = os.getenv("CLIP_WHISPER_MODEL")
                contextual = bool(model) or os.getenv("CLIP_CONTEXT") == "1"
                speech = None
                if model and not source.with_suffix(".asr.json").exists() and audio:
                    speech = automatic_speech(db,source,digest,model)
                scores, details = clips.candidate_batch(db,source,rows,duration,30,None if minimum else 5,
                                                        threshold,contextual,speech=speech,selection_key=digest)
                clips.add(folder, source, scores, content_digest=digest, scores=scores, details=details)
                db.execute("DELETE FROM feature_blocks_v1 WHERE digest=?", (digest,))
                db.execute("UPDATE job_status SET status='completo',updated=CURRENT_TIMESTAMP WHERE source=?", (str(source),))
                db.execute("INSERT INTO processed_media VALUES(?,?)", (digest, str(source)))
            if second is None:
                db.execute("""INSERT INTO recordings VALUES(?,?) ON CONFLICT(id)
                              DO UPDATE SET digest=excluded.digest""", (key, digest))
            else:
                db.execute("INSERT OR IGNORE INTO segments VALUES(?,?,?)", (key, second, digest))
            db.execute("INSERT OR REPLACE INTO input_cache VALUES(?,?,?)", (str(source), signature, digest))
            db.commit()
        except (OSError, ValueError, subprocess.CalledProcessError) as exc:
            db.rollback()
            db.execute("""INSERT INTO job_status VALUES(?,0,0,?,CURRENT_TIMESTAMP) ON CONFLICT(source)
                          DO UPDATE SET status=excluded.status,updated=CURRENT_TIMESTAMP""",(str(source),str(exc)))
            db.commit()
            errors.append(f"{source.name}: {exc}")
    if errors:
        raise ValueError("\n".join(errors))


def cycle(folder, inbox, discover=True):
    errors = []
    # POSIX releases the advisory lock even if the worker dies during ffmpeg.
    with (folder / "worker.lock").open("a") as lock, clips.database(folder) as db:
        fcntl.flock(lock, fcntl.LOCK_EX)
        schema(db)
        if discover:
            for step in (live, listing):
                try:
                    print(step(db), flush=True)
                    db.commit()
                except (OSError, URLError, ValueError, TypeError, KeyError) as exc:
                    db.rollback()
                    errors.append(f"{step.__name__}: {exc}")
        if inbox:
            try:
                process(db, folder, inbox)
            except (ValueError, OSError) as exc:
                errors.append(str(exc))
    for error in errors:
        print(error, file=sys.stderr)
    return not errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--datos", type=Path, default=Path("biblioteca"))
    parser.add_argument("--autorizados", type=Path)
    parser.add_argument("--solo-local", action="store_true")
    parser.add_argument("--estado", action="store_true", help="Listar transmisiones observadas y grabaciones")
    parser.add_argument("--intervalo", type=int, metavar="SEGUNDOS")
    args = parser.parse_args()
    if args.intervalo is not None and args.intervalo < 60:
        parser.error("El intervalo mínimo es de 60 segundos.")
    if args.solo_local and not args.autorizados:
        parser.error("--solo-local necesita --autorizados.")
    args.datos.mkdir(parents=True, exist_ok=True)
    if args.estado:
        with clips.database(args.datos) as db:
            schema(db)
            for row in db.execute("SELECT started,title FROM transmissions ORDER BY started DESC"):
                print(f"Directo observado {row[0]}  {row[1]}")
            for session, start in db.execute("SELECT transmission,start_second FROM segments ORDER BY 1,2"):
                print(f"Directo {session}: segmento procesado desde {start} s")
            for key, digest in db.execute("SELECT id,digest FROM recordings ORDER BY id"):
                status = "procesada" if digest else "esperando copia autorizada"
                print(f"{VIDEOS}/{key}  {status}")
        return 0
    while True:
        ok = cycle(args.datos.resolve(), args.autorizados, not args.solo_local)
        if args.intervalo is None:
            return 0 if ok else 1
        time.sleep(args.intervalo)


if __name__ == "__main__":
    sys.exit(main())
