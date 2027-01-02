"""Estima un pequeño bono por categoría a partir de resultados observados."""
import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
from statistics import mean, median

import informe


def evidence(db, clip):
    return db.execute("""WITH RECURSIVE ancestry(id) AS (
        SELECT ? UNION SELECT parent FROM revisions JOIN ancestry ON child=ancestry.id)
        SELECT signals,caption FROM ancestry JOIN candidate_evidence ON clip=id LIMIT 1""",(clip,)).fetchone()


def publications(db, records):
    db.execute("""CREATE TABLE IF NOT EXISTS resultados_publicados(
        cuenta TEXT,post TEXT,dias INTEGER,clip INTEGER,vistas INTEGER,comentarios INTEGER,retencion REAL,
        PRIMARY KEY(cuenta,post,dias))""")
    for r in records:
        account,post,clip,days,views=(r[k] for k in ("cuenta","post","clip","dias","vistas"))
        comments,ret=r.get("comentarios"),r.get("retencion")
        if not all(isinstance(v,str) and v.strip() for v in (account,post)) or type(clip)!=int or not db.execute(
                "SELECT 1 FROM clips WHERE id=?",(clip,)).fetchone():
            raise ValueError("Identidad de publicación o clip inválida")
        if type(days)!=int or days<=0 or type(views)!=int or views<0 or (comments is not None and
                (type(comments)!=int or comments<0)) or (ret is not None and
                (type(ret) not in (float,int) or not 0<=ret<=1)):
            raise ValueError("Se necesitan contadores válidos y retención completada entre 0 y 1")
        old=db.execute("SELECT clip FROM resultados_publicados WHERE cuenta=? AND post=? LIMIT 1",(account,post)).fetchone()
        if old and old[0]!=clip:
            raise ValueError("La publicación ya corresponde a otro clip")
        db.execute("INSERT OR REPLACE INTO resultados_publicados VALUES(?,?,?,?,?,?,?)",
                   (account,post,days,clip,views,comments,ret))


def rebuild(db):
    cohorts=defaultdict(list)
    for r in informe.report(db):
        if r["cuenta"] and r["grupo_edad"] and r["vistas"] is not None:
            cohorts["ref",r["cuenta"],r["grupo_edad"]].append((r["categorias"] or [],r["vistas"],r["comentarios_por_mil"],None))
    # Only the latest comparable snapshot per publication counts.
    for clip,account,days,views,comments,ret in db.execute("""SELECT clip,cuenta,dias,vistas,comentarios,retencion
            FROM resultados_publicados p WHERE dias=(SELECT max(dias) FROM resultados_publicados q
            WHERE p.cuenta=q.cuenta AND p.post=q.post)"""):
        row=evidence(db,clip)
        cats=json.loads(row[0]).get("categorias",[]) if row else []
        cohorts["propia",account,days].append((cats,views,1000*comments/views if views and comments is not None else None,ret))
    samples=defaultdict(list)
    for rows in cohorts.values():
        if len(rows)<3:
            continue
        for i in range(1,4):
            vals=[r[i] for r in rows if r[i] is not None]
            if len(vals)<3:
                continue
            baseline=median(vals)
            if baseline<=0:
                continue
            for cats,*metrics in rows:
                value=metrics[i-1]
                if value is not None:
                    for cat in set(cats):
                        samples[cat,i].append(max(-1,min(1,value/baseline-1)))
    db.execute("CREATE TABLE IF NOT EXISTS editorial_bonus(category TEXT PRIMARY KEY,bonus REAL,support TEXT)")
    db.execute("DELETE FROM editorial_bonus")
    for cat in sorted({c for c,i in samples}):
        valid=[mean(v) for (c,i),v in samples.items() if c==cat and len(v)>=3]
        if valid:
            support={k:len(samples[cat,i]) for i,k in enumerate(("vistas","comentarios","retencion"),1)}
            # Positive-only support. Sparse and below-baseline categories stay eligible.
            db.execute("INSERT INTO editorial_bonus VALUES(?,?,?)",(cat,.05*max(0,mean(valid)),json.dumps(support)))


def main():
    import clips
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--datos",required=True,type=Path)
    p.add_argument("--resultados",type=Path)
    a=p.parse_args()
    with clips.database(a.datos) as db:
        publications(db,json.loads(a.resultados.read_text()) if a.resultados else [])
        rebuild(db)
        for row in db.execute("SELECT * FROM editorial_bonus ORDER BY bonus DESC"):
            print(*row)


if __name__=="__main__":
    main()
