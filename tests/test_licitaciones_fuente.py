"""Fuente parada de la Plataforma: plan B con el zip mensual y aviso por Telegram (sin red)."""
import datetime as dt
import io
import unittest
import unittest.mock
import zipfile

from radar import licitaciones as L

AHORA = dt.datetime(2026, 12, 6, 10, 0, tzinfo=dt.timezone.utc)
ATOM = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>https://x/1</id><updated>{u}</updated>
<title>t</title><link href="https://x/1"/></entry></feed>"""


class BotFalso:
    token = "t"
    subs = [1]

    def __init__(self):
        self.enviados = []

    def texto_todos(self, t):
        self.enviados.append(t)


class FuenteParada(unittest.TestCase):
    def test_parada_y_activa(self):
        self.assertTrue(L.fuente_parada("2026-11-30T20:15:26.312+01:00", AHORA))
        self.assertFalse(L.fuente_parada("2026-12-06T08:00:00+01:00", AHORA))
        self.assertTrue(L.fuente_parada(None, AHORA))

    def test_avisa_una_vez_por_parada_y_cuando_vuelve(self):
        """17-dic-2026: el aviso diario cansaba. Uno al pararse, recordatorio semanal y otro al volver."""
        est, bot = {}, BotFalso()
        marcas = {"estado": "2026-11-30T20:15:26.312+01:00"}
        t = L.avisar_fuente_parada(est, bot, marcas, ahora=AHORA)
        self.assertIn("30/11 a las 20:15", t)
        for horas in (3, 24, 72, 144):
            L.avisar_fuente_parada(est, bot, marcas, ahora=AHORA + dt.timedelta(hours=horas))
        self.assertEqual(len(bot.enviados), 1)
        L.avisar_fuente_parada(est, bot, marcas, ahora=AHORA + dt.timedelta(days=7))
        self.assertEqual(len(bot.enviados), 2)
        L.avisar_fuente_parada(est, bot, {"estado": "2026-12-14T09:00:00+01:00"}, ahora=AHORA + dt.timedelta(days=8))
        self.assertIn("vuelve a publicar", bot.enviados[-1])
        self.assertNotIn("aviso_parada", est["licitaciones"])

    def test_agregadas_paradas_no_avisan(self):
        est, bot = {}, BotFalso()
        L.avisar_fuente_parada(est, bot, {"estado": "2026-12-06T09:00:00+01:00", "agregadas": None}, ahora=AHORA)
        self.assertEqual(bot.enviados, [])

    def test_prueba_no_envia_ni_marca(self):
        est, bot = {}, BotFalso()
        L.avisar_fuente_parada(est, bot, {"estado": None, "agregadas": None}, prueba=True, ahora=AHORA)
        self.assertEqual(bot.enviados, [])
        self.assertNotIn("aviso_parada", est.get("licitaciones", {}))

    def test_zip_mensual(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("licitacionesPerfilesContratanteCompleto3.atom", ATOM.format(u="2026-12-05T18:00:00+01:00"))
        pedidas = []

        def obtener(url):
            pedidas.append(url)
            return buf.getvalue() if url.endswith("_202612.zip") else None

        with unittest.mock.patch.object(L, "parsear", lambda b: ([{"id": "1", "actualizado": "2026-12-05T18:00:00+01:00"}], None)):
            ents = L.leer_zip_mensual("estado", hoy=dt.date(2026, 12, 2), obtener=obtener)
        self.assertEqual([e["id"] for e in ents], ["1"])
        self.assertTrue(any(u.endswith("_202611.zip") for u in pedidas))  # primeros días: también el mes anterior
        self.assertEqual(L.leer_zip_mensual("estado", hoy=dt.date(2026, 12, 20), obtener=lambda u: b"no es zip"), [])



def _iso(dias):
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=dias)).isoformat()


class LeerFuente(unittest.TestCase):
    """Red simulada: {url: (días de antigüedad de cada licitación, url siguiente)}."""

    def leer(self, paginas, hasta, de_zip=()):
        def parsear(b):
            dias, sig = paginas[b.decode()]
            return [{"id": str(d), "actualizado": _iso(d)} for d in dias], sig
        with unittest.mock.patch.object(L, "parsear", parsear), \
                unittest.mock.patch.object(L, "leer_zip_mensual",
                                           lambda *a, **k: [{"id": f"z{d}", "actualizado": _iso(d)} for d in de_zip]):
            return L.leer_fuente("estado", "p0", hasta, obtener=lambda u: u.encode() if u in paginas else None)

    def test_pagina_solo_con_bajas_no_corta(self):
        ents, marca, n = self.leer({"p0": ([], "p1"), "p1": ([0.1, 5], "p2")}, _iso(4))
        self.assertEqual((len(ents), n, marca[:16]), (2, 2, _iso(0.1)[:16]))

    def test_atraso_mayor_que_el_tope_se_completa_con_el_zip(self):
        pags = {f"p{i}": ([i * 0.1], f"p{i + 1}") for i in range(40)}
        ents, marca, n = self.leer(pags, _iso(3.5), de_zip=(0.5, 2, 3.4))
        self.assertEqual(n, L.MAX_PAGINAS)
        self.assertIn("z3.4", [x["id"] for x in ents])
        self.assertEqual(marca[:16], _iso(0)[:16])

    def test_atraso_de_dias_va_directo_al_zip(self):
        pags = {f"p{i}": ([i * 0.1], f"p{i + 1}") for i in range(40)}
        ents, marca, n = self.leer(pags, _iso(10), de_zip=(0.05, 9.9))
        self.assertEqual((n, marca[:16]), (1, _iso(0.05)[:16]))  # hueco de 72 min: se releerá
        self.assertIn("z9.9", [x["id"] for x in ents])

    def test_sin_zip_la_marca_no_avanza(self):
        pags = {f"p{i}": ([i * 0.1], f"p{i + 1}") for i in range(40)}
        hasta = _iso(10)
        self.assertEqual(self.leer(pags, hasta)[1], hasta)

    def test_hueco_entre_paginas_y_zip_marca_hasta_el_zip(self):
        pags = {f"p{i}": ([i * 0.1], f"p{i + 1}") for i in range(40)}
        self.assertEqual(self.leer(pags, _iso(10), de_zip=(3, 9))[1][:16], _iso(3)[:16])

    def test_caida_a_mitad_no_avanza(self):
        hasta = _iso(10)
        self.assertEqual(self.leer({"p0": ([0.1], "p1")}, hasta)[1], hasta)


    def test_sin_tiempo_deja_pendientes_y_conserva_lo_leido(self):
        x = {"ambito": "espana", "estado": "PUB", "titulo": "t"}
        ult = {str(i): dict(x, id=str(i)) for i in range(3)}
        horas = iter([0, 1, 99999, 99999])
        est = {"licitaciones": {}}

        def revisar(y, cache):
            cache[y["id"]] = {"puede": False, "nota": "n"}
            return cache[y["id"]]
        with unittest.mock.patch.object(L, "revisar_pliegos", revisar), \
                unittest.mock.patch.object(L, "en_plazo", lambda y: True):
            L.seleccionar(ult, est, reloj=lambda: next(horas))
        self.assertEqual(est["licitaciones"]["pendiente"], 2)
        self.assertEqual(list(est["licitaciones"]["requisitos"]), ["0"])


class DescargaLenta(unittest.TestCase):
    def test_corta_si_se_pasa_del_total_y_lee_entero_si_no(self):
        import io
        reloj = iter(range(0, 1000, 100)).__next__
        self.assertIsNone(L._leer(io.BytesIO(b"x" * (5 << 20)), fin=250, reloj=reloj))
        self.assertEqual(L._leer(io.BytesIO(b"x" * (3 << 20)), fin=1e12), b"x" * (3 << 20))

if __name__ == "__main__":
    unittest.main()


class Cataluna(unittest.TestCase):
    FILA = {"nom_ambit": "Entitats de l'administració local", "nom_organ": "Ajuntament de Tarragona",
            "codi_expedient": "2026/4516-G626_1", "tipus_contracte": "Serveis", "procediment": "Contracte menor",
            "fase_publicacio": "Anunci de licitació",
            "denominacio": "Servei de revisió i depuració de les dades dels tercers registrats a l’aplicació",
            "valor_estimat_contracte": "14950", "codi_nuts": "ES514", "lloc_execucio": "Tarragona",
            "termini_presentacio_ofertes": "2026-12-15T14:00:00.000", "data_publicacio_anunci": "2026-12-10T08:28:00.000",
            "codi_cpv": "72322000-8", "pressupost_licitacio_sense": "14950",
            "enllac_publicacio": {"url": "https://contractaciopublica.cat/ca/detall-publicacio/f3b5/300965289"},
            "id_intern": "f3b5"}

    def test_parsea_y_agrupa_lotes(self):
        e = L.parsear_cataluna([self.FILA, dict(self.FILA, id_intern="f3b5_1")])
        self.assertEqual(len(e), 1)
        x = e[0]
        self.assertEqual((x["id"], x["estado"], x["tipo"], x["procedimiento"]), ("cat-300965289", "PUB", "2", "6"))
        self.assertEqual((x["fin"], x["fin_h"], x["cpvs"]), ("2026-12-15", "14:00:00", ["72322000"]))
        self.assertTrue(x["actualizado"].startswith("2026-12-10T08:28:00+01:00"))
        self.assertIsNone(L.encaja_remoto(x))

    def test_pliegos_con_expediente_y_publicacion(self):
        """16-dic-2026: la ficha de Cassà de la Selva daba 404 si se pedía solo con el número de publicación."""
        urls, orig = [], L._get
        L._get = lambda u, intentos=3: urls.append(u)
        try:
            L.docs_cataluna("https://contractaciopublica.cat/ca/detall-publicacio/69dc-9ce0/300970398")
        finally:
            L._get = orig
        self.assertTrue(urls[0].endswith("/detall-publicacio-expedient/69dc-9ce0/300970398"))

    def test_imprenta_en_catalan_fuera(self):
        x = L.parsear_cataluna([dict(self.FILA, denominacio="Servei d'impressió del programa de festa major",
                                     codi_cpv="79823000-9||79821000-5||79810000-5")])[0]
        self.assertIsNotNone(L.encaja_remoto(x))

    def test_lee_con_fecha_local(self):
        urls = []

        def obtener(u):
            urls.append(u)
            return b"[]"
        self.assertEqual(L.leer_cataluna("2026-12-10T07:00:00+00:00", obtener), [])
        self.assertIn("2026-12-10T08%3A00%3A00", urls[0])
        self.assertIsNone(L.leer_cataluna("2026-12-10T07:00:00+00:00", lambda u: None))

    def test_menor_sin_solvencia_y_volumen_en_veces(self):
        self.assertTrue(L.requisitos("Petició oferta. Preu més baix. " * 80, "6")[0])
        t = "Volum anual de negocis d’1,5 el pressupost base de licitació. procedimiento abierto simplificado abreviado " * 30
        puede, nota = L.requisitos(t, "9")
        self.assertFalse(puede)
        self.assertIn("1,5 veces", nota)


class EuskadiGalicia(unittest.TestCase):
    def test_galicia(self):
        import os
        g = L.parsear_galicia(open(os.path.join(os.path.dirname(__file__), "datos/galicia_rss.xml"), "rb").read())
        self.assertGreater(len(g), 50)
        x = next(x for x in g if x["id"] == "gal-829742")
        self.assertEqual((x["tipo"], x["procedimiento"], x["estado"]), ("2", "1", "PUB"))
        self.assertEqual((x["fin"], x["fin_h"]), ("2027-01-15", "23:59:00"))
        self.assertTrue(x["actualizado"].startswith("2026-12-11T08:14:00+01:00"))
        self.assertAlmostEqual(float(x["importe"]), 467940.38 / 1.21, places=1)
        self.assertTrue(all(x["actualizado"] for x in g))

    def test_euskadi(self):
        import json
        import os
        d = open(os.path.join(os.path.dirname(__file__), "datos/euskadi_api.json"), "rb").read()
        e = L.leer_euskadi("2026-12-09T10:00:00+01:00", lambda u: d)
        x = next(x for x in e if x["id"] == "eus-1432093")
        self.assertEqual((x["tipo"], x["procedimiento"], x["estado"], x["fin"]), ("2", "1", "PUB", "2027-01-14"))
        self.assertTrue(x["url"].startswith("https://www.contratacion.euskadi.eus/"))
        self.assertEqual(L._proc_nombre("Abierto supersimplificado"), "9")
        self.assertEqual(json.loads(d)["items"][0]["id"], 1432093)
