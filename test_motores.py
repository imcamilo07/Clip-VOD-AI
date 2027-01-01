import argparse
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

import clips
from comparar_motores import evaluate
from emitir_segmentos import emit
from vivo import run, segment_events


class Experimento(unittest.TestCase):
    def test_recepcion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root/"fixture.mp4"
            clips.run("ffmpeg","-v","error","-f","lavfi","-i","testsrc2=size=96x64:rate=10",
                      "-t","8","-c:v","libx264",str(source))
            inbox=root/"entrada"
            dbdir=root/"db"
            events=[dict(id=str(i),segundo=4.4,texto="😂") for i in (1,1,2,3)]
            emit(source,inbox,2,events)
            missing=inbox/"00000001.json"
            marker=missing.read_bytes()
            missing.unlink()
            args=argparse.Namespace(entrada=inbox,datos=dbdir,sesion="demo",antes=1,despues=1,
                duracion=2,retencion=1,min_mensajes=3,ventana_chat=1,retraso=1,seguir=False,consumir=True)
            run(args)
            with sqlite3.connect(dbdir/"clips.sqlite") as db:
                self.assertEqual(db.execute("select count(*) from live_parts").fetchone()[0],1)
            missing.write_bytes(marker)
            run(args)
            run(args)
            with sqlite3.connect(dbdir/"clips.sqlite") as db:
                self.assertEqual(db.execute("select sum(done) from live_parts").fetchone()[0],4)
                self.assertEqual(db.execute("select count(*) from live_chat").fetchone()[0],3)
                clips_out=db.execute("select start,end,name,state,signals from clips join candidate_evidence on clip=id").fetchall()
                self.assertEqual(len(clips_out),4)
                chat=[row for row in clips_out if "mensajes" in json.loads(row[4])]
                self.assertEqual(len(chat),1)
                self.assertEqual(chat[0][:2],(2.5,4.5))
                self.assertEqual(json.loads(chat[0][4])["emojis"],3)
                for start,end,name,state,_ in clips_out:
                    self.assertEqual(state,"pendiente")
                    self.assertAlmostEqual(clips.probe(dbdir/name)[0],end-start,delta=.15)
            self.assertEqual(len(list((dbdir/"buffer").rglob("*.mp4"))),1)
            self.assertFalse(list(inbox.glob("*.mp4")))

    def test_reloj_kick(self):
        event = dict(broadcaster={"channel_slug":"Westcol"},message_id="x",
                     created_at="2025-01-14T11:00:01.5-05:00",content="😂")
        manifest = dict(inicio_utc="2025-01-14T16:00:00Z",kick_chat=[event])
        self.assertEqual(list(segment_events(manifest)),[dict(id="x",segundo=1.5,texto="😂")])
        event["broadcaster"]["channel_slug"]="otro"
        with self.assertRaises(ValueError):
            list(segment_events(manifest))

    def test_calidad(self):
        self.assertEqual(evaluate([1,1.1,3],[1,5]),dict(tp=1,fp=2,fn=1))
