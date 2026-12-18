import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from amazon_competitor.library import Library
from amazon_competitor.reviews import Reviews, read_reviews, ModelError

ASIN = "B0B423MVSC"


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Reviews(Library(Path(tmp.name) / "pinyan.db"))
        page = Mock()
        row = dict(id="customer_review-R12345678", stars=4, title="Quality", body="Great but noisy. Read more")
        page.run_js.return_value = [row, row, dict(row, stars=0), dict(row, body="")]
        self.rows = read_reviews(page)
        self.report = dict(products=[dict(asin=ASIN, public_reviews=self.rows)],
                           delivery=dict(postal_code="36003", confirmed=True))

    def test_region_dedupe(self):
        self.assertEqual(len(self.rows), 1)
        self.assertEqual(self.rows[0]["body"], "Great but noisy.")
        self.store.save(self.report)
        self.store.save(self.report)
        self.assertEqual(len(self.store.view(ASIN, "36003")["rows"]), 1)
        self.assertEqual(self.store.view(ASIN, "10001")["rows"], [])
        self.assertEqual(self.store.view("B000000001", "36003")["rows"], [])

    def test_unrated_excerpts_never_overwrite_rated(self):
        page = Mock()
        page.run_js.return_value = [dict(id="R12345678", stars=0, excerpt=True, body="Very nice product")]
        excerpts = read_reviews(page)
        self.assertEqual(excerpts[0]["stars"], 0)
        self.store.save(self.report)
        self.report["products"][0]["public_reviews"] = excerpts
        self.store.save(self.report)
        saved = self.store.view(ASIN, "36003")["rows"]
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["stars"], 4)

    @patch("amazon_competitor.reviews.ModelClient.from_environment")
    def test_batches_reuse_after_timeout(self, model):
        self.report["products"][0]["public_reviews"] = [
            dict(self.rows[0], id=f"R{n:08}") for n in range(23)]
        self.store.save(self.report)
        def response(size):
            return dict(summary="反馈", items=[dict(n=i+1, sentiment="中性", note="示例") for i in range(size)])
        model.return_value.model = "test"
        model.return_value.complete_json.side_effect = [response(20), ModelError("超时"), response(3)]
        with self.assertRaises(ModelError):
            self.store.view(ASIN, "36003", generate=True)
        self.assertEqual(len(self.store.view(ASIN, "36003")["insight"]["tags"]), 20)
        insight = self.store.view(ASIN, "36003", generate=True)["insight"]
        self.assertEqual(insight["counts"], {"中性": 23})
        self.assertEqual(model.call_count, 3)

    def test_unconfirmed(self):
        self.report["delivery"]["confirmed"] = False
        self.store.save(self.report)
        self.assertFalse(self.store.view(ASIN, "36003")["rows"])
        with self.assertRaises(ValueError):
            self.store.view(ASIN, "36003", ["invalid"], True)

    @patch("amazon_competitor.reviews.ModelClient.from_environment")
    def test_evidence_and_cache(self, model):
        self.store.save(self.report)
        model.return_value.model = "test"
        model.return_value.complete_json.return_value = dict(
            summary="质量不错但存在噪声", items=[dict(n=1, sentiment="褒贬并存", note="噪声")],
            issues=[dict(pain="噪声", suggestion="测试噪声", refs=[1, 2]), dict(pain="无依据", suggestion="无", refs=[2])])
        self.store.view(ASIN, "36003", generate=True)
        insight = self.store.view(ASIN, "36003", generate=True)["insight"]
        self.assertEqual(len(insight["issues"]), 1)
        self.assertEqual(insight["issues"][0]["refs"], [self.rows[0]["id"]])
        model.assert_called_once()
        self.rows[0]["body"] = "Changed"
        self.store.save(self.report)
        self.assertIsNone(self.store.view(ASIN, "36003")["insight"])

    @patch("amazon_competitor.reviews.ModelClient.from_environment")
    def test_no_fabricated_sentiment(self, model):
        self.store.save(self.report)
        model.return_value.complete_json.return_value = dict(summary="ok", items=[])
        with self.assertRaises(ModelError):
            self.store.view(ASIN, "36003", generate=True)
