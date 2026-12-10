import unittest

from powderjob import ampel

CFG = {"gruen_zuwachs_24h_cm": 20, "gelb_zuwachs_24h_cm": 10, "wind_max_24h_kmh": 40,
       "temperatur_max_c": 0, "temperatur_um_null_c": 1, "lawinen_hinweis_ab_stufe": 3}


def st(rolle, z=None, wind=None, temp=None, h=2000, name="X"):
    return {"name": name, "seehoehe_m": h, "rolle": rolle,
            "schnee": None if z is None else {"zuwachs": {"24": {"wert_cm": z}}},
            "wind": None if wind is None else {"max_24h_kmh": wind},
            "temperatur": None if temp is None else {"aktuell_c": temp}}


class AmpelTest(unittest.TestCase):
    def test_gruen(self):
        r = ampel.compute([st("schnee", 25, temp=-5), st("wind", wind=30, h=2600)], 2, CFG)
        self.assertEqual(r["stufe"], "gruen")
        self.assertIsNone(r["lawinen_hinweis"])
        self.assertEqual(len(r["gruende"]), 3)

    def test_gelb_wind(self):
        r = ampel.compute([st("schnee", 25, temp=-5), st("wind", wind=55)], 2, CFG)
        self.assertEqual(r["stufe"], "gelb")

    def test_gelb_um_null(self):
        r = ampel.compute([st("schnee", 25, wind=10, temp=-0.5)], 2, CFG)
        self.assertEqual(r["stufe"], "gelb")
        self.assertIn("um 0", r["gruende"][2]["text"])

    def test_gelb_mittel(self):
        self.assertEqual(ampel.compute([st("schnee", 15, wind=10, temp=-5)], 1, CFG)["stufe"], "gelb")

    def test_gelb_wenn_wind_unbekannt(self):
        self.assertEqual(ampel.compute([st("schnee", 30, temp=-5)], 1, CFG)["stufe"], "gelb")

    def test_weiss(self):
        self.assertEqual(ampel.compute([st("schnee", 4, wind=10, temp=-5)], 1, CFG)["stufe"], "weiss")

    def test_grau_nur_nachbar_oder_tal(self):
        r = ampel.compute([st("nachbar", 40, wind=10, temp=-5), st("tal", 30)], 1, CFG)
        self.assertEqual(r["stufe"], "grau")

    def test_lawinenhinweis_unabhaengig(self):
        r = ampel.compute([st("schnee", 2, wind=10, temp=-5)], 3, CFG)
        self.assertEqual(r["stufe"], "weiss")
        self.assertIn("Lawinengefahr", r["lawinen_hinweis"])


if __name__ == "__main__":
    unittest.main()
