"""Exporta estadísticas privadas por contenido, con procedencia y valores faltantes."""
import argparse
from collections import defaultdict
import csv
from datetime import datetime, timezone
from functools import lru_cache
import json
import math
import os
import re
from pathlib import Path
from statistics import median

import editorial


@lru_cache(maxsize=8)
def rules(path):
    data = json.loads(Path(path).read_text())
    if not isinstance(data,dict) or not all(isinstance(k,str) and isinstance(v,list) and
            all(isinstance(t,str) and editorial.tokens(t) for t in v) for k,v in data.items()):
        raise ValueError("Categorías inválidas")
    return {k:[" "+" ".join(editorial.tokens(t))+" " for t in v] for k,v in data.items()}


def categories(text):
    text = " "+" ".join(editorial.tokens(text))+" "
    path = os.getenv("CLIP_CATEGORIES") or str(Path(__file__).with_name("categorias.json"))
    return [k for k,terms in rules(path).items() if any(t in text for t in terms)]


def fields(record):
    if not isinstance(record,dict):
        return {}
    data = record.get("datos",record)
    if not isinstance(data,dict):
        return {}
    flat = {}
    def visit(node):
        for k,v in node.items():
            key = "".join(editorial.tokens(k.replace("_"," ")))
            if key=="porcentajesobrevistas" and isinstance(v,(dict,int,float,str)):
                flat.setdefault(key,v)
                continue
            if key=="comentariospopulares" and isinstance(v,list):
                flat.setdefault("ncomentariospopulares",len(v))
            if key=="antiguedadaldescargar" and isinstance(v,dict):
                for unit in ("segundos","dias"):
                    if unit in v:
                        flat.setdefault("antiguedad"+unit,v[unit])
            if key in {"comments","comentarios","comentariospopulares","music","sound","audio","porcentajesobrevistas"} and isinstance(v,(dict,list)):
                continue
            if isinstance(v,dict):
                visit(v)
            elif not isinstance(v,(dict,list)):
                flat.setdefault(key,v)
    visit(data)
    return flat


def num(data,*keys):
    for k in keys:
        try:
            if isinstance(data[k],bool):
                continue
            v = float(data[k])
            if math.isfinite(v) and v>=0:
                return v
        except (ValueError,TypeError,KeyError):
            pass


def date(value, assume_utc=True):
    try:
        if str(value).isdigit():
            n = int(value)
            return datetime.fromtimestamp(n/1000 if n>10**11 else n,timezone.utc)
        d = datetime.fromisoformat(str(value).replace("Z","+00:00"))
        return d if d.tzinfo or not assume_utc else d.replace(tzinfo=timezone.utc)
    except (ValueError,OverflowError,OSError):
        return None


def snapshot(raw):
    f = fields(raw)
    first = lambda *keys: next((f[k] for k in keys if f.get(k) is not None),None)
    seconds = num(f,"antiguedadsegundos")
    age = seconds/86400 if seconds is not None else num(f,"agedays","antiguedaddias","diasdesdepublicacion")
    if age is None:
        # Local timestamps without offsets can only be compared with each other.
        utc_start = ("publicacionutc","createtime","publishedat","fechapublicacion")
        utc_end = ("descargautc","downloadedat","fechadescarga","collectedat")
        starts = [date(f.get(k)) for k in utc_start]+[date(f.get("publicacionlocal"),False)]
        ends = [date(f.get(k)) for k in utc_end]+[date(f.get("descargalocal"),False)]
        age = next(((end-start).total_seconds()/86400 for start in starts for end in ends
                    if start and end and bool(start.tzinfo)==bool(end.tzinfo) and end>=start),None)
    if age is None:
        label=str(f.get("antiguedadaldescargar","")).strip().casefold()
        units={"s":1,"segundo":1,"segundos":1,"minuto":60,"minutos":60,
               "hora":3600,"horas":3600,"día":86400,"días":86400,"dia":86400,"dias":86400}
        match=re.fullmatch(r"(?:hace )?(\d+(?:[.,]\d+)?)\s*("+"|".join(units)+")",label)
        if match:
            number=float(match[1].replace(",","."))
            if math.isfinite(number):
                age=number*(units[match[2]]/86400)
    account = first("uniqueid","username","cuenta","autor","author")
    return dict(cuenta=str(account).strip().lower().lstrip("@") if account else None,edad_dias=age,
                duracion_meta=num(f,"duracionsegundos","durationseconds"),likes=num(f,"diggcount","likes","megusta"),
                porcentaje_sobre_vistas=f.get("porcentajesobrevistas"),n_comentarios_recogidos=num(f,"ncomentariospopulares"),
                seguidores=num(f,"seguidoresautor","followercount"),estado_comentarios=first("estadocomentarios"),
                vistas_hora=num(f,"vistaspromedioporhoradesdepublicacion"),
                vistas=num(f,"playcount","views","viewcount","visualizaciones","vistas","reproducciones"),
                compartidos=num(f,"sharecount","shares","compartidos"),guardados=num(f,"collectcount","saves","guardados"),
                comentarios=num(f,"commentcount","comments","comentarios","totalcomentarios"))


def exists(db,table):
    return db.execute("SELECT 1 FROM sqlite_master WHERE name=?",(table,)).fetchone() is not None


