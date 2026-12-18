from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from DrissionPage._elements.session_element import make_session_ele
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from amazon_competitor.library import Library, excel
from amazon_competitor.scraping.collection import collect_report, product_record
from amazon_competitor.scraping.variants import extract_variants
from amazon_competitor.web import create_app, parse_batch, read_batch_file


class BatchTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / ".web-workspace.json"

    def client(self):
        return TestClient(create_app(self.path), base_url="http://127.0.0.1:8765")

    def test_batch_normalization_and_invalid_inputs(self):
        self.assertEqual(parse_batch(["b000000001", "https://amazon.com/dp/B000000001"]), ["B000000001"])
        for values in ([], ["bad"], ["https://evil.example/dp/B000000001"], [f"B{x:09d}" for x in range(101)]):
            with self.assertRaises(ValueError):
                parse_batch(values)

    def test_import_and_variant_export(self):
        items = [{"asin": "B000000001", "variants": [{"asin": "B000000002", "options": {"颜色": "蓝色"}}]}]
        content = excel(items)
        self.assertEqual(read_batch_file(content), ["B000000001"])
        self.assertEqual(load_workbook(BytesIO(content))["SKU 规格"]["E2"].value, "颜色 · 蓝色")
        c = self.client()
        response = c.post("/api/batch-file", content=b"ASIN,price\nb000000001,100\nB000000001,99",
                          headers={"Content-Type": "application/octet-stream"})
        self.assertEqual(response.json(), ["B000000001"])

    def test_prices_are_scoped_dated_and_unique(self):
        db = Library(self.path.parent / "test.db")
        for i, (region, price, stamp) in enumerate([
            ("10001", "$5", "2026-11-03T00:00:00Z"), ("36003", "$1,020.15", "2026-11-02T00:00:00Z"),
            ("36003", "$39", "2026-11-01T00:00:00Z"), ("36003", "$99", None),
            ("36003", "暂无报价", "2026-11-04T00:00:00Z"), ("36003", "$39", "2026-11-01T00:00:00Z")
        ]):
            db.archive(dict(keyword="desk", generated_at=stamp, workspace_id=str(i), products=[
                dict(asin="B000000001", region=region, price=price, title="Desk")]), "测试")
        points = db.price_history("B000000001", "Amazon US", "36003")
        self.assertEqual([p["price"] for p in points], [39, 1020.15])
        self.assertFalse(db.price_history("B000000001", "Amazon UK", "36003"))

    def test_public_sku_map_does_not_copy_price_to_other_asins(self):
        doc = make_session_ele("""<html><script>{"dimensions":["color_name"], "parentAsin":"B000000003",
            "dimensionValuesDisplayData":{"B000000001":["Blue"],"B000000002":["Red"]}}</script></html>""")
        item = {"asin": "B000000001", "price": "$45"}
        extract_variants(doc, item)
        self.assertEqual(item["parent_asin"], "B000000003")
        self.assertEqual(item["variants"][1]["options"]["颜色"], "Red")
        self.assertNotIn("price", item["variants"][1])

    def test_actual_detail_loop_skips_processed_items(self):
        from unittest.mock import Mock
        page = Mock()
        page.ele.return_value = None
        items = [product_record("B000000001"), product_record("B000000002", 2)]
        items[0].update(title="First", status="collected")
        with patch("amazon_competitor.scraping.collection.open_page") as visit:
            page.url = items[1]["url"]
            result = collect_report(page, "test", 1, candidates=items, processed=1)
        visit.assert_called_once_with(page, items[1]["url"] + "?language=en_US", None)
        self.assertEqual(result["products"][0]["title"], "First")

    @patch("amazon_competitor.scraping.collection.collect_with_browser")
    def test_pause_reopen_and_resume(self, collect):
        client = self.client()
        codes = ["B000000001", "B000000002"]
        items = [product_record(c, i) for i, c in enumerate(codes, 1)]
        def first(*args, **kw):
            job = client.get("/api/library").json()["tasks"][0]["id"]
            kw["checkpoint"](items, 0)
            items[0].update(title="First", status="collected")
            self.assertTrue(client.post("/api/pause", json={"job": job}).json()["pausing"])
            kw["checkpoint"](items, 1)
        collect.side_effect = first
        result = client.post("/api/research", json={"asins": codes, "postal_code": "36003"}).json()
        self.assertTrue(result["paused"])
        client = self.client()
        job = result["job"]
        collect.side_effect = None
        items[1].update(title="Second", status="collected")
        collect.return_value = dict(keyword="Test", products=items)
        self.assertEqual(client.post("/api/resume", json={"job": job}).status_code, 200)
        self.assertEqual(collect.call_args.kwargs["processed"], 1)
        self.assertEqual(collect.call_args.kwargs["postal_code"], "36003")
        self.assertEqual(collect.call_args.kwargs["candidates"][0]["title"], "First")
        self.assertEqual(client.post("/api/resume", json={"job": job}).status_code, 400)

    def test_restart_after_crash(self):
        path = self.path.parent / "test.db"
        db = Library(path)
        job = db.task("desk", "36003", 2, {"query": "desk"})
        db.checkpoint(job, [product_record("B000000001"), product_record("B000000002")], 1)
        restored = Library(path)
        self.assertEqual(restored.overview()["tasks"][0]["state"], "服务中断")
        self.assertEqual(restored.resume(job)["processed"], 1)
