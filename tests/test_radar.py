"""Pruebas sin red: python3 -m unittest discover tests"""
import json
import os
import unittest
from unittest import mock

from radar import obra_nueva as O
from radar import seguridad_social as SS
from radar import subastas as S

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Subastas(unittest.TestCase):
    def test_codigo_de_hacienda_entero(self):
        self.assertEqual(S.ID_SUB.findall("?idSub=SUB-AT-2026-26R1586001067&ver=1 idSub=SUB-JA-2026-268243'"),
                         ["SUB-AT-2026-26R1586001067", "SUB-JA-2026-268243"])

    def test_puja_de_menos_de_100000(self):
        vale = lambda puja, valor="300.000,00 €": S.puja_vale({"Puja mínima": puja, "Valor subasta": valor}, {})  # noqa: E731
        self.assertTrue(vale("Sin puja mínima"))
        self.assertTrue(vale("99.999,99 €"))
        self.assertFalse(vale("100.000,00 €"))
        self.assertFalse(vale(""))                      # no consta: decide el valor de subasta
        self.assertTrue(vale("", "64.407,46 €"))

    def test_la_puja_del_lote_manda(self):
        gen = {"Puja mínima": "Ver puja mínima de cada lote"}
        self.assertEqual(S.puja_inicial(gen, {"Puja mínima": "6.440,75 €"}), 6440.75)

    def test_lotes_con_codigo_largo(self):
        pedidas = []

        def get(url):
            pedidas.append(url)
            return "idLote=120140035001238 idLote=220140035001238"
        with mock.patch.object(S, "_get", get), mock.patch.object(S.time, "sleep"):
            _, lotes = S.detalle("SUB-RC-2026-1")
        self.assertEqual([b["_lote"] for b in lotes], ["120140035001238", "220140035001238"])
        self.assertTrue(pedidas[-1].endswith("idLote=220140035001238"))


class ObraNueva(unittest.TestCase):
    def test_elegir(self):
        x = lambda precio, d="": {"precio": precio, "descripcion": d}  # noqa: E731
        self.assertEqual(O.elegir([x(350_000), x(250_000)]), (x(250_000), False))
        self.assertEqual(O.elegir([x(310_000)]), (x(310_000), False))
        self.assertEqual(O.elegir([x(310_001)]), (None, False))
        self.assertEqual(O.elegir([x(0)]), (None, False))                        # sin precio no se sabe
        self.assertTrue(O.elegir([x(400_000, "Viviendas de precio limitado")])[1])
        self.assertFalse(O.protegida("No es vivienda de protección oficial"))


class SobrePlano(unittest.TestCase):
    def test_que_cuenta(self):
        v = lambda d, precio=250_000, tipo="Flat": O.sobre_plano({"descripcion": d, "precio": precio, "tipo": tipo})  # noqa: E731
        self.assertTrue(v("Se vende sobre planos, entrega enero 2027"))
        self.assertTrue(v("Vivienda de obra nueva en planta baja, segunda fase"))
        self.assertTrue(v("Piso en construcción en segunda planta"))
        self.assertFalse(v("Obra nueva en Inca", precio=320_000))
        self.assertFalse(v("Lista para estrenar, aunque no se trata de una obra nueva"))
        self.assertFalse(v("En proceso de registro mediante declaración de obra nueva"))
        self.assertFalse(v("En caso de obra nueva deberá añadirse el IVA"))
        self.assertFalse(v("Solar con licencia de obra nueva concedida"))
        self.assertFalse(v("Edificio en construcción", tipo="CountryHouse"))


