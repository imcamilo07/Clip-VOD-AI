"""Planificación y medición incremental de análisis en CPU (Linux)."""
import argparse
import contextlib
import fcntl
from functools import lru_cache
import json
import multiprocessing
import os
from pathlib import Path
import sqlite3
import time


@lru_cache(maxsize=1)
def model(path):
    import referencias
    return referencias.load_model(path)


def measure(task):
    folder,digest,stage,config,lang,step,path=task
    start=time.monotonic()
    result=error=None
    source_bytes=0
    try:
        import referencias
        with contextlib.closing(sqlite3.connect(folder/"clips.sqlite",timeout=60)) as db:
            # local_video verifies the content hash before decoding.
            with referencias.local_video(db,digest,folder) as video:
                source_bytes=video.stat().st_size
                if stage=="av":
                    result=referencias.audiovisual(video)
                elif stage=="ocr":
                    result=referencias.ocr(video,referencias.clips.probe(video)[0],lang,step)
                else:
                    result=referencias.transcript(video,model(path))
    except Exception as exc:
        error=f"{type(exc).__name__}: {exc}"
    return digest,stage,config,json.dumps(result,ensure_ascii=False) if error is None else None,error,time.monotonic()-start,source_bytes


def run(a):
    import referencias
    folder=a.datos.resolve()
    allowed=sorted(os.sched_getaffinity(0))
    if not 1<=a.procesos<=a.cpu<=len(allowed) or a.lote<1 or a.paso<1:
        raise ValueError(f"Requiere 1 ≤ procesos ≤ cpu ≤ {len(allowed)} y lote/paso positivos")
    os.sched_setaffinity(0,allowed[:a.cpu])
    for k in ("OPENBLAS_NUM_THREADS","OMP_NUM_THREADS","MKL_NUM_THREADS"):
        os.environ[k]=str(max(1,a.cpu//a.procesos))
    configs={"av":"v2","ocr":f"v1:{a.lang}:{a.paso}"}
    if a.modelo:
        configs["asr"]=f"v1:{a.modelo.resolve()}"
    if "asr" in a.etapas and not (a.modelo and a.modelo.is_dir()):
        raise ValueError("ASR necesita --modelo local")
    with contextlib.closing(sqlite3.connect(folder/"clips.sqlite",timeout=60)) as db:
        referencias.schema(db)
        db.execute("""CREATE TABLE IF NOT EXISTS batch_log(
            digest TEXT,stage TEXT,config TEXT,elapsed REAL,source_bytes INTEGER,result_bytes INTEGER,
            error TEXT,finished TEXT DEFAULT CURRENT_TIMESTAMP)""")
        columns={r[1] for r in db.execute("PRAGMA table_info(batch_log)")}
        for name in ("cpu","workers"):
            if name not in columns:
                db.execute(f"ALTER TABLE batch_log ADD COLUMN {name} INTEGER")
        db.commit()
        inventory=[r[0] for r in db.execute("SELECT DISTINCT digest FROM reference_files ORDER BY digest")]
        completed=set(db.execute("SELECT digest,stage,config FROM observations"))
        pending={}
        for stage in dict.fromkeys(a.etapas):
            pending[stage]=[d for d in inventory if (d,stage,configs[stage]) not in completed]
        # Let unseen files advance even if a damaged file repeatedly fails.
        attempts=dict(db.execute("SELECT digest,count(*) FROM batch_log WHERE error IS NOT NULL GROUP BY digest"))
        chosen=sorted(set().union(*pending.values()),key=lambda d:(attempts.get(d,0),d))[:a.lote]
        tasks=[(folder,d,stage,configs[stage],a.lang,a.paso,a.modelo) for d in chosen for stage in pending if d in pending[stage]]
        failures=0
        if tasks and not a.estimar:
            with multiprocessing.get_context("spawn").Pool(a.procesos) as pool:
                for digest,stage,config,result,error,elapsed,size in pool.imap_unordered(measure,tasks):
                    with db:
                        if error is None:
                            db.execute("INSERT OR IGNORE INTO observations VALUES(?,?,?,?)",(digest,stage,config,result))
                            pending[stage].remove(digest)
                        else:
                            failures+=1
                        db.execute("""INSERT INTO batch_log(digest,stage,config,elapsed,source_bytes,result_bytes,error,cpu,workers)
                            VALUES(?,?,?,?,?,?,?,?,?)""",(digest,stage,config,elapsed,size,len((result or "").encode()),error,a.cpu,a.procesos))
                    print(f"{digest[:12]} {stage}: {elapsed:.2f} s {error or 'OK'}",flush=True)
        for stage,remaining in pending.items():
            n,avg,avg_bytes=db.execute("""SELECT count(*),avg(elapsed),avg(result_bytes) FROM batch_log
                WHERE stage=? AND config=? AND error IS NULL AND cpu=? AND workers=?""",(stage,configs[stage],a.cpu,a.procesos)).fetchone()
            print(json.dumps(dict(etapa=stage,pendientes=len(remaining),n_medido=n,
                                  segundos_worker_estimados=avg*len(remaining) if n else None,
                                  bytes_resultados_estimados=round(avg_bytes*len(remaining)) if n else None,
                                  sqlite_bytes=(folder/"clips.sqlite").stat().st_size)))
        return int(bool(failures))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--datos",type=Path,required=True)
    p.add_argument("--etapas",nargs="+",choices=["av","ocr","asr"],required=True)
    p.add_argument("--cpu",type=int,default=1)
    p.add_argument("--procesos",type=int,default=1)
    p.add_argument("--lote",type=int,default=9)
    p.add_argument("--lang",default="spa")
    p.add_argument("--paso",type=int,default=2)
    p.add_argument("--modelo",type=Path)
    p.add_argument("--estimar",action="store_true")
    args=p.parse_args()
    with (args.datos/"lotes.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        raise SystemExit(run(args))
