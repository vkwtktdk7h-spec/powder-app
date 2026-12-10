import gzip
import unittest
from datetime import datetime, timezone

from powderjob import smet

# Aufbau wie GeoSphere über lawinen.at (SMET 1.1, nodata -999, units im Header)
GEOSPHERE = """SMET 1.1 ASCII
[HEADER]
station_id     = GALZ1
station_name   = Galzig
altitude       = 2079
nodata         = -999
fields         = timestamp TA PSUM RH DW VW DW_MAX VW_MAX ISWR HS
units          = ISO8601 K mm RH deg m/s deg m/s W/m2 m
[DATA]
2026-12-09T21:00:00Z 269.5 0.1 0.99 277 11.8 280 15.8 0.0 0.81
2026-12-09T21:10:00Z 269.4 0.1 0.99 278 12.7 281 15.6 0.0 -999
2026-12-09T21:20:00Z 269.3 0.2 0.99 278 11.8 283 15.6 0.0 0.84
"""

# Aufbau wie LWD/HD Tirol bzw. TIWAG (SMET 1.2, nodata -777, Einheiten als Kommentar, doppelte Felder)
TIWAG = """SMET 1.2 ASCII
[HEADER]
station_id = KUET2
station_name = Kühtai Längental
nodata = -777
fields = timestamp HS TA PSUM PSUM PSUM
#parameters = timestamp HS LT N.SCHMELZE N N
#units = ISO8601 m K mm mm mm
[DATA]
2026-12-09T21:15:00Z 0.372955729 271.53 0 0.3 0.3
2026-12-09T21:30:00Z 0.374550781 271.62 0 0.1 -777
kaputte zeile
"""


class SmetTest(unittest.TestCase):
    def test_geosphere(self):
        s = smet.parse(GEOSPHERE)
        self.assertEqual(s.header["station_id"], "GALZ1")
        self.assertEqual(len(s.times), 3)
        self.assertEqual(s.times[0], datetime(2026, 12, 9, 21, 0, tzinfo=timezone.utc))
        self.assertEqual(s.column("HS"), [0.81, None, 0.84])
        self.assertEqual(s.units["VW"], "m/s")
        self.assertEqual(s.units["HS"], "m")

    def test_tiwag_duplicate_fields_and_comment_units(self):
        s = smet.parse(TIWAG)
        self.assertIn("PSUM", s.fields)
        self.assertIn("PSUM#2", s.fields)
        self.assertIn("PSUM#3", s.fields)
        self.assertEqual(s.column("PSUM#3"), [0.3, None])
        self.assertEqual(s.units["TA"], "K")
        self.assertEqual(s.skipped_lines, 1)

    def test_gzip(self):
        s = smet.parse(gzip.compress(GEOSPHERE.encode()))
        self.assertEqual(len(s.times), 3)

    def test_not_smet(self):
        with self.assertRaises(smet.SmetError):
            smet.parse("<html>404</html>")

    def test_no_data_section(self):
        with self.assertRaises(smet.SmetError):
            smet.parse("SMET 1.1 ASCII\n[HEADER]\nfields = timestamp HS\n")


if __name__ == "__main__":
    unittest.main()
