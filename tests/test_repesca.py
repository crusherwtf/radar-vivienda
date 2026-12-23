"""Repesca de pisos, sin red."""
import unittest
from unittest import mock

from radar import repesca as R

HOY = "2026-12-21"


def piso(id, puesto=0, fotos=8, fuente="fotocasa", **k):
    base = {"id": id, "precio": 200000, "m2": 80, "hab": 3, "banos": 1, "planta": 1, "planta_txt": "1.ª planta", "ascensor": True,
            "tipo": "Flat", "municipio": "Palma de Mallorca", "barrio": "Son Cotoner", "distrito": "", "fotos": ["f"] * fotos,
            "descripcion": "Piso luminoso", "url": "u", "ocupado": False, "subasta": False, "nuda": False, "alquilado": False,
            "rebajado": False, "fuente": fuente, "puesto": puesto}
    return base | k


def ficha(url):
    return {}


def pasar(fc, pc, estado):
    a, _ = R.repasar(fc, pc, estado, HOY, ficha, ficha)
    return [(x["id"], p.split()[0]) for x, p in a]


class Repesca(unittest.TestCase):
    def test_la_primera_vez_fotocasa_solo_toma_nota_y_pisoscom_avisa(self):
        e = {}
        self.assertEqual(pasar([piso("1", 40)], [piso("pc1", fuente="pisos.com", precio=180000)], e), [("pc1", "visto")])
        self.assertEqual(pasar([piso("1", 40)], [piso("pc1", fuente="pisos.com", precio=180000)], e), [])

    def test_bajada_de_precio_en_paginas_de_atras(self):
        e = {}
        pasar([piso("1")], [], e)
        self.assertEqual(pasar([piso("2", 5), piso("1", 6), piso("3", 45)], [], e), [("3", "anuncio")])   # el 2 lo avisa Google

    def test_pocas_fotos_se_vuelve_a_mirar(self):
        e = {}
        pasar([piso("1", 3, fotos=2)], [], e)
        self.assertEqual(pasar([piso("1", 3, fotos=2)], [], e), [])
        self.assertEqual(pasar([piso("1", 3, fotos=9)], [], e), [("1", "ya")])
        self.assertEqual(pasar([piso("1", 3, fotos=9)], [], e), [])

    def test_tres_o_cuatro_fotos_se_avisa_marcado_y_una_vez(self):
        e = {}
        pasar([piso("0")], [], e)
        self.assertEqual(pasar([piso("1", 3, fotos=4)], [], e), [("1", "visto")])
        self.assertEqual(pasar([piso("1", 3, fotos=9)], [], e), [])
        self.assertIn("pocas fotos", R.texto(piso("1", n_fotos=4), "x"))
        self.assertNotIn("pocas fotos", R.texto(piso("1", n_fotos=5), "x"))

    def test_no_se_repite_lo_que_esta_en_fotocasa(self):
        self.assertEqual(pasar([piso("1")], [piso("pc1", fuente="pisos.com", precio=200500, m2=82)], {}), [])

    def test_dos_agencias_con_el_mismo_piso(self):
        pc = [piso("pc1", fuente="pisos.com", precio=180000), piso("pc2", fuente="pisos.com", precio=180000)]
        self.assertEqual(len(pasar([piso("1")], pc, {})), 1)

    def test_sin_fotocasa_pisoscom_espera(self):
        e = {}
        self.assertEqual(pasar(None, [piso("pc1", fuente="pisos.com", precio=180000)], e), [])
        self.assertEqual(len(pasar([piso("1")], [piso("pc1", fuente="pisos.com", precio=180000)], e)), 1)

    def test_filtros(self):
        m = lambda **k: R.motivo(piso("1", **k), ficha)  # noqa: E731
        self.assertIsNone(m())
        self.assertIsNone(m(municipio="Distrito Llevant. Palma de Mallorca"))
        self.assertIsNone(m(descripcion="3 habitaciones, 2 baños y trastero en la azotea"))   # el trastero no descarta
        for malo in ({"descripcion": "Dúplex con proyecto aprobado y licencias municipales"}, {"precio": 260000}, {"municipio": "Manacor"}, {"m2": 50}, {"hab": 1}, {"alquilado": True},
                     {"descripcion": "INMUEBLE ACTUALMENTE ALQUILADO"}, {"descripcion": "Se vende con inquilino"},
                     {"descripcion": "venta sin posesión"}, {"descripcion": "piso para reformar"},
                     {"planta": 5, "ascensor": False}, {"fotos": 2}):
            self.assertIsNotNone(m(**malo), malo)

    def test_pisoscom_a_fondo_una_vez_al_dia(self):
        class Bot:
            subs = [1]

            def anuncio(self, *a):
                pass
        e = {}
        with mock.patch.object(R, "leer_fotocasa", lambda: [piso("1", descripcion="Se vende con inquilino", alquilado=True)]), \
                mock.patch.object(R, "leer_pisoscom", return_value=[piso("pc9", municipio="Manacor")]) as leer:
            R.modo_repesca(e, Bot())
            R.modo_repesca(e, Bot())
            e["repesca"]["pc_a_fondo"] = "2026-01-01"
            R.modo_repesca(e, Bot())
        self.assertEqual([c.args[0] for c in leer.call_args_list], [True, False, True])

    def test_avisa_una_vez_si_una_fuente_se_cae(self):
        class Bot:
            dichos = []

            def texto_todos(self, t):
                self.dichos.append(t)
        e = {"repesca": {}}
        for _ in range(9):
            R.vigilar(e, Bot(), False, {"fotocasa": None, "pisos.com": [1]})
        self.assertEqual(len(Bot.dichos), 1)


if __name__ == "__main__":
    unittest.main()
