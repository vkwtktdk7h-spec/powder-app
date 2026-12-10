import unittest
from datetime import datetime, timedelta, timezone

from powderjob import wind

CFG = {"mindestwind_kmh": 20, "min_werte": 12, "min_buendelung": 0.6}
END = datetime(2026, 12, 9, 21, 0, tzinfo=timezone.utc)


def serie(n, v, d):
    times = [END - timedelta(minutes=10 * k) for k in range(n)][::-1]
    return times, [v] * n, [d] * n


class WindTest(unittest.TestCase):
    def test_mittel_ueber_nord(self):
        r = wind.mittel_richtung([(30, 350), (30, 10)])
        self.assertIn(r["grad"], (0, 360))
        self.assertGreater(r["buendelung"], 0.95)

    def test_station_nur_starker_wind(self):
        t, v, d = serie(30, 10, 270)
        v[-15:] = [40] * 15
        r = wind.station_24h(t, v, d, END, CFG)
        self.assertEqual((r["n"], r["n_gesamt"], r["grad"]), (15, 30, 270))

    def test_ableitung_west_lee_ost(self):
        st = [{"name": "A", "rolle": "wind", "wind": {"richtung_24h": {"grad": 275, "buendelung": 0.9, "n": 40}}}]
        r = wind.ableitung(st, CFG)
        self.assertEqual((r["status"], r["aus"], r["lee"]), ("ok", "W", "O"))
        self.assertEqual(r["lee_caaml"], ["NE", "E", "SE"])
        self.assertIn("Ableitung", r["text"])

    def test_kaum_wind(self):
        st = [{"name": "A", "rolle": "wind", "wind": {"richtung_24h": {"grad": 275, "buendelung": 0.9, "n": 3}}}]
        self.assertEqual(wind.ableitung(st, CFG)["status"], "kaum_wind")

    def test_wechselhaft(self):
        st = [{"name": "A", "rolle": "wind", "wind": {"richtung_24h": {"grad": 0, "buendelung": 0.9, "n": 20}}},
              {"name": "B", "rolle": "wind", "wind": {"richtung_24h": {"grad": 180, "buendelung": 0.9, "n": 20}}}]
        self.assertEqual(wind.ableitung(st, CFG)["status"], "wechselhaft")

    def test_nachbar_zaehlt_nicht(self):
        st = [{"name": "A", "rolle": "nachbar", "wind": {"richtung_24h": {"grad": 275, "buendelung": 0.9, "n": 40}}}]
        self.assertEqual(wind.ableitung(st, CFG)["status"], "keine_daten")


if __name__ == "__main__":
    unittest.main()
