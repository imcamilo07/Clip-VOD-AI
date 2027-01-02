"""Prepara una carpeta privada para publicación manual en TikTok."""
import argparse
import json
from pathlib import Path
import shutil
import tempfile

import aprendizaje
import clips
import editorial
import montaje


def export(db, folder, clip, dest):
    if dest.exists():
        raise FileExistsError(dest)
    row=db.execute("SELECT * FROM clips WHERE id=? AND state='aprobado' AND id NOT IN (SELECT clip FROM stream_superseded)",(clip,)).fetchone()
    if not row:
        raise ValueError("Selecciona una versión activa aprobada")
    original=folder/row["name"]
    duration,_=clips.probe(original)
    evidence=aprendizaje.evidence(db,clip)
    signals=json.loads(evidence[0]) if evidence else {}
    recipe=db.execute("SELECT title FROM edit_recipes WHERE clip=?",(clip,)).fetchone()
    edited=db.execute("SELECT 1 FROM revisions WHERE child=?",(clip,)).fetchone()
    cues=[s for s in signals.get("subtitulos",[]) if row["start"]<=s["start"]<s["end"]<=row["end"]+.01]
    title=recipe[0] if recipe else (evidence[1] if evidence and not edited else "")
    description=title or (cues[0]["text"] if cues else "Un momento del directo.")
    names=set(editorial.tokens(" ".join(s["text"] for s in cues)+" "+description))
    tags=["#ClipsEnEspañol"]+["#"+name for name in sorted({editorial.ALIASES[n].replace(" ","") for n in names & editorial.ALIASES.keys()})]
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage=Path(tmp)/"entrega"
        stage.mkdir()
        video=stage/"clip.mp4"
        if edited:
            shutil.copyfile(original,video)
        else:
            local=[(s["start"]-row["start"],s["end"]-row["start"],s["text"]) for s in cues]
            montaje.render(original,video,0,duration,"grupo",720,title,local)
        clips.run("ffmpeg","-v","error","-ss",str(duration*.4),"-i",str(video),"-frames:v","1","-q:v","2",str(stage/"portada.jpg"))
        if not (stage/"portada.jpg").is_file():
            clips.run("ffmpeg","-v","error","-i",str(video),"-frames:v","1",str(stage/"portada.jpg"))
        payload=dict(clip=clip,descripcion=description,hashtags=tags,texto_superior=title,
                     texto_sugerido=description+"\n"+" ".join(tags))
        (stage/"publicacion.json").write_text(json.dumps(payload,ensure_ascii=False,indent=2)+"\n")
        (stage/"texto.txt").write_text(payload["texto_sugerido"]+"\n")
        stage.rename(dest)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--datos",required=True,type=Path)
    p.add_argument("--clip",required=True,type=int)
    p.add_argument("--salida",required=True,type=Path)
    a=p.parse_args()
    with clips.database(a.datos) as db:
        export(db,a.datos,a.clip,a.salida)
