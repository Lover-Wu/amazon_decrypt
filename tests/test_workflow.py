import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from amazon_competitor.web import create_app


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        app = create_app(Path(temp.name) / "workspace.json")
        self.client = TestClient(app, base_url="http://127.0.0.1:8765")
        self.addCleanup(self.client.close)
        self.service = app.state.research_service

    def business(self, **kwargs):
        return self.client.post("/api/business", json=kwargs)

    @patch("amazon_competitor.business.ModelClient.from_environment")
    def test_terms_filter_and_release_lock(self, model):
        complete = model.return_value.complete_json
        complete.return_value = dict(queries=["Head phones", "head   phones", "https://bad", "USB headset"])
        result = self.business(action="workflow_terms", text="耳机")
        self.assertEqual(result.json()["queries"], ["head phones","usb headset"])
        complete.return_value = dict(queries=["https://bad"])
        self.assertEqual(self.business(action="workflow_terms", text="耳机").status_code, 400)
        self.assertFalse(self.service.analysis_lock.locked())
        complete.return_value = dict(queries=["耳机", "耳机", "蓝牙耳机"])
        result = self.business(action="workflow_supply", text="Orbit ZX42")
        self.assertEqual(result.json()["queries"], ["耳机", "蓝牙耳机"])

    @patch("amazon_competitor.procurement.vision")
    @patch("amazon_competitor.sourcing.search")
    @patch("amazon_competitor.channels.collect")
    def test_external_target_append_inspect_and_vision(self, collect, search, vision):
        image = "https://i.ebayimg.com/images/g/test.jpg"
        product = dict(id="ext-test",market="eBay",asin="123456789",title="Orbit ZX42",image=image,
                       facts={"model":"ZX42"},brand="Orbit",region="36003")
        collect.return_value = ([product],"ok","36003")
        response = self.client.post("/api/channels",json=dict(market="eBay",query="headset",limit=1,region="36003"))
        self.assertEqual(response.status_code,200)
        def supply(action, **args):
            res=self.client.post("/api/sourcing",json=dict(action=action,product=product["id"],**args))
            self.assertEqual(res.status_code,200,res.text)
            return res.json()
        offer=dict(id="42",image="https://cbu01.alicdn.com/img/a.jpg")
        search.return_value=[dict(offer,id="41")]
        supply("search", term="原始", limit=1)
        search.return_value=[offer]
        supply("append",term="新增",limit=1)
        supply("append",term="新增",limit=1)
        self.assertEqual([o["id"] for o in supply("view")["items"]],["42","41"])
        record=supply("inspect",id="42")
        self.assertEqual(record["target"],image)
        self.assertEqual(record["identity"]["Model Number"],"ZX42")
        vision.return_value={"verdict":"相似"}
        supply("vision",id="42")
        vision.assert_called_once_with([image,offer["image"]])
