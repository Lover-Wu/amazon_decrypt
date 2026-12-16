import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import httpx
from openai import OpenAI

from amazon_competitor.cli import main
from amazon_competitor.model.assistance import model_selling_points, supplement_details
from amazon_competitor.model.client import ModelClient, ModelError
from amazon_competitor.scraping.collection import AMAZON_US


def saved_report():
    return {
        "keyword": "desk",
        "generated_at": "2026-12-16T00:00:00+00:00",
        "requested_count": 10,
        "search_error": None,
        "detail_stop": None,
        "products": [
            {
                "asin": f"B{rank:09d}", "url": f"{AMAZON_US}/dp/B{rank:09d}", "rank": rank,
                "title": "Wood Desk", "price": None, "status": "collected", "reason": None,
                "bullet_points": [text], "product_details": {"Features": {"Material": "Wood"}},
            }
            for rank, text in enumerate(("Easy to assemble.", "Quick setup with labeled parts."), 1)
        ],
    }


MODEL_ENV = {
    "LLM_BASE_URL": "https://model.example/v1",
    "LLM_API_KEY": "test-only-key",
    "LLM_MODEL": "test-only-model",
}


def mock_sdk(handler):
    return patch(
        "amazon_competitor.model.client.OpenAI",
        side_effect=lambda **settings: OpenAI(**settings, http_client=httpx.Client(transport=httpx.MockTransport(handler))),
    )


class ModelAssistanceTest(unittest.TestCase):
    def test_loads_env_file_without_any_default_provider(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            env_file = Path(directory) / ".env"
            env_file.write_text("\n".join(f"{key}={value}" for key, value in MODEL_ENV.items()), encoding="utf-8")
            model = ModelClient.from_environment(env_file)
            self.assertEqual(model.model, "test-only-model")
            self.assertEqual(str(model.client.base_url), "https://model.example/v1/")
            env_file.write_text("LLM_API_KEY=\n", encoding="utf-8")
            with self.assertRaisesRegex(ModelError, "LLM_BASE_URL、LLM_API_KEY、LLM_MODEL"):
                ModelClient.from_environment(env_file)

    def test_saved_json_cli_uses_configured_api_and_verifies_evidence(self):
        def respond(request):
            self.assertEqual(str(request.url), "https://model.example/v1/chat/completions")
            self.assertEqual(request.headers["authorization"], "Bearer test-only-key")
            data = json.loads(request.content)
            self.assertEqual(data["model"], "test-only-model")
            evidence = json.loads(data["messages"][1]["content"])["evidence"]
            identifiers = [item["id"] for item in evidence if item["source"] == "五点描述"]
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({
                "themes": [
                    {"label": "安装简便", "evidence_ids": [*identifiers, identifiers[0], "invented-id"]},
                    {"label": "无证据卖点", "evidence_ids": ["invented-id"]},
                ],
            })}}]})

        with TemporaryDirectory() as directory, patch.dict(os.environ, MODEL_ENV), mock_sdk(respond) as sdk:
            output_dir = Path(directory)
            source = output_dir / "raw.json"
            original = json.dumps(saved_report(), ensure_ascii=False)
            source.write_text(original, encoding="utf-8")
            with patch("amazon_competitor.scraping.collection.ChromiumPage") as browser:
                result = main(["--input-json", str(source), "--ai-analysis", "--output-dir", str(output_dir)])
                browser.assert_not_called()
            self.assertEqual(result, 0)
            self.assertEqual(source.read_text(encoding="utf-8"), original)
            report = next(output_dir.glob("*.md")).read_text(encoding="utf-8")
            self.assertIn("test-only-model", report)
            self.assertIn("**安装简便**（2 / 2 个 ASIN）", report)
            self.assertIn("Quick setup with labeled parts.", report)
            self.assertNotIn("无证据卖点", report)
            self.assertNotIn("test-only-key", report)
            self.assertEqual(sdk.call_count, 1)

    def test_api_error_produces_a_local_report_without_leaking_provider_response(self):
        def reject(_):
            return httpx.Response(401, json={"error": {"message": "sensitive provider response"}})

        with TemporaryDirectory() as directory, patch.dict(os.environ, MODEL_ENV), mock_sdk(reject):
            output_dir = Path(directory)
            source = output_dir / "raw.json"
            source.write_text(json.dumps(saved_report()), encoding="utf-8")
            result = main(["--input-json", str(source), "--ai-analysis", "--output-dir", str(output_dir)])
            report = next(output_dir.glob("*.md")).read_text(encoding="utf-8")
            self.assertEqual(result, 1)
            self.assertIn("模型接口返回 HTTP 401", report)
            self.assertIn("以下使用本地规则分析", report)
            self.assertNotIn("sensitive provider response", report)

    def test_model_cannot_supply_a_theme_without_valid_evidence(self):
        model = Mock()
        model.complete_json.return_value = {"themes": [{"label": "主题", "evidence_ids": [{"id": "E001"}]}]}
        with self.assertRaisesRegex(ModelError, "原文"):
            model_selling_points(model, "desk", saved_report()["products"])

    def test_supplement_accepts_only_original_visible_text_and_ignores_wrong_source(self):
        product = {"asin": "B000000001", "bullet_points": [], "product_details": {}}
        visible = SimpleNamespace(is_displayed=True)
        hidden = SimpleNamespace(is_displayed=False)
        sections = {
            "css:#featurebullets_feature_div": SimpleNamespace(text="Includes a steel frame.\nNot waterproof.", states=visible),
            "css:#productFactsDesktop_feature_div": SimpleNamespace(text="Private hidden text", states=hidden),
            "css:#productOverview_feature_div": SimpleNamespace(text="Material\nSteel", states=visible),
        }
        page = Mock()
        page.ele.side_effect = lambda selector, **kwargs: sections.get(selector)
        model = Mock()
        model.complete_json.return_value = {
            "bullet_points": [
                {"source": "S1", "quote": "Includes a steel frame."},
                {"source": "S1", "quote": "waterproof."},
                {"source": "S2", "quote": "Steel"},
            ],
            "product_details": [
                {"source": "S2", "name": "Material", "value": "Steel"},
                {"source": "S2", "name": "Weight", "value": "10 kg"},
            ],
        }

        supplement_details(model, page, product)

        self.assertNotIn("Private hidden text", str(model.complete_json.call_args))
        self.assertEqual(product["bullet_points"], ["Includes a steel frame."])
        self.assertEqual(product["product_details"], {"AI 补采": {"Material": "Steel"}})
        self.assertEqual(
            product["ai_extraction_evidence"]["product_details"]["Material"]["selector"],
            "#productOverview_feature_div",
        )
        supplement_details(model, page, product)
        model.complete_json.assert_called_once()
