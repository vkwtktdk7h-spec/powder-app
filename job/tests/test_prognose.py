import unittest

from powderjob import prognose

CFG = {"url": "https://example.invalid/ens", "stunden": [2, 3], "ableitung_cm_pro_mm": [0.7, 1.5],
       "quelle": "Test", "quelle_url": "https://example.invalid", "lizenz": "CC BY 4.0"}
TS = ["2026-12-10T11:00+00:00", "2026-12-10T12:00+00:00", "2026-12-10T13:00+00:00"]


def feat(p10, p50, p90, grenze=(1200, 1300, 1100)):
    def d(v):
        return {"data": list(v)}
    return {"geometry": {"coordinates": [11.4, 47.2]},
            "properties": {"parameters": {"sf_p10": d(p10), "sf_p50": d(p50), "sf_p90": d(p90),
                                          "snowlmt_p50": d(grenze)}}}


class TestPrognose(unittest.TestCase):
    def test_summen(self):
        z = prognose.zusammenfassen(feat([0.5, 1, 1], [1, 2, 3], [2, 3, 4]), TS, [2, 3])
        self.assertEqual(z["zeitraeume"]["2"], {"p10_mm": 1.5, "p50_mm": 3, "p90_mm": 5, "bis": TS[1]})
        self.assertEqual(z["zeitraeume"]["3"]["p50_mm"], 6)
        self.assertEqual(z["schneefallgrenze_24h_m"], [1100, 1300])
        self.assertEqual(z["von"], TS[0])

    def test_fehlender_wert_wird_nicht_geschaetzt(self):
        z = prognose.zusammenfassen(feat([0, 0, 0], [1, None, 1], [1, 1, 1]), TS, [2, 3])
        self.assertIsNone(z["zeitraeume"]["2"])
        self.assertIsNone(z["zeitraeume"]["3"])

    def test_zu_kurze_reihe(self):
        z = prognose.zusammenfassen(feat([1], [1], [1], [1000]), TS[:1], [2])
        self.assertIsNone(z["zeitraeume"]["2"])

    def test_quelle_faellt_aus(self):
        qc = []

        def kaputt(url):
            raise OSError("Zeitüberschreitung")
        out = prognose.lade(CFG, [{"id": "a", "bezugspunkt": {"lat": 47, "lon": 11}}], kaputt, qc)
        self.assertEqual(out, {"a": None})
        self.assertIn("nicht abrufbar", qc[0]["text"])

    def test_lade_ok(self):
        qc = []
        resp = {"timestamps": TS, "reference_time": "2026-12-10T03:00+00:00",
                "features": [feat([1, 1, 1], [2, 2, 2], [3, 3, 3])]}
        out = prognose.lade(CFG, [{"id": "a", "bezugspunkt": {"lat": 47, "lon": 11}}], lambda u: resp, qc)
        self.assertEqual(out["a"]["zeitraeume"]["3"]["p50_mm"], 6)
        self.assertEqual(out["a"]["modelllauf"], "2026-12-10T03:00+00:00")
        self.assertEqual(out["a"]["cm_pro_mm"], [0.7, 1.5])
        self.assertEqual(qc, [])


if __name__ == "__main__":
    unittest.main()
