import unittest
from unittest.mock import Mock, patch, call
from pathlib import Path
from tempfile import TemporaryDirectory

from amazon_competitor.web import ResearchScreenshots

from DrissionPage.errors import NoRectError

from amazon_competitor.scraping.collection import (
    CollectionError, CollectionStopped, PostalRejected, apply_delivery_zip, collect_report, confirm_delivery, prepare_delivery,
)


class DeliveryTest(unittest.TestCase):
    @patch("amazon_competitor.scraping.collection.sleep")
    def test_relocates_disappearing_confirmation(self, sleep):
        page = Mock()
        hidden, old, new = Mock(), Mock(), Mock()
        hidden.states.has_rect = False
        old.click.side_effect = NoRectError()
        page.eles.side_effect = [[], [hidden, old], [], [new]]
        confirm_delivery(page, "36003")
        hidden.click.assert_not_called()
        new.click.assert_called_once_with(by_js=True)
        sleep.assert_called_once()

    def test_rejection_remains_explicit(self):
        page = Mock()
        page.eles.return_value = [Mock()]
        with self.assertRaisesRegex(CollectionError, "未接受邮编 36003"):
            confirm_delivery(page, "36003")

    @patch("amazon_competitor.scraping.collection.check_verification")
    @patch("amazon_competitor.scraping.collection.open_page")
    def test_confirm_click_alone_does_not_prove_zip(self, open_page, check):
        page = Mock()
        page.ele.return_value.text = "New York 10001"
        page.eles.side_effect = [[], [Mock()]]
        page.wait.ele_displayed.side_effect = [True, False]
        with self.assertRaisesRegex(CollectionError, "未确认配送邮编 36003"):
            apply_delivery_zip(page, "36003")
        self.assertEqual(open_page.call_count, 2)

    @patch("amazon_competitor.scraping.collection.sleep")
    @patch("amazon_competitor.scraping.collection.apply_delivery_zip")
    def test_delivery_retry_is_bounded_and_reports_recovery(self, apply, sleep):
        page, progress, capture = Mock(), Mock(), Mock()
        apply.side_effect = [NoRectError(), None]
        prepare_delivery(page, "36003", None, progress, capture, 3)
        capture.assert_called_once_with(page, "delivery")
        self.assertIn("1/3", progress.call_args_list[0].args[0])
        apply.reset_mock()
        sleep.reset_mock()
        apply.side_effect = CollectionError("页面未就绪")
        with self.assertRaises(CollectionError):
            prepare_delivery(page, "36003", None, progress, capture, 3)
        self.assertEqual(apply.call_count, 4)
        self.assertEqual(sleep.call_args_list, [call(1), call(2), call(4)])

    @patch("amazon_competitor.scraping.collection.apply_delivery_zip")
    def test_no_retry_on_rejection_or_challenge(self, apply):
        for reason in [CollectionStopped("验证"), PostalRejected("邮编无效")]:
            apply.reset_mock()
            apply.side_effect = reason
            with self.assertRaises(type(reason)):
                prepare_delivery(Mock(), "36003", None, Mock(), Mock(), 3)
            apply.assert_called_once()

    def test_screenshot_is_local_and_optional(self):
        with TemporaryDirectory() as folder:
            page = Mock()
            capture = ResearchScreenshots(Path(folder), Mock())
            page.url = "https://www.amazon.com/ap/signin"
            capture(page, "delivery")
            page.get_screenshot.assert_not_called()
            page.url = "https://www.amazon.com/s"
            page.get_screenshot.return_value = b"\x89PNGdata"
            capture(page, "delivery")
            self.assertEqual((Path(folder) / capture.names[0]).read_bytes(), b"\x89PNGdata")
            page.get_screenshot.side_effect = RuntimeError()
            capture(page, "delivery")
            self.assertEqual(len(capture.names), 1)

    @patch("amazon_competitor.scraping.collection.sleep")
    @patch("amazon_competitor.scraping.collection.collect_candidates")
    def test_empty_search_reloads_once_and_flags_failure(self, candidates, sleep):
        capture = Mock()
        report = collect_report(Mock(), "desk", 1, retries=3, capture=capture)
        self.assertEqual(candidates.call_count, 2)
        self.assertEqual(capture.call_count, 2)
        self.assertIn("未找到商品", report["search_error"])
        sleep.assert_called_once_with(1)
