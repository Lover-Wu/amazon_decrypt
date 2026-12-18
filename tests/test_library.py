from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from amazon_competitor.web import create_app
from amazon_competitor.library import Library


def example(zip_code="36003", title="测试商品"):
    return {"keyword": "升降桌", "delivery": {"postal_code": zip_code, "confirmed": True},
            "products": [{"asin": "B000000001", "title": title, "price": "$99.98", "status": "collected"}]}


class LibraryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / ".web-workspace.json"

    def test_migration_keeps_original_snapshots_and_region(self):
        record = {"report": dict(example(), workspace_id="recent"), "analysis": {"count": 1}}
        self.path.write_text(json.dumps(record))
        original = self.path.read_bytes()
        db = Library(self.path.parent / "test.sqlite")
        db.migrate(self.path.parent)
        db.migrate(self.path.parent)
        db.archive(example("10001"), "采集")
        db.archive(example(title="新标题"), "采集")
        result = db.overview()
        self.assertEqual(len(result["batches"]), 3)
        self.assertEqual(len(result["analyses"]), 1)
        self.assertEqual(len(result["products"]), 2)
        self.assertIn("新标题", [p["title"] for p in result["products"]])
        self.assertEqual(db.report("recent"), record["report"])
        self.assertEqual(original, self.path.read_bytes())

    def client(self):
        return TestClient(create_app(self.path), base_url="http://127.0.0.1:8765")

    def test_import_excel_and_access(self):
        c = self.client()
        self.assertEqual(c.get("/api/library", headers={"Origin": "https://invalid.example"}).status_code, 403)
        self.assertEqual(c.post("/api/import", json={"products": []}).status_code, 400)
        data = example(title="=1+1")
        report = c.post("/api/import", json=data).json()
        self.assertEqual(c.get("/api/reports/" + report["workspace_id"]).json(), report)
        reply = c.post("/api/excel", json=report)
        cell = load_workbook(BytesIO(reply.content)).active["B2"]
        self.assertEqual(cell.value, "=1+1")
        self.assertEqual(cell.data_type, "s")
        self.assertEqual(c.post("/api/research", json={"query": "desk", "product_limit": 101}).status_code, 400)

    @patch("amazon_competitor.web_analysis.analyze_products")
    @patch("amazon_competitor.scraping.collection.collect_with_browser")
    def test_task_analysis_and_restart(self, collect, analyze):
        collect.return_value = example()
        analyze.return_value = {"count": 1, "model": "test", "findings": []}
        c = self.client()
        data = {"query": "升降桌", "postal_code": "36003", "product_limit": 1}
        result = c.post("/api/research", json=data).json()
        self.assertTrue(collect.call_args.kwargs["interactive"])
        self.assertEqual(c.post("/api/analyze", json=result).status_code, 200)
        collect.return_value = {"keyword": "desk", "products": [], "search_error": "无法确认邮编"}
        c.post("/api/research", json=data)
        c = self.client()
        archive = c.get("/api/library").json()
        self.assertEqual([job["state"] for job in archive["tasks"]], ["失败", "已完成"])
        self.assertEqual(len(archive["analyses"]), 1)
        self.assertEqual(c.get("/api/workspace").json()["report"], result)
