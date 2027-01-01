import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import clips
import informe
import kick
import montaje
import revision_escenas


class Revision(unittest.TestCase):
    def test_geometria(self):
        import cv2
        rng=np.random.default_rng(4)
        a=rng.integers(0,256,(240,320),dtype=np.uint8)
        pan=cv2.warpAffine(a,np.float32([[1,0,20],[0,1,0]]),(320,240))
        zoom=cv2.warpAffine(a,cv2.getRotationMatrix2D((160,120),0,1.14),(320,240))
        subject=a.copy()
        subject[80:160,100:170]=0
        self.assertEqual(revision_escenas.movement(a,pan),"posible cámara")
        self.assertEqual(revision_escenas.movement(a,zoom),"posible zoom")
        self.assertEqual(revision_escenas.movement(a,subject),"posible movimiento local")
        self.assertEqual(revision_escenas.movement(a,rng.integers(0,256,a.shape,dtype=np.uint8)),"posible corte")

    def test_experimentacion(self):
        rows=np.random.default_rng(4).random((600,4))
        details={}
        batch=clips.ranked_ranges(rows,600,15,5,details=details,experiment=20)
        self.assertEqual(len(batch),5)
        self.assertEqual(sum(bool(details.get((a,b),({},''))[0].get('experimental')) for a,b,_ in batch),1)
        self.assertEqual(informe.categories("Me acuerdo de mi mamá"),["memes cotidianos colombianos","anécdotas"])

    def test_medidas(self):
        with tempfile.TemporaryDirectory() as t, clips.database(Path(t)) as db:
            db.execute("CREATE TABLE reference_files(digest TEXT)")
            db.execute("CREATE TABLE reference_links(digest,source,member,record_key,record_json)")
            for n in (100,200,300):
                db.execute("INSERT INTO reference_files VALUES(?)",(str(n),))
                body=json.dumps(dict(datos=dict(autor="demo",edad_dias=None,age_days=4,views=n,shareCount=3)))
                db.execute("INSERT INTO reference_links VALUES(?,?,?,?,?)",(str(n),"z","file","1",body))
            result=informe.report(db)
            self.assertEqual(result[0]["vistas_sobre_mediana"],.5)
            self.assertEqual(result[0]["compartidos_por_mil"],30)
            self.assertIsNone(result[0]["comentarios_por_mil"])
            self.assertIsNone(result[0]["reacciones_grupales"])

    def test_pausa(self):
        with tempfile.TemporaryDirectory() as t, clips.database(Path(t)) as db:
            db.execute("UPDATE worker_control SET paused=1")
            with patch.object(kick.time,"sleep",side_effect=lambda _:db.execute("UPDATE worker_control SET paused=0")) as wait:
                kick.check_pause(db)
            wait.assert_called_once()

    def test_recortar_version_editada(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with clips.database(root) as db:
                db.execute("INSERT INTO clips VALUES(1,'vod','base.mp4',10,20,'pendiente')")
                row=db.execute("SELECT * FROM clips").fetchone()
                with patch.object(montaje,"render") as render:
                    clips.edit_copy(db,root,row,2,8,False,mode="grupo",title="Uno",cues=[(3,5,"Hola")])
                    child=db.execute("SELECT * FROM clips ORDER BY id DESC LIMIT 1").fetchone()
                    clips.edit_copy(db,root,child,1,4,False,mode="centro",title="Dos",cues=[(1,3,"Hola")])
                args=render.call_args.args
                self.assertEqual((args[0],args[2],args[3],args[-1]),(root/"base.mp4",3,6,[(3,5,"Hola")]))
                recipe=db.execute("SELECT * FROM edit_recipes ORDER BY clip DESC LIMIT 1").fetchone()
                self.assertEqual(recipe["original"],1)
                self.assertEqual(json.loads(recipe["cues"]),[[0,2,"Hola"]])

    def test_exportar(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t); src=root/"fuente.mp4"
            clips.run("ffmpeg","-loglevel","error","-f","lavfi","-i","color=blue:s=160x90:d=1",
                      "-f","lavfi","-i","anullsrc","-shortest","-c:v","libx264","-c:a","aac",str(src))
            for w,mode in [(720,"auto"),(1080,"centro")]:
                target=root/f"prueba-{w}.mp4"
                montaje.render(src,target,0,1,mode,w,"Mi parcero",[(.2,.8,"Buenos días")])
                meta=json.loads(clips.run("ffprobe","-v","error","-show_streams","-of","json",str(target)))["streams"]
                self.assertEqual((meta[0]["width"],meta[0]["height"],meta[0]["codec_name"],meta[1]["codec_name"]),
                                 (w,w*16//9,"h264","aac"))
