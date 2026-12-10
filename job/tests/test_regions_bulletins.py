import unittest
from datetime import date, datetime, timezone

from powderjob import bulletins, regions, stations

SQUARE = {"type": "Polygon", "coordinates": [[[10, 47], [11, 47], [11, 48], [10, 48], [10, 47]]]}
HOLE = {"type": "Polygon", "coordinates": [
    [[10, 47], [11, 47], [11, 48], [10, 48], [10, 47]],
    [[10.4, 47.4], [10.6, 47.4], [10.6, 47.6], [10.4, 47.6], [10.4, 47.4]],
]}

FC = {"features": [
    {"properties": {"id": "AT-07-14", "start_date": "2018-01-01", "end_date": "2022-10-01"}, "geometry": SQUARE},
    {"properties": {"id": "AT-07-14-04", "start_date": "2022-10-01", "end_date": None}, "geometry": SQUARE},
    {"properties": {"id": "AT-07-99", "start_date": "2030-01-01", "end_date": None}, "geometry": SQUARE},
]}

NOW = datetime(2026, 12, 9, 20, 0, tzinfo=timezone.utc)


def bulletin(regs, start, end, pub, ratings, problems=None):
    return {"regions": [{"regionID": r} for r in regs], "validTime": {"startTime": start, "endTime": end},
            "publicationTime": pub, "dangerRatings": ratings, "avalancheProblems": problems or [],
            "highlights": "Viel <br/>Neuschnee", "bulletinID": "x"}


class RegionTest(unittest.TestCase):
    def test_point_in_polygon(self):
        self.assertTrue(regions.point_in_geometry(10.5, 47.5, SQUARE))
        self.assertFalse(regions.point_in_geometry(11.5, 47.5, SQUARE))

    def test_hole(self):
        self.assertFalse(regions.point_in_geometry(10.5, 47.5, HOLE))
        self.assertTrue(regions.point_in_geometry(10.2, 47.2, HOLE))

    def test_multipolygon(self):
        mp = {"type": "MultiPolygon", "coordinates": [SQUARE["coordinates"], [[[12, 47], [13, 47], [13, 48], [12, 47]]]]}
        self.assertTrue(regions.point_in_geometry(12.8, 47.2, mp))

    def test_only_active_regions(self):
        feats = regions.active_features(FC, date(2026, 12, 9))
        self.assertEqual(regions.regions_for_point(10.5, 47.5, feats), ["AT-07-14-04"])

    def test_most_specific(self):
        self.assertEqual(regions.most_specific(["AT-07-14", "AT-07-14-04"]), "AT-07-14-04")
        self.assertIsNone(regions.most_specific([]))


class BulletinTest(unittest.TestCase):
    def test_find_prefers_valid_now(self):
        old = bulletin(["AT-08-04"], "2026-12-08T16:00:00Z", "2026-12-09T16:00:00Z", "2026-12-08T16:00:00Z", [])
        new = bulletin(["AT-08-04"], "2026-12-09T16:00:00Z", "2026-12-10T16:00:00Z", "2026-12-09T16:00:00Z", [])
        docs = [("a", {"bulletins": [new]}), ("b", {"bulletins": [old]})]
        q, b = bulletins.find_bulletin(docs, "AT-08-04", NOW)
        self.assertIs(b, new)
        self.assertIsNone(bulletins.find_bulletin(docs, "AT-07-01", NOW))

    def test_expired_is_marked(self):
        old = bulletin(["AT-08-04"], "2026-12-08T16:00:00Z", "2026-12-09T16:00:00Z", "2026-12-08T16:00:00Z", [])
        s = bulletins.summarize_bulletin(old, "AT-08-04", "Verwallgruppe West", "x", NOW)
        self.assertTrue(s["abgelaufen"])
        self.assertEqual(s["texte"]["highlights"], "Viel \nNeuschnee")

    def test_ratings_above_below_treeline(self):
        r = bulletins.summarize_ratings([
            {"mainValue": "considerable", "elevation": {"upperBound": "treeline"}, "validTimePeriod": "all_day"},
            {"mainValue": "high", "elevation": {"lowerBound": "treeline"}, "validTimePeriod": "all_day"},
        ])
        self.assertEqual((r["oben"], r["unten"], r["max"], r["grenze"]), (4, 3, 4, "treeline"))
        self.assertFalse(r["tageszeit_unterschiedlich"])

    def test_ratings_single(self):
        r = bulletins.summarize_ratings([{"mainValue": "low", "validTimePeriod": "all_day"}])
        self.assertEqual((r["oben"], r["unten"], r["max"], r["grenze"]), (1, 1, 1, None))

    def test_ratings_am_pm(self):
        r = bulletins.summarize_ratings([
            {"mainValue": "moderate", "validTimePeriod": "earlier"},
            {"mainValue": "considerable", "elevation": {"lowerBound": "2200"}, "validTimePeriod": "later"},
            {"mainValue": "moderate", "elevation": {"upperBound": "2200"}, "validTimePeriod": "later"},
        ])
        self.assertTrue(r["tageszeit_unterschiedlich"])
        self.assertEqual(r["vormittag"]["max"], 2)
        self.assertEqual(r["nachmittag"]["oben"], 3)
        self.assertEqual(r["max"], 3)

    def test_problem_fields(self):
        b = bulletin(["AT-07-10"], "2026-12-09T16:00:00Z", "2026-12-10T16:00:00Z", "2026-12-09T16:00:00Z",
                     [{"mainValue": "high"}],
                     [{"problemType": "new_snow", "aspects": ["N", "NE"], "elevation": {"lowerBound": "2000"},
                       "snowpackStability": "poor", "frequency": "some", "avalancheSize": 3, "validTimePeriod": "all_day"}])
        s = bulletins.summarize_bulletin(b, "AT-07-10", None, "x", NOW)
        p = s["probleme"][0]
        self.assertEqual((p["typ"], p["expositionen"], p["hoehe_unten"], p["groesse"]), ("new_snow", ["N", "NE"], "2000", 3))
        self.assertFalse(s["abgelaufen"])


class ResolverTest(unittest.TestCase):
    LINEA = {"features": [
        {"id": "u1", "properties": {"name": "Obergurgl", "dataURLs": ["https://lawinen.at/smet/tir/woche/OBER1.smet.gz"]}},
        {"id": "u2", "properties": {"name": "Obervellach", "dataURLs": ["https://lawinen.at/smet/ktn/woche/OBER1.smet.gz"]}},
        {"id": "u3", "properties": {"name": "Eissee", "dataURLs": ["https://wiski.tirol.gv.at/lawine/grafiken/smet/woche/NSGE2.smet.gz"]}},
    ]}

    def test_ambiguous_short_code_rejected(self):
        r = stations.Resolver(self.LINEA)
        f, err = r.resolve("OBER1")
        self.assertIsNone(f)
        self.assertIn("mehrdeutig", err)

    def test_qualified_and_id(self):
        r = stations.Resolver(self.LINEA)
        self.assertEqual(r.resolve("tir/OBER1")[0]["id"], "u1")
        self.assertEqual(r.resolve("NSGE2")[0]["id"], "u3")
        self.assertEqual(r.resolve("u2")[0]["properties"]["name"], "Obervellach")
        self.assertIsNone(r.resolve("XXX")[0])


if __name__ == "__main__":
    unittest.main()
