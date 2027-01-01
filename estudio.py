"""Estudio descriptivo por metadatos y revisión de vocabulario privado."""
import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
from statistics import median

import clips
import informe


def describe(rows):
    metrics=("duracion","edad_dias","vistas","vistas_hora","vistas_sobre_mediana","likes_por_mil",
             "compartidos_por_mil","guardados_por_mil","comentarios_por_mil","seguidores")
    groups=defaultdict(list)
    for r in rows:
        sec=r["duracion"]
        band="desconocida" if sec is None else "<15 s" if sec<15 else "15–29 s" if sec<30 else "30–59 s" if sec<60 else "60+ s"
        ratio=r["vistas_sobre_mediana"]
        level="desconocido" if ratio is None else "superior" if ratio>1 else "inferior" if ratio<1 else "mediana"
        for dim,name in [("total","todos"),("duración",band),("rendimiento",level),("cuenta",r["cuenta"]),
                         ("estado comentarios",r["estado_comentarios"])]:
            groups[dim,str(name) if name is not None else "desconocido"].append(r)
    result=[]
    for (dim,name),group in sorted(groups.items()):
        for metric in metrics:
            values=[r[metric] for r in group if r[metric] is not None]
            result.append(dict(dimension=dim,grupo=name,metrica=metric,n_total=len(group),n_valido=len(values),
                               n_ausente=len(group)-len(values),mediana=median(values) if values else None))
    return result


def export(path,name,rows,keys):
    (path/(name+".json")).write_text(json.dumps(rows,ensure_ascii=False,indent=2))
    with (path/(name+".csv")).open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--datos",type=Path,required=True)
    p.add_argument("--salida",type=Path,required=True)
    p.add_argument("--revisiones",type=Path,help="Lista JSON de fichas editoriales")
    args=p.parse_args()
    args.salida.mkdir(parents=True,exist_ok=True)
    with clips.database(args.datos) as db:
        rows=informe.report(db,metadata_only=True)
        if not rows:
            p.error("Falta una biblioteca importada")
        stats=describe(rows)
        export(args.salida,"estudio",stats,stats[0].keys())
        db.execute("""CREATE TABLE IF NOT EXISTS knowledge_reviews(term TEXT PRIMARY KEY,kind TEXT,
            status TEXT,note TEXT,digest TEXT,second REAL)""")
        if args.revisiones:
            for r in json.loads(args.revisiones.read_text()):
                if r["tipo"] not in ("expresión","apodo","frase","posible broma interna","vocabulario colombiano","mención conjunta"):
                    p.error("Tipo de ficha no válido")
                if r["estado"] not in ("pendiente","confirmado editorialmente","descartado","aparición verificada"):
                    p.error("Estado no válido")
                digest,sec=r.get("sha256"),r.get("segundo")
                if digest and not db.execute("SELECT 1 FROM reference_files WHERE digest=?",(digest,)).fetchone():
                    p.error("Referencia desconocida")
                if r["estado"]=="aparición verificada" and not (digest and isinstance(sec,(int,float)) and 0<=sec<float("inf")):
                    p.error("Una aparición verificada necesita vídeo y segundo")
                db.execute("INSERT OR REPLACE INTO knowledge_reviews VALUES(?,?,?,?,?,?)",
                           (r["termino"],r["tipo"],r["estado"],r.get("nota",""),digest,sec))
        evidence=defaultdict(set)
        kinds={}
        for table,key,kind in [("community_evidence","term","expresión"),("phrase_evidence","phrase","frase"),
                               ("community_comentions","first_name || ' + ' || second_name","mención conjunta")]:
            if informe.exists(db,table):
                for term,digest in db.execute(f"SELECT {key},digest FROM {table}"):
                    evidence[term].add(digest)
                    kinds[term]=kind
        if informe.exists(db,"community_aliases"):
            for alias, in db.execute("SELECT alias FROM community_aliases"):
                kinds[alias]="apodo"
        reviews={r[0]:r for r in db.execute("SELECT * FROM knowledge_reviews")}
        counts={}
        if informe.exists(db,"community_topics"):
            counts.update({r[0]:(r[1],r[2]) for r in db.execute("SELECT term,comments_count,likes FROM community_topics")})
        if informe.exists(db,"phrase_counts"):
            counts.update({r[0]:(r[1],None) for r in db.execute("SELECT phrase,n_comments FROM phrase_counts")})
        items=[]
        for term in sorted(kinds.keys() | reviews.keys()):
            review=reviews.get(term)
            items.append(dict(termino=term,tipo=review[1] if review else kinds[term],
                              estado=review[2] if review else "pendiente",nota=review[3] if review else "",
                              sha256=review[4] if review else None,segundo=review[5] if review else None,
                              n_comentarios=counts.get(term,(None,None))[0],likes=counts.get(term,(None,None))[1],
                              n_referencias=len(evidence[term]),evidencias=" ".join(sorted(evidence[term]))))
        keys=("termino","tipo","estado","nota","sha256","segundo","n_comentarios","likes","n_referencias","evidencias")
        export(args.salida,"conocimiento",items,keys)
    print(f"{len(rows)} referencias; {len(items)} fichas. Resultados descriptivos.")


if __name__=="__main__":
    main()
