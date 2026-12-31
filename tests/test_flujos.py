"""Cada flujo debe partir del último estado guardado, no del que había cuando se puso en cola (fallo del 30-dic-2026)."""
import pathlib
import re
import unittest

FLUJOS = sorted((pathlib.Path(__file__).parent.parent / ".github" / "workflows").glob("*.yml"))


class Flujos(unittest.TestCase):
    def test_descargan_la_punta_de_la_rama(self):
        self.assertTrue(FLUJOS)
        for f in FLUJOS:
            with self.subTest(f.name):
                self.assertRegex(f.read_text(encoding="utf-8"), re.compile(r"actions/checkout@v\d+\n\s+with:\n\s+ref: master\b"))


if __name__ == "__main__":
    unittest.main()