class Repartos(unittest.TestCase):
    def test_titulos_del_boletin(self):
        org = "Instituto Balear De La Vivienda (Ibavi)"
        self.assertTrue(O.es_reparto(org, "Información pública de la aprobación del procedimiento de adjudicación de las viviendas vacantes de las Islas Baleares en régimen de alquiler"))
        self.assertTrue(O.es_reparto(org, "Información pública relativa a la aprobación de los listados definitivos de adjudicatarios de las viviendas vacantes"))
        self.assertFalse(O.es_reparto(org, "Adjudicación del contrato de obras de 8 viviendas en sa Pobla"))
        self.assertFalse(O.es_reparto("Ayuntamiento de Palma", "Adjudicación de ayudas a la vivienda"))

    def test_regimen_e_interes(self):
        self.assertEqual(O.regimen("adjudicación en régimen de arrendamiento de 11 viviendas"), "alquiler")
        self.assertEqual(O.regimen("arrendamiento con opción de compra de 20 viviendas"), "alquiler con opción a compra")
        self.assertEqual(O.regimen("adjudicación en régimen de compraventa"), "compra")
        self.assertIsNone(O.regimen("Vacantes 2026"))
        self.assertTrue(O.interesa("40 H Palma · compraventa"))
        self.assertTrue(O.interesa("30 H Calvià"))                       # sin régimen: se avisa por si acaso
        self.assertFalse(O.interesa("40 H Palma en régimen de arrendamiento"))
        self.assertFalse(O.interesa("11 H Sant Lluís · compraventa"))
        self.assertFalse(O.interesa("viviendas vacantes de las Islas Baleares en régimen de alquiler"))

    def test_avisa_de_nuevas_y_de_listas_solo_si_interesa(self):
        class Bot:
            def __init__(self):
                self.enviados = []

            def anuncio(self, t, u, boton=None):
                self.enviados.append(t)
        fichas = {"u1": "Convocatoria en régimen de arrendamiento", "u2": "Convocatoria 40 H Palma con opción de compra",
                  "u3": "Convocatoria 11 H Sant Lluís en régimen de compraventa"}
        web = {"Vacantes 2026": {"url": "u1", "fases": {"Bases": "PDF a"}}}
        estado, bot = {}, Bot()
        with mock.patch.object(O, "repartos_web", lambda: web), mock.patch.object(O, "texto_tramite", fichas.get):
            self.assertEqual(O.avisar_repartos(estado, bot, False, True), 0)          # primera vez: solo apunta
            web["40 H Palma"] = {"url": "u2", "fases": {"Bases": "PDF b"}}
            web["11 H Sant Lluís"] = {"url": "u3", "fases": {"Bases": "PDF c"}}
            self.assertEqual(O.avisar_repartos(estado, bot, False, True), 1)          # Palma sí, Sant Lluís no
            self.assertEqual(O.avisar_repartos(estado, bot, False, True), 0)          # no se repite
            web["40 H Palma"]["fases"]["Listado provisional participantes"] = "PDF d"
            web["Vacantes 2026"]["fases"]["Listado provisional participantes"] = "PDF e"   # alquiler: no
            self.assertEqual(O.avisar_repartos(estado, bot, False, True), 1)
            web["40 H Palma"]["fases"]["Fin plazo alegaciones"] = "12/01/2027"
            self.assertEqual(O.avisar_repartos(estado, bot, False, True), 1)
        self.assertIn("40 H Palma", bot.enviados[0])
        self.assertIn("opción a compra", bot.enviados[0])
        self.assertIn("Listado provisional participantes", bot.enviados[1])
        self.assertIn("12/01/2027", bot.enviados[2])
        self.assertEqual(len(bot.enviados), 3)

    def test_lee_la_tabla_real(self):
        h = open(os.path.join(RAIZ, "tests/datos/ibavi_listas.html"), encoding="utf-8").read()
        with mock.patch.object(O.S, "_get", lambda u: h):
            web = O.repartos_web()
        self.assertIn("11 H Sant Lluis", web)
        f = web["11 H Sant Lluis"]["fases"]
        self.assertTrue(f["Bases"].startswith("PDF "))
        self.assertEqual(f["Fin plazo alegaciones"], "22/08/2025")
        self.assertTrue(web["11 H Sant Lluis"]["url"].endswith("/tramite/6379607"))


class SeguridadSocial(unittest.TestCase):
    FILA = ("<table><tr><td><a href='/x?opcion=13&amp;EMB_ID=43&amp;opcion2=1'>CL ANTONI LLABRES MUDOY  (SENCELLES)</a></td><td>-</td>"
            "<td> 210.000,00 &euro;</td><td>Sin Carga</td><td>Lote: 1</td><td>180.000,00 &euro;</td><td>28/01/2027 10:00</td></tr></table>")

    def test_fila(self):
        x = SS.filas(self.FILA)[0]
        self.assertEqual((x["id"], x["localidad"], x["tasacion"], x["cargas"], x["tipo"], x["fecha"]),
                         ("43", "SENCELLES", 210000.0, 0.0, 180000.0, "28/01/2027 10:00"))

    def test_que_parte_se_vende(self):
        self.assertIsNone(SS.parte("TITULARIDAD 100% DEL PLENO DOMINIO"))
        self.assertIsNone(SS.parte("TITULARIDAD: 100% (TOTALIDAD) DEL PLENO DOMINIO"))
        self.assertIn("11,111111 %", SS.parte("DEUDOR: 11,111111% DEL PLENO DOMINIO CON CARÁCTER PRIVATIVO"))
        self.assertIn("50 %", SS.parte("50% DEL PLENO DOMINIO"))
        self.assertIn("mitad indivisa", SS.parte("UNA MITAD INDIVISA EN PLENO DOMINIO"))

    def test_que_interesa(self):
        x = lambda loc, tipo=50_000: {"localidad": loc, "tipo": tipo}  # noqa: E731
        self.assertTrue(SS.interesa(x("INCA")) and SS.interesa(x("MARRATXI")))
        self.assertFalse(SS.interesa(x("JEREZ DE LA FRONTERA")) or SS.interesa(x("EIVISSA")))
        self.assertTrue(SS.es_vivienda("FINCA 25010 -VPO VIVIENDA 2º PISO-", "") and SS.es_vivienda("PISO BAJO, GARAJE Y TRASTERO", ""))
        self.assertFalse(SS.es_vivienda("LOCAL EN FERROL", "LOCAL EN LA PLANTA BAJA DE LA CASA NUMERO 29"))

    def test_boletin(self):
        s = {"data": {"sumario": {"diario": [{"seccion": [{"codigo": "5B", "departamento": {"epigrafe": {"item": [
            {"titulo": "Resolución de la Tesorería General de la Seguridad Social de Illes Balears por la que se anuncia subasta", "url_html": "u"},
            {"titulo": "Resolución de la Tesorería General de la Seguridad Social de Lugo por la que se anuncia subasta", "url_html": "v"}]}}}]}]}}}
        self.assertEqual([u for _, u in SS.anuncios_boe(s)], ["u"])


class Mapa(unittest.TestCase):
    def test_los_archivos_existen(self):
        with open(os.path.join(RAIZ, "docs/mapa-funciones.json")) as f:
            for x in json.load(f):
                for a in x["archivos"]:
                    self.assertTrue(os.path.exists(os.path.join(RAIZ, a)), a)


if __name__ == "__main__":
    unittest.main()
