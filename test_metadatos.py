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
