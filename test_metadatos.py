import unittest
from informe import snapshot


class Metadatos(unittest.TestCase):
    def test_campos_reales(self):
        s=snapshot({"datos":{"antiguedad_segundos":"172800","estadisticas":{"likes":4},
                             "porcentaje_sobre_vistas":{"likes":0.4},"duracion_segundos":22,
                             "estado_comentarios":"parcial","vistas_promedio_por_hora_desde_publicacion":5}})
        self.assertEqual((s["edad_dias"],s["likes"],s["duracion_meta"],s["vistas_hora"]),(2,4,22,5))
        self.assertEqual(snapshot({"antiguedad_segundos":0})["edad_dias"],0)
        self.assertIsNone(snapshot({"porcentaje_sobre_vistas":{"likes":4}})["likes"])

    def test_fechas(self):
        for start,end,expected in [("2024-01-01T01:00:00+01:00","2024-01-02T00:00:00Z",1),
                                   ("mal","2024-03-01",None),("2024-03-02","2024-03-01",None)]:
            self.assertEqual(snapshot({"publicacion_utc":start,"descarga_utc":end})["edad_dias"],expected)
        self.assertIsNone(snapshot({"publicacion_local":"2024-01-01","descarga_utc":"2024-01-02"})["edad_dias"])
        self.assertEqual(snapshot({"publicacion_local":"2024-01-01","descarga_local":"2024-01-02"})["edad_dias"],1)
        self.assertEqual(snapshot({"antiguedad_al_descargar":"12 horas"})["edad_dias"],.5)
        for bad in (-1,"inf","nan",True,None):
            self.assertIsNone(snapshot({"antiguedad_segundos":bad})["edad_dias"])

    def test_restaurar_con_nueva_ruta(self):
        import sqlite3
        import tempfile
        from pathlib import Path
        import clips
        import importar
        import enlaces
        from respaldo import copy_database
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            media=root/"tanda"
            media.mkdir()
            (media/"demo.mp4").write_bytes(b"prueba")
            (media/"demo.json").write_text('{"autor":"demo","vistas":100}')
            with clips.database(root) as db:
                importar.ingest(db,media)
                enlaces.rebuild(db)
            copy_database(root/"clips.sqlite",root/"backup.sqlite")
            new=root/"nueva"
            media.rename(new)
            copy_database(root/"backup.sqlite",root/"restaurado.sqlite",{str(media):str(new)})
            with sqlite3.connect(root/"restaurado.sqlite") as db:
                for table in ("reference_files","reference_links","reference_documents"):
                    self.assertEqual(db.execute(f"SELECT DISTINCT source FROM {table}").fetchall(),[(str(new),)])
                self.assertEqual(db.execute("SELECT count(digest) FROM reference_links").fetchone()[0],1)
