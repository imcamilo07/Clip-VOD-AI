"""Vincula documentos a vídeos con evidencia explícita y conserva su procedencia."""
from collections import defaultdict
import json
from pathlib import PurePosixPath
import re


PATH_KEYS = ("video_path", "video_file", "filename", "file_name", "mp4", "archivo", "path", "file")
ID_KEYS = ("aweme_id", "video_id", "tiktok_id", "id")
COLLECTIONS = ("videos", "records", "items", "referencias", "references", "entries", "publicaciones")


def records(body):
    if isinstance(body, dict):
        for key in COLLECTIONS:
            value = body.get(key)
            if isinstance(value, list):
                return enumerate(value)
            if isinstance(value, dict):
                return value.items()
    if isinstance(body, list):
        return enumerate(body)
    return [("", body)]


def rebuild(db):
    db.execute("""CREATE TABLE IF NOT EXISTS reference_links(
        source TEXT, member TEXT, record_key TEXT, digest TEXT, evidence TEXT, record_json TEXT,
        PRIMARY KEY(source,member,record_key))""")
    db.execute("DELETE FROM reference_links")
    paths, names, ids, hashes = (defaultdict(set) for _ in range(4))
    for source, member, digest in db.execute("SELECT source,member,digest FROM reference_files"):
        p = PurePosixPath(member)
        paths[source, str(p.with_suffix("")).casefold()].add(digest)
        names[source, p.stem.casefold()].add(digest)
        names[None, p.stem.casefold()].add(digest)
        for ident in re.findall(r"(?<!\d)\d{15,22}(?!\d)", p.stem):
            ids[ident].add(digest)
        hashes[digest].add(digest)
    for source, member, body in db.execute("SELECT source,member,body FROM reference_documents"):
        p = PurePosixPath(member)
        stem = re.sub(r"[._ -](comments|comentarios|stats|metadata|estadisticas)$", "", p.stem, flags=re.I)
        sidecar = paths[source, str(p.parent / stem).casefold()]
        data = json.loads(body) if p.suffix.lower() == ".json" else None
        # A list of comments in a named sidecar belongs to one video.
        entries = [("", data)] if sidecar and isinstance(data, list) else records(data)
        if p.name.casefold() == "clipvod-v3.json" and isinstance(data, dict) and all(isinstance(items, list) and key.isdigit() for key, items in data.items()):
            for publication, items in data.items():
                for index, record in enumerate(items):
                    video = record.get("video") if isinstance(record, dict) else None
                    match = re.fullmatch(r"videos/([a-fA-F0-9]{64})\.mp4", video or "") if isinstance(video, str) else None
                    digest = match[1].lower() if match else None
                    found = paths[source, str(PurePosixPath(video).with_suffix("")).casefold()] if match else set()
                    if match:
                        found = found | paths[source, str(p.parent / PurePosixPath(video).with_suffix("")).casefold()]
                    verified = digest if digest and found == {digest} else None
                    db.execute("INSERT INTO reference_links VALUES(?,?,?,?,?,?)",
                               (source, member, f"{publication}/{index}", verified,
                                "v3: ruta y SHA-256" if verified else "v3: revisar ruta o contenido",
                                json.dumps(record, ensure_ascii=False)))
            continue
        for key, record in entries:
            evidence = []
            if key == "" and sidecar:
                evidence.append(("nombre y carpeta", sidecar))
            if isinstance(record, dict):
                digest = record.get("sha256")
                if isinstance(digest, str) and digest.lower() in hashes:
                    evidence.append(("sha256", hashes[digest.lower()]))
                for field in PATH_KEYS:
                    if isinstance(record.get(field), str):
                        v = PurePosixPath(record[field].replace("\\", "/")).with_suffix("")
                        matched = paths[source, str(v).casefold()] or paths[source, str(p.parent / v).casefold()] or names[source, v.name.casefold()] or names[None, v.name.casefold()]
                        if matched:
                            evidence.append((field, matched))
                for field in ID_KEYS:
                    ident = str(record.get(field, ""))
                    if ident in ids:
                        evidence.append((field, ids[ident]))
            if str(key) in ids:
                evidence.append(("clave de publicación", ids[str(key)]))
            matches = set.intersection(*(m for _, m in evidence)) if evidence else set()
            unique = next(iter(matches)) if len(matches) == 1 else None
            reason = ", ".join(label for label, _ in evidence) if unique else ("ambiguo/conflicto" if evidence else "sin coincidencia")
            db.execute("INSERT INTO reference_links VALUES(?,?,?,?,?,?)",
                       (source, member, str(key), unique, reason, json.dumps(record, ensure_ascii=False)))
