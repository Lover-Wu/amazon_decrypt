from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fastapi.testclient import TestClient

from amazon_competitor.web import create_app
from amazon_competitor.library import Library


class RankHistoryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Library(Path(tmp.name) / "pinyan.db")
        self.client = TestClient(create_app(Path(tmp.name) / ".web-workspace.json"),
                                 base_url="http://127.0.0.1:8765")

    def add(self, stamp, ranks, region="36003", market="Amazon US"):
        self.db.archive({"keyword": "desk", "marketplace": market,
                         "delivery": {"postal_code": region},
                         "products": [{"title": "Desk", "asin": "B000000001", "observed": stamp,
                                       "sales_ranks": [{"category": name, "rank": rank} for name, rank in ranks]}]},
                        "测试")

    def test_series_are_separate_and_in_time_order(self):
        self.add("2026-12-02T01:00:00Z", [("Desk", 3), ("Home", 22)])
        self.add("2026-12-01T18:00:00+08:00", [(" desk ", 5)])
        self.add("2026-12-03T01:00:00Z", [("Desk", 14)], "10001")
        self.add("2026-12-03T01:00:00Z", [("Desk", 12)], market="Amazon CA")
        data = self.client.get("/api/ranks/b000000001?region=36003").json()
        self.assertEqual({r["category"]: [p["rank"] for p in r["points"]] for r in data},
                         {"Desk": [5, 3], "Home": [22]})
        self.assertEqual(self.client.get("/api/ranks/B000000001").json(), [])

    def test_invalid_and_duplicate_observations(self):
        self.add(None, [("Desk", 10)])
        self.add("bad", [("Desk", 11)])
        self.add("2026-12-01T01:00:00Z", [("Desk", 2), ("Home", -1), ("", 8), ("Bad", True)])
        self.add("2026-12-01T09:00:00+08:00", [("Desk", 1)])
        self.assertEqual(self.db.rank_history("B000000001", "Amazon US", "36003"),
                         [{"category": "Desk", "points": [{"at": "2026-12-01T01:00:00+00:00", "rank": 1}]}])