def report(db, annotations=(), role_config=None, asr_config=None, metadata_only=False):
    if not exists(db,"reference_files"):
        return []
    manual = {r["id"]:r for r in annotations if r["reviewed"]}
    rows = []
    for digest, in db.execute("SELECT DISTINCT digest FROM reference_files ORDER BY digest"):
        candidates = []
        if exists(db,"reference_links"):
            for doc,key,body in db.execute("SELECT member,record_key,record_json FROM reference_links WHERE digest=? ORDER BY source,member,record_key",(digest,)):
                s=snapshot(json.loads(body))
                candidates.append((s,doc,key))
        stats,doc,key = max(candidates,key=lambda entry: (entry[0]["vistas"] is not None,entry[0]["edad_dias"] is not None,sum(v is not None for v in entry[0].values())),default=(snapshot({}),None,None))
        obs = defaultdict(dict)
        if not metadata_only and exists(db,"observations"):
            for stage,config,result in db.execute("SELECT stage,config,result FROM observations WHERE digest=? ORDER BY config",(digest,)):
                obs[stage][config]=json.loads(result)
        av = obs["av"].get("v2") or obs["av"].get("v1",{})
        def choose(stage,config):
            if config:
                return config,obs[stage].get(config)
            if len(obs[stage])==1:
                return next(iter(obs[stage].items()))
            return None,None
        rc,roles=choose("roles",role_config)
        ac,speech=choose("asr",asr_config)
        cats=categories(" ".join(s["text"] for s in speech)) if speech is not None else None
        item=dict(sha256=digest,**stats,documento=doc,registro=key,duracion=av.get("duration",stats["duracion_meta"]),
                  formato=av.get("framing"),cortes_min=av.get("cuts_per_minute"),categorias=cats,
                  reacciones_grupales=sum(e["type"]=="reacción grupal" for e in manual[digest]["labels"]) if digest in manual else None,
                  config_roles=rc,config_asr=ac)
        for label,field in [("texto superior candidato a meme","texto_meme"),("subtítulo probable","subtitulos")]:
            item[field]=any(r["role"]==label for r in roles) if roles is not None else None
        item["zonas"]=sorted({r["zone"] for r in roles}) if roles is not None else None
        if item["vistas_hora"] is None and stats["edad_dias"] and stats["vistas"] is not None:
            item["vistas_hora"]=stats["vistas"]/(24*stats["edad_dias"])
        for k in ("compartidos","guardados","likes","comentarios"):
            item[k+"_por_mil"]=1000*stats[k]/stats["vistas"] if stats["vistas"] and stats[k] is not None else None
        age=stats["edad_dias"]
        item["grupo_edad"]=None if age is None else "0–7" if age<8 else "8–30" if age<31 else "31–90" if age<91 else "91+"
        rows.append(item)
    groups=defaultdict(list)
    for r in rows:
        if r["cuenta"] and r["grupo_edad"] and r["vistas"] is not None:
            groups[r["cuenta"],r["grupo_edad"]].append(r["vistas"])
    for r in rows:
        peers=groups[r["cuenta"],r["grupo_edad"]]
        base=median(peers) if len(peers)>=3 else None
        r.update(n_cohorte=len(peers),vistas_sobre_mediana=r["vistas"]/base if base and r["vistas"] is not None else None)
    return rows


def summary(rows):
    metrics = {}
    for field in ("edad_dias","likes_por_mil","vistas_hora","duracion","cortes_min","compartidos_por_mil","guardados_por_mil",
                  "comentarios_por_mil","vistas_sobre_mediana","reacciones_grupales"):
        values=[r[field] for r in rows if r[field] is not None]
        metrics[field]={"n":len(values),"mediana":median(values) if values else None}
    coverage={}
    for field in ("subtitulos","texto_meme"):
        known=[r[field] for r in rows if r[field] is not None]
        coverage[field]={"analizados":len(known),"presentes":sum(known)}
    groups={}
    for r in rows:
        for c in r["categorias"] or []:
            groups[c]=groups.get(c,0)+1
    return dict(contenidos=len(rows),metricas=metrics,textos=coverage,
                categorias=groups,con_transcripcion=sum(r["categorias"] is not None for r in rows))


if __name__=="__main__":
    import clips
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--datos",type=Path,required=True)
    p.add_argument("--salida",type=Path,required=True)
    p.add_argument("--anotaciones",type=Path)
    p.add_argument("--roles")
    p.add_argument("--asr")
    p.add_argument("--solo-metadatos",action="store_true",help="Omitir observaciones audiovisuales ya guardadas")
    args=p.parse_args()
    labels=json.loads(args.anotaciones.read_text()) if args.anotaciones else []
    with clips.database(args.datos) as db:
        rows=report(db,labels,args.roles,args.asr,args.solo_metadatos)
    if not rows:
        p.error("Biblioteca sin referencias")
    args.salida.mkdir(parents=True,exist_ok=True)
    (args.salida/"referencias.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2))
    with (args.salida/"referencias.csv").open("w",newline="",encoding="utf-8") as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v for k,v in row.items()})
    (args.salida/"resumen.json").write_text(json.dumps(summary(rows),ensure_ascii=False,indent=2))
    print(f"{len(rows)} contenidos únicos exportados")
