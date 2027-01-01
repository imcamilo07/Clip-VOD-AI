"""Una emisión de prueba con tres entregas, pausa, reanudación y aprobación HTTP."""
from functools import partial
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.parse import urlencode
from urllib.request import urlopen

import clips
from informe import report
from respaldo import copy_database
from simular import deliver,similar


class SesionLocal(unittest.TestCase):
    def test_cobertura_de_edades_y_cohortes(self):
        with tempfile.TemporaryDirectory() as tmp,clips.database(Path(tmp)) as db:
            db.execute("CREATE TABLE reference_files(digest)")
            db.execute("CREATE TABLE reference_links(digest,source,member,record_key,record_json)")
            for i in range(257):
                meta=dict(autor="con_cohorte" if i<72 else f"unica{i}",vistas=100+i)
                if i<121:
                    meta["antiguedad_segundos"]=43200
                db.execute("INSERT INTO reference_files VALUES(?)",(str(i),))
                db.execute("INSERT INTO reference_links VALUES(?,'z','m','k',?)",(str(i),json.dumps(meta)))
            rows=report(db)
            self.assertEqual(sum(r["edad_dias"] is not None for r in rows),121)
            self.assertEqual(sum(r["vistas_sobre_mediana"] is not None for r in rows),72)

    def test_frontera_60_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            source=folder/"frontera.mp4"
            clips.run("ffmpeg","-v","error","-f","lavfi","-i","color=black:s=160x90:r=8:d=48",
                      "-f","lavfi","-i","testsrc2=size=160x90:rate=8:duration=20",
                      "-f","lavfi","-i","color=black:s=160x90:r=8:d=4","-f","lavfi","-i","anullsrc=r=8000",
                      "-filter_complex","[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]","-map","[v]","-map","3:a",
                      "-t","72","-c:v","libx264","-c:a","aac",str(source))
            source.with_suffix(".asr.json").write_text(json.dumps([
                dict(start=48,end=60,text="¿Te acordás de lo que dijo mi parcero?"),
                dict(start=60,end=68,text="¡Y apareció con el pastel! Jajaja.")]))
            cmd=[sys.executable,str(Path(__file__).with_name("simular.py")),str(source),
                 "--datos",str(folder),"--segmento","60","--duracion","12"]
            subprocess.run(cmd+["--max-entregas","1"],check=True)
            def active_scene():
                with clips.database(folder) as db:
                    return list(map(tuple,db.execute("SELECT a,b FROM stream_candidates WHERE a<68 AND b>48")))
            self.assertEqual(active_scene(),[(48,60)])
            subprocess.run(cmd,check=True)
            self.assertEqual(active_scene(),[(48,68)])
            with clips.database(folder) as db:
                item=db.execute("""SELECT c.id,c.name,e.signals FROM stream_candidates s JOIN clips c ON c.id=s.clip
                                   JOIN candidate_evidence e ON e.clip=c.id WHERE a=48 AND b=68""").fetchone()
                self.assertEqual(len(json.loads(item["signals"])["subtitulos"]),2)
                self.assertAlmostEqual(clips.probe(folder/item["name"])[0],20,delta=.25)
                panel=clips.panel(db,"test").decode()
                old=db.execute("SELECT clip FROM stream_superseded WHERE replacement=?",(item["id"],)).fetchone()[0]
                self.assertNotIn(f'src="/video/{old}"',panel)
                self.assertIn(f'src="/video/{item["id"]}"',panel)
            subprocess.run(cmd,check=True)
            self.assertEqual(active_scene(),[(48,68)])

    def test_simulacion(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            src=folder/"demo.mp4"
            clips.run("ffmpeg","-v","error","-f","lavfi","-i","testsrc2=size=160x90:rate=12:d=12",
                      "-f","lavfi","-i","anullsrc","-shortest","-c:v","libx264","-c:a","aac",str(src))
            src.with_suffix(".asr.json").write_text(json.dumps([dict(start=3,end=6,text="una frase entre entregas")]))
            add=clips.add
            def cut_power(*args,**kwargs):
                add(*args,**kwargs)
                raise InterruptedError("Fallo simulado tras escribir el candidato")
            with patch.object(clips,"add",side_effect=cut_power), self.assertRaises(InterruptedError):
                deliver(folder,src,4,3,1,0)
            with clips.database(folder) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM deliveries").fetchone()[0],0)
                self.assertEqual(db.execute("SELECT count(*) FROM clips").fetchone()[0],0)
            deliver(folder,src,4,3,1,0)
            with clips.database(folder) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM deliveries").fetchone()[0],1)
            deliver(folder,src,4,3,None,0)
            with clips.database(folder) as db:
                before=list(map(tuple,db.execute("SELECT a,b,clip FROM stream_candidates ORDER BY a")))
                self.assertTrue(any(a<4<b for a,b,_ in before))
                for i,(a,b,_) in enumerate(before):
                    self.assertFalse(any(similar(a,b,c,d) for c,d,_ in before[:i]))
                self.assertEqual(db.execute("SELECT count(*) FROM deliveries").fetchone()[0],3)
                speech=[s for r in db.execute("SELECT signals FROM candidate_evidence") for s in json.loads(r[0])["subtitulos"]]
                self.assertTrue(any(s["text"]=="una frase entre entregas" for s in speech))
            deliver(folder,src,4,3,None,0)
            with clips.database(folder) as db:
                self.assertEqual(before,list(map(tuple,db.execute("SELECT a,b,clip FROM stream_candidates ORDER BY a"))))
            handler=partial(clips.Review,folder=folder,token="prueba")
            with clips.ThreadingHTTPServer(("127.0.0.1",0),handler) as server:
                thread=Thread(target=server.serve_forever,daemon=True)
                thread.start()
                url=f"http://127.0.0.1:{server.server_port}/"
                def action(**fields):
                    with urlopen(url,urlencode(dict(token="prueba",**fields)).encode()) as response:
                        return response.read()
                try:
                    action(action="edit",id=before[0][2],start=0,end=1,encuadre="grupo",ancho=720,titulo="Prueba")
                    with clips.database(folder) as db:
                        child,name=db.execute("SELECT child,name FROM revisions JOIN clips ON id=child").fetchone()
                    meta=json.loads(clips.run("ffprobe","-v","error","-show_streams","-of","json",str(folder/name)))
                    self.assertEqual((meta["streams"][0]["width"],meta["streams"][0]["height"]),(720,1280))
                    self.assertIn(f'clip-{child}.mp4'.encode(),action(action="aprobado",id=child,nota="Prueba simulada"))
                finally:
                    server.shutdown()
                    thread.join()
            copy_database(folder/"clips.sqlite",folder/"backup.sqlite")
            with sqlite3.connect(folder/"backup.sqlite") as db:
                self.assertEqual(db.execute("SELECT state FROM clips WHERE id=?",(child,)).fetchone()[0],"aprobado")
