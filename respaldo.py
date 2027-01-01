"""Copia coherente de SQLite con restauración sin sobrescribir una biblioteca."""
import argparse
import contextlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile


def copy_database(source,target,mapping=None):
    if not source.is_file() or target.exists():
        raise ValueError("Se necesita un origen existente y un destino nuevo")
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        staged=Path(temp)/"copy.sqlite"
        with contextlib.closing(sqlite3.connect(source.resolve().as_uri()+"?mode=ro",uri=True)) as src, contextlib.closing(sqlite3.connect(staged)) as dst:
            src.backup(dst)
            if not dst.execute("SELECT 1 FROM sqlite_master WHERE name='settings'").fetchone():
                raise ValueError("La copia no corresponde a Clip-VOD-AI")
            if mapping:
                origins={r[0] for r in dst.execute("SELECT DISTINCT source FROM reference_files UNION SELECT DISTINCT source FROM reference_documents")}
                targets={k:str(Path(v).resolve()) for k,v in mapping.items()}
                if not targets.keys()<=origins or len(set(targets.values()) | (origins-targets.keys()))!=len(origins):
                    raise ValueError("Mapa ambiguo o con origen desconocido")
                with dst:
                    for k,v in targets.items():
                        if not Path(v).exists():
                            raise ValueError(f"No existe {v}")
                    for table in ("reference_files","reference_documents","reference_links"):
                        if dst.execute("SELECT 1 FROM sqlite_master WHERE name=?",(table,)).fetchone():
                            # Temporary unique names allow swaps within one atomic transaction.
                            for k in targets:
                                dst.execute(f"UPDATE {table} SET source=? WHERE source=?",("relocate:"+k,k))
                            for k,v in targets.items():
                                dst.execute(f"UPDATE {table} SET source=? WHERE source=?",(v,"relocate:"+k))
            if dst.execute("PRAGMA integrity_check").fetchall()!=[("ok",)]:
                raise ValueError("Falló la comprobación de integridad SQLite")
        os.chmod(staged,0o600)
        os.link(staged,target)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--datos",type=Path,required=True)
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument("--exportar",type=Path)
    g.add_argument("--restaurar",type=Path)
    p.add_argument("--mapa",type=Path)
    a=p.parse_args()
    if a.exportar and a.mapa:
        p.error("--mapa se usa al restaurar")
    local=a.datos/"clips.sqlite"
    copy_database(a.restaurar or local,local if a.restaurar else a.exportar,json.loads(a.mapa.read_text()) if a.mapa else None)
    print("Copia íntegra:",local if a.restaurar else a.exportar)
