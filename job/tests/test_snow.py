import unittest
from datetime import datetime, timedelta, timezone

from powderjob import snow

CFG = {
    "zeitraeume_h": [1, 3, 6, 12, 24, 48, 72],
    "glaettung_fenster_min": 60,
    "glaettung_jetzt_fenster_min": 30,
    "glaettung_min_werte": 2,
    "ausreisser_fenster_min": 60,
    "ausreisser_schwelle_cm": 15,
    "max_schneehoehe_cm": 1200,
    "rauschen_cm": 2,
}

T0 = datetime(2026, 12, 6, 0, 0, tzinfo=timezone.utc)


def series(hours: float, step_min: int, f):
    n = int(hours * 60 / step_min) + 1
    times = [T0 + timedelta(minutes=step_min * k) for k in range(n)]
    return times, [f(k, t) for k, t in enumerate(times)]


class OutlierTest(unittest.TestCase):
    def test_single_spike_is_flagged(self):
        times, vals = series(3, 10, lambda k, t: 50.0)
        vals[9] = 80.0
        r = snow.mark_outliers(times, vals, CFG)
        self.assertEqual(r[9], "sprung")
        self.assertEqual(sum(1 for x in r if x), 1)

    def test_negative_and_too_high(self):
        times, vals = series(1, 10, lambda k, t: 50.0)
        vals[2] = -3.0
        vals[4] = 5000.0
        r = snow.mark_outliers(times, vals, CFG)
        self.assertEqual(r[2], "negativ")
        self.assertEqual(r[4], "zu_hoch")

    def test_nodata_not_flagged(self):
        times, vals = series(1, 10, lambda k, t: 50.0)
        vals[3] = None
        r = snow.mark_outliers(times, vals, CFG)
        self.assertIsNone(r[3])

    def test_steady_snowfall_not_flagged(self):
        # 3 cm pro Stunde, also 0,5 cm je 10 min: kein Ausreißer
        times, vals = series(12, 10, lambda k, t: 40 + 0.5 * k)
        r = snow.mark_outliers(times, vals, CFG)
        self.assertFalse(any(r))


class IncrementTest(unittest.TestCase):
    def test_heavy_snowfall_small_lag(self):
        # 6 cm/h in der letzten Stunde, davor konstant: "jetzt" darf höchstens ~1/4 h hinterherhinken
        def f(k, t):
            h = (t - T0).total_seconds() / 3600
            return 50 + max(0.0, h - 29) * 6
        times, vals = series(30, 10, f)
        res = snow.increments(times, vals, CFG)
        self.assertGreaterEqual(res["zuwachs"]["24"]["wert_cm"], 4.9)

    def test_linear_growth(self):
        # 1 cm pro Stunde über 80 h, 10-min-Werte
        times, vals = series(80, 10, lambda k, t: 20 + k / 6)
        res = snow.increments(times, vals, CFG)
        z = res["zuwachs"]
        # "jetzt" = Median der letzten 30 min (3 Werte) -> 10 min Verzug = 1/6 cm;
        # "vor x h" zentriert -> kein Verzug. Zuwachs also x - 1/6 cm.
        self.assertAlmostEqual(z["24"]["wert_cm"], 23.8, places=1)
        self.assertAlmostEqual(z["72"]["wert_cm"], 71.8, places=1)
        self.assertEqual(z["1"]["status"], "rauschen")  # 1 cm < 2 cm
        self.assertEqual(z["3"]["status"], "ok")

    def test_spike_does_not_change_increment(self):
        times, vals = series(30, 10, lambda k, t: 50.0)
        vals[-1] = 90.0  # Spitze am Ende
        res = snow.increments(times, vals, CFG)
        self.assertEqual(res["zuwachs"]["24"]["wert_cm"], 0.0)
        self.assertEqual(res["zuwachs"]["24"]["status"], "rauschen")
        self.assertEqual(len(res["ausreisser"]), 1)

    def test_short_series(self):
        times, vals = series(10, 10, lambda k, t: 50.0)
        res = snow.increments(times, vals, CFG)
        self.assertEqual(res["zuwachs"]["24"]["status"], "zeitreihe_zu_kurz")
        self.assertIsNone(res["zuwachs"]["24"]["wert_cm"])
        self.assertIsNotNone(res["zuwachs"]["6"]["wert_cm"])

    def test_gap_gives_no_value(self):
        # Lücke rund um "vor 12 h": kein Wert, nicht schätzen
        times, vals = series(30, 10, lambda k, t: 50.0)
        end = times[-1]
        vals = [None if abs((end - timedelta(hours=12) - t).total_seconds()) <= 3600 else v for t, v in zip(times, vals)]
        res = snow.increments(times, vals, CFG)
        self.assertIsNone(res["zuwachs"]["12"]["wert_cm"])
        self.assertEqual(res["zuwachs"]["12"]["status"], "keine_daten")
        self.assertIsNotNone(res["zuwachs"]["24"]["wert_cm"])

    def test_all_missing(self):
        times, vals = series(5, 10, lambda k, t: None)
        res = snow.increments(times, vals, CFG)
        self.assertIsNone(res["hs_cm"])
        self.assertEqual(res["zuwachs"]["1"]["status"], "keine_daten")

    def test_15_min_interval(self):
        # HD Tirol / TIWAG liefern 15-min-Werte
        times, vals = series(30, 15, lambda k, t: 30 + k * 0.25)  # 1 cm/h
        res = snow.increments(times, vals, CFG)
        # 30-min-Fenster mit 15-min-Werten: 2 Werte, Median = Mittel -> 7,5 min Verzug
        self.assertAlmostEqual(res["zuwachs"]["24"]["wert_cm"], 23.9, places=1)

    def test_settling_negative(self):
        times, vals = series(30, 10, lambda k, t: 80 - k / 30)  # -2 cm/h... -0,2 cm je Schritt/6
        res = snow.increments(times, vals, CFG)
        self.assertLess(res["zuwachs"]["24"]["wert_cm"], -2)
        self.assertEqual(res["zuwachs"]["24"]["status"], "ok")


if __name__ == "__main__":
    unittest.main()
