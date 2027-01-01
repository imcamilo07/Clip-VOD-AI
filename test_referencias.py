import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from types import SimpleNamespace

import clips
import contexto
import enlaces
import importar
import referencias


class Referencias(unittest.TestCase):
    def test_tandas_y_conflictos(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with clips.database(root) as db:
                for i in (1,2):
                    archive = root / f"{i}.zip"
                    with zipfile.ZipFile(archive, "w") as z:
                        z.writestr("uno/1234567890123456789.mp4", b"comun")
                        z.writestr("uno/1234567890123456789.comments.json", '[{"texto":"demo"}]')
                        if i == 2:
                            z.writestr("b/video.mp4", b"distinto")
                            z.writestr("meta.json", json.dumps({"videos":[
                                {"video_id":"1234567890123456789","stats":{"views":20},"comments":None},
                                {"video_id":"1234567890123456789","filename":"b/video.mp4"}]}))
                    importar.ingest(db, archive)
                    enlaces.rebuild(db)
                self.assertEqual(db.execute("SELECT count(distinct digest) FROM reference_files").fetchone()[0],2)
                linked = db.execute("SELECT record_json FROM reference_links WHERE digest IS NOT NULL").fetchall()
                self.assertEqual(len(linked),3)
                self.assertIn({"video_id":"1234567890123456789","stats":{"views":20},"comments":None},
                              [json.loads(r[0]) for r in linked])
                self.assertEqual(db.execute("SELECT evidence FROM reference_links WHERE digest IS NULL").fetchone()[0],
                                 "ambiguo/conflicto")

    def test_limites_de_conversacion(self):
        self.assertEqual(contexto.preserve_speech([(5,15,.5)], [(3,7),(14,17)], 20), [(3,17,.5)])

    def test_transcripcion_con_tiempos(self):
        from unittest.mock import Mock, patch
        model = Mock()
        model.transcribe.return_value = ([SimpleNamespace(start=.2,end=1.3,text=" hola ")],{})
        with patch.object(clips,"probe",return_value=(3,True)):
            self.assertEqual(referencias.transcript(Path("demo.mp4"),model),[dict(start=.2,end=1.3,text="hola")])
