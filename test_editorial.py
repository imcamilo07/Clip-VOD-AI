import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

import clips
import editorial
import enlaces
import importar
import referencias


class Editorial(unittest.TestCase):
    def test_publication_map_and_community(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            archive = folder / "consolidado.zip"
            data = {}
            with zipfile.ZipFile(archive, "w") as z:
                for n in range(2):
                    content = str(n).encode()
                    digest = hashlib.sha256(content).hexdigest()
                    path = f"videos/{digest}.mp4"
                    z.writestr(path,content)
                    rec = dict(zip="previo.zip",archivo="otro.mp4",video=path,
                               datos={"top_comments":[{"text":"Qué risa con Chanty","likes":5}]})
                    data[str(123450+n)] = [rec, rec]
                missing = "0"*64
                z.writestr(f"videos/{missing}.mp4",b"hash incorrecto")
                data["999"] = [dict(video=f"videos/{missing}.mp4")]
                z.writestr("ClipVOD-v3.json", json.dumps(data))
            with clips.database(folder) as db:
                importar.ingest(db,archive)
                enlaces.rebuild(db)
                rows = db.execute("SELECT record_key,digest FROM reference_links").fetchall()
                self.assertEqual(len(rows),5)
                self.assertEqual(sum(r[1] is not None for r in rows),4)
                self.assertEqual(editorial.community(db)[0],2)
                self.assertIn("chanty",editorial.topics(db))
                self.assertEqual(editorial.community(db)[0],2)

    def test_caption_types_and_signals(self):
        rows = [dict(second=i,text={"superior":"Mi parcero","inferior":"Que risa"}) for i in (0,1)]
        speech = [dict(start=0,end=2,text="Qué risa con Chanty")]
        labels = editorial.classify(rows,speech)
        self.assertEqual({x["role"] for x in labels},{"subtítulo probable","texto superior candidato a meme"})
        score, metrics, caption = editorial.signals(0,2,speech,{"chanty"},.5,.7)
        self.assertTrue(0<score<=1)
        self.assertEqual(metrics["humor"],1)
        self.assertIn("parcero",caption)
        self.assertEqual(editorial.signals(0,2,[],set(),.54,.5)[0],.54)

    def test_moderate_cut(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"dos.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=black:s=128x72:d=1",
                            "-f","lavfi","-i","color=0x202020:s=128x72:d=1","-filter_complex",
                            "[0:v][1:v]concat=n=2:v=1:a=0","-c:v","libx264",str(path)],check=True)
            result = referencias.audiovisual(path)
            self.assertEqual(result["legacy_cuts"],[])
            self.assertEqual(result["scene_changes"],[1.0])
