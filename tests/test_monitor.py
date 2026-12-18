import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from amazon_competitor.library import Library
from amazon_competitor.monitor import Monitor, ModelError, changes, signals
from amazon_competitor.web import create_app

ASIN = "B0B423MVSC"
RULE = dict(action="save", asins=[ASIN], region="36003", hours=24, pct=5, delta=100)


class WatchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.library = Library(self.root / "pinyan.db")
        self.service = Mock()
        self.service.collection_lock.locked.return_value = False
        self.monitor = Monitor(self.library, self.service)
        self.monitor.action(RULE)

    def record(self, price=None, rank=None, stock=None, coupon=None, region="36003"):
        item = dict(asin=ASIN, title="Desk", status="collected", price=price, coupon=coupon,
                    product_details={"商品概览": {"库存状态": stock}},
                    sales_ranks=[dict(category="Desks", rank=rank)])
        self.monitor.record("36003", [ASIN], dict(products=[item], delivery=dict(confirmed=True, postal_code=region)))

    def test_changes_missing_evidence_and_read(self):
        self.record("$100.00", 305, "In Stock", "")
        self.record()
        self.record("$9.00", 1, "Currently unavailable", "Save 50%", "10001")
        self.assertEqual(self.monitor.unread(), 0)
        self.record("$95", 205, "Only 3 left in stock", "Apply $5 coupon")
        self.record("$95", 205, "Only 3 left in stock", "Apply $5 coupon")
        view = self.monitor.view()
        self.assertEqual(view["unread"], 4)
        self.assertEqual({i["kind"] for i in view["alerts"]}, {"库存变化", "优惠券", "排名异动", "降价"})
        self.monitor.action(dict(action="read", id=view["alerts"][0]["id"]))
        self.record("$94", 204, "In Stock", "")
        self.assertEqual(self.monitor.unread(), 2)

    def test_category_and_price(self):
        self.assertEqual(signals(dict(price="$1,299.98"))["price"], 1299.98)
        self.assertNotIn("price", signals(dict(price="$20 - $40")))
        self.assertFalse(list(changes(dict(ranks={"A": 500}), dict(ranks={"B": 1}), 0, 1)))

    def test_due_pause_restart_retry(self):
        self.monitor.action(dict(RULE, action="pause"))
        self.monitor.tick()
        self.service.handle_research.assert_not_called()
        self.monitor.action(dict(RULE, action="enable"))
        self.service.handle_research.return_value = JSONResponse({"error": "网络异常"}, status_code=502)
        self.monitor.tick()
        Monitor(self.library, self.service).tick()
        self.service.handle_research.assert_called_once_with(
            {"asins": [ASIN], "postal_code": "36003"}, monitoring=True)
        self.assertEqual(self.monitor.view()["items"][0]["error"], "网络异常")

    @patch("amazon_competitor.monitor.ModelClient.from_environment")
    def test_daily_and_fallback(self, model):
        self.record("$100")
        self.monitor.action(dict(action="config", time="00:00", enabled=True))
        model.return_value.model = "test"
        model.return_value.complete_json.return_value = {"summary": "今日报价 100 美元"}
        self.monitor.tick()
        self.monitor.tick()
        model.assert_called_once()
        self.assertEqual(self.monitor.view()["briefs"][0]["source"], "AI · test")
        model.side_effect = ModelError("超时")
        self.monitor.brief(True)
        self.assertEqual(self.monitor.view()["briefs"][0]["source"], "规则摘要")

    def test_local_api(self):
        with TestClient(create_app(self.root / "workspace.json"), base_url="http://127.0.0.1:8765") as client:
            for bad in (dict(hours=0), dict(region="3600"), dict(delta=True), dict(pct=-1)):
                self.assertEqual(client.post("/api/monitor", json={**RULE, **bad}).status_code, 400)
            self.assertEqual(client.post("/api/monitor", json=dict(RULE, region="10001")).status_code, 200)
            self.assertEqual(len(client.get("/api/monitor").json()["items"]), 2)
            client.post("/api/monitor", json=dict(RULE, action="remove"))
            self.assertEqual(client.get("/api/monitor").json()["items"][0]["region"], "10001")
