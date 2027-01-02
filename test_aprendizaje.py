import json
import hashlib
from pathlib import Path
import tempfile
import unittest

import anotacion
import aprendizaje
import clips
import editorial
from comparar_motores import evaluate
import paquete


class Editorial(unittest.TestCase):
    def test_dictado(self):
        records=json.loads(Path(__file__).with_name("evaluacion_camilo.json").read_text())
        with tempfile.TemporaryDirectory() as tmp, clips.database(Path(tmp)) as db:
            db.execute("CREATE TABLE reference_files(digest TEXT)")
            db.executemany("INSERT INTO reference_files VALUES(?)",[(r["id"].ljust(64,"0"),) for r in records])
            for _ in range(2):
                anotacion.import_reviews(db,records)
            self.assertEqual(db.execute("SELECT count(*) FROM editorial_reviews").fetchone()[0],9)
            labels=[e["segundo"] for r in records for e in r["eventos"] if e["tipo"]=="corte_temporal"]
            self.assertEqual(evaluate([60.2,130.8],labels,1)["tp"],2)
            self.assertEqual(evaluate([60.2,130.8],labels)["tp"],0)
            db.execute("INSERT INTO reference_files VALUES(?)",(records[0]["id"].ljust(64,"1"),))
            with self.assertRaisesRegex(ValueError,"ambigua"):
                anotacion.import_reviews(db,records)
            self.assertEqual(anotacion.suggested_format("Se ve su setup"),"setup")

    def test_formato_por_referencia(self):
        with tempfile.TemporaryDirectory() as tmp, clips.database(Path(tmp)) as db:
            folder=Path(tmp)
            base=folder/"muestra.mp4"
            clips.run("ffmpeg","-v","error","-f","lavfi","-i","testsrc2=s=96x64:d=1",
                      "-c:v","libx264",str(base))
            digest=hashlib.sha256(base.read_bytes()).hexdigest()
            db.execute("CREATE TABLE reference_files(digest TEXT,source TEXT,member TEXT)")
            db.execute("INSERT INTO reference_files VALUES(?,?,?)",(digest,str(folder),base.name))
            anotacion.import_reviews(db,[dict(id=digest,revisado=True,formato="setup",dictado="Setup de ensayo",eventos=[])])
            anotacion.index_formats(db,folder)
            result=anotacion.nearest_format(db,base)
            self.assertEqual(result["vecinos"],[])
            self.assertEqual(result["sugerido"],"indeterminado")
            self.assertEqual(result["revision_del_mismo_video"]["formato"],"setup")
            self.assertIsInstance(anotacion.visual(base)["eventos"],list)

    def test_resultados(self):
        with tempfile.TemporaryDirectory() as tmp, clips.database(Path(tmp)) as db:
            posts=[]
            for i in range(7):
                clip=db.execute("INSERT INTO clips(name,state) VALUES(?,?)",(str(i),"descartado")).lastrowid
                cats=["humor natural"] if i<3 else []
                db.execute("INSERT INTO candidate_evidence VALUES(?,?,?,?)",(clip,.5,json.dumps(dict(categorias=cats)),""))
                posts.append(dict(cuenta="prueba",post=str(i),dias=7,clip=clip,
                                  vistas=200 if i<3 else 100,retencion=.8 if i<3 else .5,comentarios=None))
            aprendizaje.publications(db,posts+posts)
            aprendizaje.rebuild(db)
            bonus,support=db.execute("SELECT bonus,support FROM editorial_bonus").fetchone()
            self.assertTrue(0<bonus<=.05)
            self.assertEqual(json.loads(support),dict(vistas=3,comentarios=0,retencion=3))
            self.assertEqual(db.execute("SELECT count(*) FROM resultados_publicados").fetchone()[0],7)

    def test_exportar(self):
        with tempfile.TemporaryDirectory() as tmp, clips.database(Path(tmp)) as db:
            folder=Path(tmp)
            clips.run("ffmpeg","-v","error","-f","lavfi","-i","color=red:s=96x64:d=1","-c:v","libx264",str(folder/"demo.mp4"))
            clip=db.execute("INSERT INTO clips(name,start,end,state) VALUES('demo.mp4',0,1,'pendiente')").lastrowid
            out=folder/"paquete"
            with self.assertRaises(ValueError):
                paquete.export(db,folder,clip,out)
            db.execute("UPDATE clips SET state='aprobado'")
            cues=[dict(start=0,end=.8,text="Qué risa con Chanty")]
            _,signals,title=editorial.signals(0,1,cues,{"chanty"},.5,.2)
            db.execute("INSERT INTO candidate_evidence VALUES(?,?,?,?)",(clip,.6,json.dumps(dict(signals,subtitulos=cues)),title))
            paquete.export(db,folder,clip,out)
            record=json.loads((out/"publicacion.json").read_text())
            self.assertIn("#Chanty",record["hashtags"])
            self.assertIn("Chanty",record["texto_superior"])
            self.assertGreater((out/"portada.jpg").stat().st_size,0)
            dims=clips.run("ffprobe","-v","error","-select_streams","v:0","-show_entries","stream=width,height","-of","csv=p=0",str(out/"clip.mp4"))
            self.assertEqual(dims.strip(),b"720,1280")
            with self.assertRaises(FileExistsError):
                paquete.export(db,folder,clip,out)
