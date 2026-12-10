import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from powderjob import saison

TZ = ZoneInfo("Europe/Vienna")


def reihe(tage, werte_pro_tag, start=datetime(2026, 12, 1, tzinfo=timezone.utc)):
    times, vals = [], []
    for i, v in enumerate(tage):
        for k in range(werte_pro_tag):
            times.append(start + timedelta(days=i, hours=k * 24 / werte_pro_tag))
            vals.append(v)
    return times, vals


class TestSaison(unittest.TestCase):
    def test_saison_url(self):
        f = {"properties": {"dataURLs": ["https://wiski.tirol.gv.at/x/woche/A.smet.gz",
                                         "https://wiski.tirol.gv.at/x/winter/A.smet.gz",
                                         "https://wiski.tirol.gv.at/x/all/A.smet.gz"]}}
        self.assertEqual(saison.saison_url(f, ["wiski.tirol.gv.at"]), "https://wiski.tirol.gv.at/x/winter/A.smet.gz")
        g = {"properties": {"dataURLs": ["https://lawinen.at/smet/tir/jahr/GALZ1.smet.gz"]}}
        self.assertEqual(saison.saison_url(g, ["lawinen.at"]), "https://lawinen.at/smet/tir/jahr/GALZ1.smet.gz")
        self.assertIsNone(saison.saison_url(f, ["lawinen.at"]))  # Host nicht erlaubt
        self.assertIsNone(saison.saison_url({"properties": {}}, ["lawinen.at"]))

    def test_saisonstart(self):
        self.assertEqual(saison.saisonstart(date(2026, 12, 10), 10, 1), date(2026, 10, 1))
        self.assertEqual(saison.saisonstart(date(2027, 3, 5), 10, 1), date(2026, 10, 1))

    def test_tagesmedian(self):
        t, v = reihe([10, 20, 30], 48)
        v[5] = 999  # Ausreißer, aber Median bleibt stabil
        r = saison.tageswerte(t, v, [None] * len(v), date(2026, 12, 1), date(2026, 12, 3), TZ, 24)
        self.assertEqual([x[1] for x in r], [10, 20, 30])

    def test_zu_wenige_messungen_bleibt_leer(self):
        t, v = reihe([10, 20, 30], 48)
        reasons = [None] * len(v)
        for i in range(48, 96 - 5):  # Tag 2 fast komplett als Ausreißer markiert
            reasons[i] = "sprung"
        r = saison.tageswerte(t, v, reasons, date(2026, 12, 1), date(2026, 12, 3), TZ, 24)
        self.assertIsNone(r[1][1])
        self.assertEqual(r[2][1], 30)

    def test_fuehrende_luecken_werden_gekuerzt(self):
        t, v = reihe([10, 20], 48, start=datetime(2026, 12, 5, tzinfo=timezone.utc))
        r = saison.tageswerte(t, v, [None] * len(v), date(2026, 12, 1), date(2026, 12, 6), TZ, 24)
        self.assertEqual(r[0][0], "2026-12-05")

    def test_cache(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            self.assertIsNone(saison.cache_lesen(p, date(2026, 12, 10)))
            saison.cache_schreiben(p, date(2026, 12, 9), {"A": [["2026-12-08", 1.0]]})
            saison.cache_schreiben(p, date(2026, 12, 10), {"A": [["2026-12-09", 2.0]]})
            self.assertEqual(len(list(p.glob("saison-*.json"))), 1)
            self.assertEqual(saison.cache_lesen(p, date(2026, 12, 10)), {"A": [["2026-12-09", 2.0]]})


if __name__ == "__main__":
    unittest.main()
