"""Importación transaccional de referencias desde carpetas o ZIP."""
import argparse
from contextlib import contextmanager
import json
from pathlib import Path, PurePosixPath
import sqlite3
import sys
import zipfile

from kick import MEDIA, file_digest
from clips import database
from enlaces import rebuild


@contextmanager
def members(source):
    if source.is_dir():
        paths = (p for p in source.rglob("*") if p.is_file() and p.resolve().is_relative_to(source.resolve()))
        yield ((p.relative_to(source).as_posix(), lambda p=p: p.open("rb")) for p in paths)
    else:
        with zipfile.ZipFile(source) as archive:
            yield ((entry.filename, lambda entry=entry: archive.open(entry))
                   for entry in archive.infolist() if not entry.is_dir())


def ingest(db, source):
    db.execute("""CREATE TABLE IF NOT EXISTS reference_files(source TEXT, member TEXT,
                  digest TEXT, PRIMARY KEY(source,member))""")
    db.execute("""CREATE TABLE IF NOT EXISTS reference_documents(source TEXT, member TEXT,
                  body TEXT, PRIMARY KEY(source,member))""")
    source = source.resolve()
    db.execute("DELETE FROM reference_files WHERE source=?", (str(source),))
    db.execute("DELETE FROM reference_documents WHERE source=?", (str(source),))
    videos = 0
    with members(source) as entries:
        for name, opener in entries:
            suffix = PurePosixPath(name).suffix.lower()
            if suffix in MEDIA | {".m4v", ".avi", ".ts"}:
                with opener() as reader:
                    digest = file_digest(reader)
                db.execute("INSERT INTO reference_files VALUES(?,?,?)", (str(source), name, digest))
                videos += 1
            elif suffix in {".json", ".jsonl", ".ndjson", ".csv", ".tsv", ".txt", ".srt", ".vtt"}:
                with opener() as reader:
                    content = reader.read(64 * 1024**2 + 1)
                if len(content) > 64 * 1024**2:
                    raise ValueError(f"Documento de más de 64 MiB: {name}")
                body = content.decode("utf-8-sig")
                if suffix == ".json":
                    json.loads(body)
                db.execute("INSERT INTO reference_documents VALUES(?,?,?)", (str(source), name, body))
    return videos


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fuentes", type=Path, nargs="*")
    parser.add_argument("--datos", type=Path, default=Path("biblioteca"))
    parser.add_argument("--esperados", type=int)
    parser.add_argument("--revincular", action="store_true", help="Reconstruir asociaciones desde SQLite sin releer los ZIP")
    args = parser.parse_args()
    if not args.fuentes and not args.revincular:
        parser.error("Indica al menos un origen o --revincular")
    args.datos.mkdir(parents=True, exist_ok=True)
    with database(args.datos) as db:
        for source in args.fuentes:
            print(f"{source}: {ingest(db, source)} archivos de vídeo")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='reference_files'").fetchone():
            parser.error("No hay ninguna tanda importada en esta biblioteca")
        rebuild(db)
        linked, pending = db.execute("SELECT count(digest),count(*)-count(digest) FROM reference_links").fetchone()
        total = db.execute("SELECT COUNT(DISTINCT digest) FROM reference_files").fetchone()[0]
        covered = db.execute("SELECT count(DISTINCT digest) FROM reference_links").fetchone()[0]
        docs = db.execute("SELECT COUNT(*) FROM reference_documents").fetchone()[0]
        if args.esperados is not None and total != args.esperados:
            raise ValueError(f"Se esperaban {args.esperados} vídeos únicos y se encontraron {total}. Importación revertida.")
    print(f"Registros vinculados: {linked}; pendientes: {pending}; vídeos con vínculo: {covered}/{total}")
    print(f"Biblioteca: {total} vídeos únicos, {docs} documentos de metadatos/comentarios.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, sqlite3.Error, zipfile.BadZipFile) as exc:
        sys.exit(str(exc))
