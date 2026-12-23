import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from amazon_competitor.web import create_app


class BusinessTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.client = TestClient(create_app(Path(tmp.name)/"workspace.json"), base_url="http://127.0.0.1:8765")
        self.addCleanup(self.client.close)
        self.path = "/api/business"
        self.header = self.client.get(self.path+"/template").content.decode("utf-8-sig")
        self.sheet = self.header + 'Walmart,SKU01,"升降桌, 白色",100,供应店,A,4.7,200,30,36003\n'

    def send(self, action, **values):
        return self.client.post(self.path, json=dict(action=action, **values))

    def view(self):
        return self.client.get(self.path).json()

    def test_import_preview_atomic_and_isolated(self):
        self.assertEqual(self.send("preview", csv=self.sheet).json()["total"], 1)
        self.assertEqual(self.view()["external"], [])
        self.assertEqual(self.send("import", csv=self.sheet+"eBay,X,X,NaN,,,,,,\n").status_code,400)
        self.assertFalse(self.view()["external"])
        self.assertEqual(self.send("import", csv=self.sheet).json()["updates"],0)
        self.assertEqual(self.send("import", csv=self.sheet.replace(",100,",",200,")).json()["updates"],1)
        self.send("import",csv=self.sheet.replace("Walmart","eBay"))
        self.assertEqual(len(self.view()["external"]),2)
        self.assertFalse(self.client.get("/api/library").json()["products"])

    def test_selection_endpoint_tracks_import_not_preview(self):
        self.send("preview", csv=self.sheet)
        path = self.path + "/selection"
        self.assertEqual(self.client.get(path).json()["records"], {})
        self.send("import", csv=self.sheet)
        self.send("import", csv=self.sheet.replace(",100,", ",120,"))
        item = self.view()["external"][0]
        view = self.client.get(path).json()
        self.assertEqual(view["records"][item["id"]]["days"], [[item["updated"][:10],120,30]])
        detail=self.client.get(self.path+"/trends", params={"product":item["id"]})
        self.assertEqual(detail.json()["days"],view["records"][item["id"]]["days"])
        self.assertEqual(self.client.get(self.path+"/trends", params={"product":""}).status_code,400)

    def test_cost_and_quote(self):
        item="Amazon US/36003/B0B423MVSC"
        cost=dict(product=item,purchase=30,freight=5,fulfillment=8,other=2,fee=15,ads=10,returns=5,target=20)
        self.assertTrue(self.send("cost",**cost).is_success)
        self.assertEqual(self.send("cost",**dict(cost,target=70)).status_code,400)
        self.assertEqual(self.view()["costs"][item]["target"],20)
        quote=dict(product=item,name="示例厂",moq=100,price=20,freight=3,days=12)
        self.send("quote",**quote)
        self.send("quote",**dict(quote,price=18))
        self.assertEqual([q["price"] for q in self.view()["quotes"]],[18])
        self.send("remove",**quote)
        self.assertFalse(self.view()["quotes"])

    @patch("amazon_competitor.business.ModelClient.from_environment")
    def test_ai_uses_selected_fields(self, model):
        model.return_value.model="test"
        model.return_value.complete_json.return_value={"summary":"继续核验成本"}
        self.assertEqual(self.send("analyze",items=[]).status_code,400)
        self.send("analyze",items=[dict(asin="SKU01",market="Walmart",name="private")])
        report=self.view()["reports"][0]
        self.assertNotIn("name",report["items"][0])
        self.assertEqual(report["summary"],"继续核验成本")

        model.return_value.complete_json.return_value={"summary":"报价为 $99.99"}
        self.assertEqual(self.send("analyze",items=[dict(asin="SKU01",market="Walmart",price=99.98)]).status_code,400)
        self.assertEqual(len(self.view()["reports"]),1)
