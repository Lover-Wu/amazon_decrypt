import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from amazon_competitor import notify
from amazon_competitor.web import create_app
from amazon_competitor.markets import parse, search_url
from amazon_competitor.google_trends import parse_csv
from amazon_competitor.scheduler import next_due


class Extensions(unittest.TestCase):
    def test_markets(self):
        for market, link in [
            ("AliExpress", "https://www.aliexpress.com/item/100123456.html"),
            ("AliExpress", "https://www.aliexpress.us/item/100123456.html"),
            ("Temu", "https://www.temu.com/us/sample-g-100123456.html"),
            ("Temu", "https://www.temu.com/goods.html?goods_id=100123456"),
            ("TikTok Shop", "https://www.tiktok.com/shop/pdp/sample/100123456"),
            ("TikTok Shop", "https://www.tiktok.com/view/product/100123456"),
        ]:
            card = dict(url=link, title="Example case", raw="US $19.25\n5 stars 33 reviews")
            row = parse(market, card, "case")
            self.assertEqual((row["asin"], row["price"], row["region"]), ("100123456", 19.25, ""))
            self.assertIsNone(parse(market, dict(card, raw="CAD $45.00"), "case")["price"])
            self.assertIsNone(parse(market, dict(card, url=link.replace("www.", "www.evil.")), "case"))
            self.assertIn("phone+case", search_url(market, "phone case"))

    def test_google(self):
        result = parse_csv(
            "\ufeffCategory: All\n\nWeek,desk: (United States)\n2025-01-02,<1\n2025-01-09,100\n2025-01-16,101"
        )
        self.assertEqual(result["points"], [("2025-01-02", 0.5), ("2025-01-09", 100)])
        with self.assertRaises(ValueError):
            parse_csv("Week,a,b\n2026-01-01,5,5")

    def test_time(self):
        now = datetime.fromisoformat("2026-12-21T09:00:00+08:00")
        self.assertEqual(next_due(now, "09:00", -1), "2026-12-22T09:00:00+08:00")
        self.assertEqual(next_due(now, "09:00", 0), "2026-12-28T09:00:00+08:00")

    @patch("amazon_competitor.notify.smtplib.SMTP_SSL")
    @patch("amazon_competitor.notify.requests.post")
    def test_transport(self, post, smtp):
        env = dict(
            PINYAN_WECOM_URL="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=XXXX",
            PINYAN_FEISHU_URL="https://open.feishu.cn/open-apis/bot/v2/hook/test",
            PINYAN_FEISHU_SECRET="test",
            PINYAN_SMTP_HOST="smtp.invalid",
            PINYAN_SMTP_USER="a@example.org",
            PINYAN_SMTP_TO="b@example.org",
            PINYAN_SMTP_PASSWORD="test",
        )
        post.return_value.status_code = 200
        post.return_value.json.return_value = dict(errcode=0, code=0)
        notify.deliver("企业微信", "x", env)
        self.assertFalse(post.call_args.kwargs["allow_redirects"])
        notify.deliver("飞书", "x", env)
        self.assertIn("sign", post.call_args.kwargs["json"])
        smtp.return_value.send_message.return_value = {}
        notify.deliver("邮件", "x", env)
        smtp.return_value.send_message.assert_called_once()
        post.return_value.json.return_value = {"code": 123}
        with self.assertRaises(ValueError):
            notify.deliver("飞书", "x", env)


class Backend(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        app = create_app(Path(temp.name) / "workspace.json")
        self.client = TestClient(app, base_url="http://127.0.0.1:8765")
        self.addCleanup(self.client.close)
        self.s = app.state.scheduler
        self.path = "/api/scheduler"

    @patch("amazon_competitor.notify.settings", return_value={"PINYAN_WECOM_URL": "hidden"})
    @patch("amazon_competitor.notify.deliver")
    def test_queue(self, deliver, settings):
        self.assertEqual(
            self.client.post(
                self.path,
                json=dict(
                    action="routes",
                    routes=[
                        ["企业微信", "竞品变化"],
                        ["企业微信", "货源变化"],
                        ["企业微信", "每日简报"],
                    ],
                ),
            ).status_code,
            200,
        )
        with self.s.library.db() as db:
            db.execute("INSERT INTO alerts(asin,region,kind,detail) VALUES('x','12345','降价','test')")
            db.execute("INSERT INTO briefs VALUES('2026-12-23','t','model','summary')")
            for stock in (10, 0):
                db.execute(
                    "INSERT OR REPLACE INTO offer_reviews VALUES('12345',?)",
                    (json.dumps(dict(skus=[dict(dimension="color", name="red", stock=stock, yuan=5)])),),
                )
        self.assertNotIn("hidden", self.client.get(self.path).text)
        self.assertEqual(len(self.s.view()["delivery"]), 3)
        notify.flush(self.s.library)
        deliver.assert_called_once()
        deliver.side_effect = ValueError("secret")
        notify.flush(self.s.library)
        self.assertEqual(self.s.view()["delivery"][1]["attempts"], 1)
        self.client.post(self.path, json=dict(action="routes", routes=[]))
        self.assertEqual(self.s.view()["delivery"][1]["state"], "已取消")

    def test_scheduled_node(self):
        config = dict(
            category="case",
            sites=["Temu"],
            zip="12345",
            min=10,
            max=60,
            limit=5,
            words=1,
            candidates=2,
            offers=1,
            maxCalls=4,
            minutes=15,
            maxKg=1,
            kg=0.2,
            length=10,
            width=10,
            height=10,
            qty=2,
            fx=7,
            budget=200,
            step=1,
            divisor=5000,
            fees={"Temu": {}},
            google=True,
        )
        data = dict(
            config=config, settings={}, plans={}, action="create", time="09:00", weekday=-1, consent=True
        )
        self.assertEqual(self.client.post(self.path, json=data).status_code, 200)
        self.client.post(self.path, json=dict(action="now", id=1))
        attempts = []

        def response(path, payload):
            if path == "google-trends":
                attempts.append(self.client.post(self.path, json=dict(action="now", id=1)).is_success)
            if path == "business":
                return {"queries": ["case"]}
            if path == "google-trends":
                return {"label": "case", "points": [["2025-01", 2], ["2025-02", 3]]}
            if path == "channels":
                return {"codes": ["12345"], "region": ""}
            if path == "inventory":
                return {
                    "products": [],
                    "external": [
                        dict(
                            id="ext-example",
                            asin="12345",
                            region="",
                            market="Temu",
                            price=5,
                            title="case",
                        )
                    ],
                }
            raise ValueError("unknown")

        with patch.object(self.s, "dispatch", side_effect=response):
            self.s.tick()
            self.s.tick()
        self.assertEqual(attempts, [False])
        runs = self.s.view()["runs"]
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]["status"], "已完成")
        job = self.client.post(self.path, json=dict(action="result", id=1)).json()
        self.assertEqual(job["google"]["label"], "case")
        self.assertEqual(job["filtered"][0]["reason"], "售价超范围")
        for action in ("pause", "enable", "remove"):
            self.assertTrue(self.client.post(self.path, json=dict(action=action, id=1)).is_success)
        self.assertFalse(self.s.view()["plans"])
