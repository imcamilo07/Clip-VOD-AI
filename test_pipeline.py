import io
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import UUID
import zipfile

import clips
import kick


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_discovery_and_authorized_delivery(self):
        key, alias = (str(UUID(int=n)) for n in (1, 2))
        channel = {"slug": "westcol", "broadcaster_user_id": 123, "stream_title": "Demo",
                   "stream": {"is_live": True, "start_time": "2025-01-01T18:00:00Z"}}
        def response(request, timeout):
            if request == kick.VIDEOS:
                return io.BytesIO(f'<a href="/westcol/videos/{key}">Vídeo</a>'.encode())
            self.assertEqual(request.full_url, kick.CHANNEL_API)
            self.assertEqual(request.get_header("Authorization"), "Bearer demo")
            return io.BytesIO(json.dumps({"data": [channel]}).encode())
        inbox = self.root / "autorizados"
        inbox.mkdir()
        with patch.object(kick, "token", return_value="demo"), patch.object(kick, "urlopen", response):
            self.assertTrue(kick.cycle(self.root, inbox))
            with clips.database(self.root) as db:
                self.assertIsNone(db.execute("SELECT digest FROM recordings").fetchone()[0])
                self.assertEqual(db.execute("SELECT count(*) FROM clips").fetchone()[0], 0)
            video = inbox / (key + ".mp4")
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                            "testsrc2=size=128x72:rate=12:duration=3", str(video)], check=True)
            shutil.copyfile(video, inbox / (alias + ".mp4"))
            self.assertTrue(kick.cycle(self.root, inbox))
            with clips.database(self.root) as db:
                name, state = db.execute("SELECT name,state FROM clips").fetchone()
                self.assertEqual(state, "pendiente")
                self.assertAlmostEqual(clips.probe(self.root / name)[0], 3.0, places=1)
                db.execute("UPDATE clips SET state='descartado'")
            with patch.object(clips, "features", side_effect=AssertionError("Reanálisis")):
                self.assertTrue(kick.cycle(self.root, inbox))
            with clips.database(self.root) as db:
                self.assertEqual([r[0] for r in db.execute("SELECT state FROM clips")], ["descartado"])
                for table, count in [("transmissions", 1), ("recordings", 2), ("processed_media", 1)]:
                    self.assertEqual(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], count)

    def test_importer_rollback_and_duplicates(self):
        archives = []
        for index in range(2):
            archive = self.root / f"{index}.zip"
            archives.append(str(archive))
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr(f"{index}/a.mp4", b"same content")
                z.writestr("comments.json", '{"comentarios":["buen momento"]}')
        cmd = [sys.executable, str(Path(__file__).with_name("importar.py")), "--datos", str(self.root)]
        for _ in range(2):
            subprocess.run(cmd + ["--esperados", "1", *archives], check=True)
        with zipfile.ZipFile(archives[0], "a") as z:
            z.writestr("b.mp4", b"other")
        self.assertNotEqual(subprocess.run(cmd + ["--esperados", "257", *archives]).returncode, 0)
        with sqlite3.connect(self.root / "clips.sqlite") as db:
            self.assertEqual(db.execute("SELECT count(*) FROM reference_files").fetchone()[0], 2)
            bodies = db.execute("SELECT body FROM reference_documents").fetchall()
            self.assertEqual([json.loads(r[0])["comentarios"] for r in bodies], [["buen momento"]] * 2)


if __name__ == "__main__":
    unittest.main()
