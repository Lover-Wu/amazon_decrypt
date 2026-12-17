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
from amazon_competitor.model.grouping import compare_labels, evidence_batches, group_batch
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

    def test_batches_merge_synonyms_and_preserve_original_asin_evidence(self):
        products = saved_report()["products"]
        long_bullet = "Easy to assemble. " + "Additional original text. " * 15
        products[0]["bullet_points"] = [long_bullet, "Labeled parts make assembly fast."]
        products[1]["bullet_points"].append(long_bullet)
        model = Mock()

        def respond(_, payload):
            if "labels" in payload:
                return {"groups": [[row["id"] for row in payload["labels"]]]}
            rows = payload["evidence"]
            self.assertLessEqual(len(rows), 2)
            themes = []
            for row in rows:
                if row["source"] == "五点描述":
                    label = "易安装" if row["text"].startswith("Easy") else "装配省力"
                    themes.append({"label": label, "evidence_ids": [row["id"], row["id"]]})
            if rows[0]["id"] != "E001":
                themes.append({"label": "无效的跨批引用", "evidence_ids": ["E001"]})
            return {"themes": themes}

        model.complete_json.side_effect = respond
        with patch("amazon_competitor.model.grouping.MAX_EVIDENCE_PER_BATCH", 2):
            count, themes = model_selling_points(model, "desk", products)
        self.assertEqual(count, 2)
        self.assertEqual(len(themes), 1)
        self.assertEqual({item.asin for item in themes[0][1]}, {"B000000001", "B000000002"})
        for item in themes[0][1]:
            product = next(row for row in products if row["asin"] == item.asin)
            self.assertEqual(item.url, product["url"])
            self.assertIn(item.quote, product["bullet_points"])
        evidence_calls = [call.args[1]["evidence"] for call in model.complete_json.call_args_list
                          if "evidence" in call.args[1]]
        self.assertEqual(sum(row["text"].startswith("Easy") for batch in evidence_calls for row in batch), 1)
        self.assertTrue(any("labels" in call.args[1] for call in model.complete_json.call_args_list))

    def test_evidence_batches_stay_within_both_limits_and_split_retryable_errors(self):
        rows = [{"id": f"E{i}", "source": "五点描述", "text": "a" * 260} for i in range(12)]
        batches = list(evidence_batches(rows))
        self.assertEqual([len(batch) for batch in batches], [4, 4, 4])
        self.assertTrue(all(sum(len(row["text"]) for row in batch) <= 1050 for batch in batches))
        model = Mock()
        model.complete_json.side_effect = [
            ModelError("模型请求超时", retryable=True),
            {"themes": [{"label": "易清洁", "evidence_ids": ["E0"]}]},
            {"themes": [{"label": "易清洁", "evidence_ids": ["E3"]}]},
        ]
        with patch("amazon_competitor.model.grouping.sleep"):
            result = group_batch(model, "desk", batches[0])
        self.assertEqual([entry[2] for entry in result], [{"E0"}, {"E3"}])
        self.assertEqual([len(call.args[1]["evidence"]) for call in model.complete_json.call_args_list], [4, 2, 2])

    def test_merge_retry_subdivides_only_failed_work_and_keeps_successful_pairs(self):
        rows = [{"id": f"T{i}", "label": f"label {i}"} for i in range(1, 5)]
        model = Mock()

        def respond(_, payload):
            ids = tuple(row["id"] for row in payload["labels"])
            if len(ids) > 2 or ids == ("T2", "T4"):
                raise ModelError("模型请求超时", retryable=True)
            if ids == ("T1", "T3"):
                return {"groups": [["T1", "T3", "T99"]]}
            return {"groups": []}

        model.complete_json.side_effect = respond
        with patch("amazon_competitor.model.grouping.sleep"):
            found, pending = compare_labels(model, rows[:2], rows[2:], set())
        self.assertEqual(found, {("T1", "T3")})
        self.assertEqual(pending, {("T2", "T4")})
        attempted = [
            tuple(row["id"] for row in call.args[1]["labels"])
            for call in model.complete_json.call_args_list
        ]
        self.assertEqual(attempted.count(("T1", "T3")), 1)
        self.assertEqual(attempted.count(("T2", "T4")), 2)
        self.assertIn(("T1", "T4"), attempted)
        self.assertIn(("T2", "T3"), attempted)

    def test_unresolved_synonyms_produce_an_ai_report_with_an_incomplete_note(self):
        def respond(request):
            data = json.loads(json.loads(request.content)["messages"][1]["content"])
            if "labels" in data:
                raise httpx.ReadTimeout("synonym request timed out", request=request)
            row = data["evidence"][0]
            label = "易安装" if "Easy" in row["text"] else "装配省力"
            result = {"themes": [{"label": label, "evidence_ids": [row["id"]]}]}
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(result)}}]})

        with TemporaryDirectory() as directory, patch.dict(os.environ, MODEL_ENV), mock_sdk(respond):
            output_dir = Path(directory)
            source = output_dir / "raw.json"
            data = saved_report()
            for row in data["products"]:
                row["product_details"] = {}
            source.write_text(json.dumps(data), encoding="utf-8")
            with patch("amazon_competitor.model.grouping.MAX_EVIDENCE_PER_BATCH", 1), patch(
                "amazon_competitor.model.grouping.sleep"
            ):
                exit_code = main(["--input-json", str(source), "--ai-analysis", "--output-dir", str(output_dir)])
            report = next(output_dir.glob("*.md")).read_text(encoding="utf-8")

        self.assertEqual(exit_code, 1)
        self.assertIn("跨批同义比较仍有 1 对标签未核实", report)
        self.assertIn("**易安装**（1 / 2 个 ASIN）", report)
        self.assertIn("**装配省力**（1 / 2 个 ASIN）", report)
        self.assertIn("Quick setup with labeled parts.", report)
        self.assertNotIn("以下使用本地规则分析", report)

    def test_ambiguous_attributes_do_not_raise_feature_coverage(self):
        products = saved_report()["products"]
        products[1]["bullet_points"] = []
        products[1]["product_details"] = {"Features": {
            "Number of Height Positions": "3",
            "Recommended Number of People for Assembly": "1",
            "Base Type": "Metal",
        }}
        model = Mock()
        model.complete_json.return_value = {"themes": [
            {"label": "安装简便", "evidence_ids": ["E001", "E004"]},
            {"label": "桌面升降", "evidence_ids": ["E003"]},
            {"label": "金属框架", "evidence_ids": ["E005"]},
        ]}
        count, themes = model_selling_points(model, "desk", products)
        self.assertEqual(count, 2)
        self.assertEqual([(label, [e.asin for e in rows]) for label, rows in themes], [
            ("安装简便", ["B000000001"]),
        ])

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
