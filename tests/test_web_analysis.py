import unittest
from unittest.mock import Mock, patch

from amazon_competitor.model.client import ModelError
from amazon_competitor.web_analysis import BATCH_SIZE, analyze_products, prepare_products, search_keyword


class WebAnalysisTest(unittest.TestCase):
    def test_known_chinese_search_does_not_call_model(self):
        with patch("amazon_competitor.web_analysis.ModelClient.from_environment") as load_model:
            keyword, note = search_keyword("黑色升降桌", {"黑色": "black", "升降桌": "standing desk", "桌": "desk"})
        self.assertEqual(keyword, "black standing desk")
        self.assertIsNone(note)
        load_model.assert_not_called()

    def test_model_answer_contains_only_known_asin_references(self):
        model = Mock(model="test-model")
        model.complete_json.return_value = {
            "summary": "这是示例总结。",
            "findings": [
                {"title": "收纳", "detail": "带收纳架。", "asins": ["B000000001", "B999999999", "B000000001"]},
                {"title": "未知商品", "detail": "无有效商品依据。", "asins": ["B999999999"]},
            ],
        }
        with patch("amazon_competitor.web_analysis.ModelClient.from_environment", return_value=model):
            result = analyze_products({"keyword": "电脑桌", "question": "收纳有何区别？", "products": [{
                "asin": "B000000001", "title": "Desk with shelf", "price": "$39.99",
                "rating": 4.5, "review_count": 20, "bullet_points": ["Includes a shelf."],
                "product_details": {"Specifications": {"Material": "Wood"}}, "url": "https://example.com",
            }]})
        self.assertEqual(result["findings"], [{"title": "收纳", "detail": "带收纳架。", "asins": ["B000000001"]}])
        request = model.complete_json.call_args.args[1]
        self.assertEqual(request["question"], "收纳有何区别？")
        self.assertEqual(request["products"][0]["review_count"], 20)
        self.assertIn("Includes a shelf.", request["products"][0]["evidence"])
        self.assertNotIn("url", request["products"][0])

    def test_transient_timeout_retries_with_shorter_evidence_and_keeps_question(self):
        model = Mock(model="test-model")
        model.complete_json.side_effect = [
            ModelError("模型请求超时", retryable=True),
            {"summary": "重试后得到的结果。"},
        ]
        progress = Mock()
        with patch("amazon_competitor.web_analysis.ModelClient.from_environment", return_value=model) as load_model:
            result = analyze_products({"question": "比较主要卖点", "products": [{
                "asin": "B000000001", "title": "Desk",
                "bullet_points": ["Steel frame " * 16] * 8,
            }]}, progress=progress)
        first, second = [call.args[1] for call in model.complete_json.call_args_list]
        self.assertEqual(first["question"], second["question"])
        self.assertLess(len(second["products"][0]["evidence"]), len(first["products"][0]["evidence"]))
        self.assertEqual(result["analyzed_count"], 1)
        self.assertGreater(load_model.call_args.kwargs["timeout"], 45)
        self.assertIn("重试", progress.call_args.args[0])

    def test_batch_and_summary_failures_keep_completed_findings(self):
        products = [{"asin": f"B{index:09d}", "title": f"Desk {index}"} for index in range(BATCH_SIZE + 1)]
        model = Mock(model="test-model")

        def respond(_instruction, request):
            if "batches" in request:
                raise ModelError("汇总超时", retryable=True)
            if len(request["products"]) == 1:
                raise ModelError("批次超时", retryable=True)
            return {"summary": "已完成首批分析。"}

        model.complete_json.side_effect = respond
        with patch("amazon_competitor.web_analysis.ModelClient.from_environment", return_value=model):
            result = analyze_products({"products": products})
        self.assertEqual(result["count"], BATCH_SIZE + 1)
        self.assertEqual(result["analyzed_count"], BATCH_SIZE)
        self.assertEqual(result["findings"][0]["detail"], "已完成首批分析。")
        self.assertEqual(len(result["notes"]), 2)

    def test_prepare_products_accepts_up_to_one_hundred(self):
        products = [{"asin": f"B{index:09d}"} for index in range(101)]
        self.assertEqual(len(prepare_products(products[:100])), 100)
        with self.assertRaises(ValueError):
            prepare_products(products)
