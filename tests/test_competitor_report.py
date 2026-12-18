import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from DrissionPage._elements.session_element import make_session_ele

from amazon_competitor.analysis.selling_points import analyze_selling_points
from amazon_competitor.cli import main
from amazon_competitor.reporting import render_selling_points
from amazon_competitor.scraping.collection import AMAZON_US, CollectionError, ManualVerification, collect_report, search_url
from amazon_competitor.web import parse_postal_code


def search_page(asins, next_page=""):
    cards = [
        f'<div data-component-type="s-search-result" data-asin="{asin}"><h2>Search title</h2></div>'
        for asin in asins
    ]
    return "<html>" + "".join(cards) + next_page + "</html>"


def detail_page(bullet):
    return f"""<html><span id="productTitle">Wood Desk Wood Desk Compact</span>
    <div id="feature-bullets"><ul><li>{bullet}</li></ul></div>
    <div id="corePrice_feature_div"><span class="a-price"><span class="a-offscreen">$39.99</span></span></div>
    <div id="productDetails_expanderTables_depthLeftSections">
      <div class="a-expander-container"><span class="a-expander-prompt">Features</span>
        <table class="prodDetTable"><tr><th>Material</th><td>Wood</td></tr></table>
      </div>
    </div></html>"""


class FixturePage:
    def __init__(self, pages):
        self.pages = pages
        self.visits = []
        self.closed = False
        self.title = ""

    def get(self, url, **kwargs):
        self.visits.append(url)
        self.url = url
        self.document = make_session_ele(self.pages[url])
        return True

    def ele(self, selector, **kwargs):
        return self.document.ele(selector)

    def eles(self, selector, **kwargs):
        return self.document.eles(selector)

    def quit(self, **kwargs):
        self.closed = True


class CompetitorReportTest(unittest.TestCase):
    def test_showcase_keeps_product_images_and_structured_facts(self):
        asin = "B000000001"
        url = f"{AMAZON_US}/dp/{asin}?language=en_US"
        html = detail_page("Desk").replace("</html>", """
            <img id="landingImage" data-old-hires="https://m.media-amazon.com/images/I/A.jpg">
            <div id="altImages"><div class="imageThumbnail">
              <img src="https://m.media-amazon.com/images/I/A._AC_US40_.jpg">
              <img src="https://m.media-amazon.com/images/I/B._AC_US40_.jpg">
              <img src="https://invalid.example/images/I/C.jpg">
            </div></div>
            <div id="productOverview_feature_div"><table><tr><td>Brand</td><td>Desk Maker</td></tr></table></div>
            <div id="productDescription">Height adjustable</div>
            <div id="sellerProfileTriggerId">Desk Shop</div></html>""")
        product, = collect_report(FixturePage({url: html}), asin, 1, asin=asin)["products"]
        self.assertEqual(product["images"], ["https://m.media-amazon.com/images/I/A.jpg",
                                            "https://m.media-amazon.com/images/I/B.jpg"])
        self.assertEqual(product["description"], "Height adjustable")
        self.assertEqual(product["product_details"]["商品概览"], {"Brand": "Desk Maker", "卖家": "Desk Shop"})

    def test_search_card_uses_product_heading_and_photo_when_detail_is_missing(self):
        asin = "B000000001"
        html = f"""<html><div class="s-result-item" data-asin="{asin}">
            <h2>Store</h2><a href="/dp/{asin}"><h2>Desk 48</h2></a>
            <img class="s-image" src="https://m.media-amazon.com/images/I/desk.jpg"></div></html>"""
        page = FixturePage({search_url("desk"): html, f"{AMAZON_US}/dp/{asin}?language=en_US": "<html></html>"})
        product, = collect_report(page, "desk", 1)["products"]
        self.assertEqual(product["search_title"], "Desk 48")
        self.assertEqual(product["images"], ["https://m.media-amazon.com/images/I/desk.jpg"])

    def test_checkbox_verification_stops_search_without_retry(self):
        url = search_url("standing desk")
        page = FixturePage({url: "<html><b>Check the box to continue.</b><label>I am human</label></html>"})
        report = collect_report(page, "standing desk", 1, retries=3)
        self.assertIn("验证", report["search_error"])
        self.assertEqual(page.visits, [url])

    def test_cli_collects_first_ten_unique_asins_and_writes_both_outputs(self):
        asins = [f"B{number:09d}" for number in range(13)]
        first_url = search_url("wood desk")
        pages = {
            first_url: search_page(
                [asins[0], asins[1], asins[0], "bad", *asins[2:6]],
                '<a class="s-pagination-next" href="/s?k=wood+desk&amp;page=2">Next</a>',
            ),
            f"{first_url}&page=2": search_page([asins[5], *asins[6:]]),
        }
        pages.update({f"{AMAZON_US}/dp/{asin}?language=en_US": detail_page("Easy to assemble &amp; built to last.")
                      for asin in asins[:10]})
        pages[f"{AMAZON_US}/dp/{asins[0]}?language=en_US"] = detail_page("Tool-free")
        pages[f"{AMAZON_US}/dp/{asins[1]}?language=en_US"] = detail_page("")
        pages[f"{AMAZON_US}/dp/{asins[2]}?language=en_US"] = "<html><h1>Unavailable</h1></html>"
        page = FixturePage(pages)

        with TemporaryDirectory() as directory, patch(
            "amazon_competitor.scraping.collection.ChromiumPage", return_value=page
        ):
            result = main(["wood desk", "--output-dir", directory])
            output = next(Path(directory).glob("*.md"))
            markdown = output.read_text(encoding="utf-8")
            data = json.loads(output.with_suffix(".json").read_text(encoding="utf-8"))

        self.assertEqual(result, 0)
        self.assertTrue(page.closed)
        self.assertEqual(page.visits, [first_url, f"{first_url}&page=2"] +
                         [f"{AMAZON_US}/dp/{asin}?language=en_US" for asin in asins[:10]])
        rows = data["products"]
        self.assertEqual([row["asin"] for row in rows], asins[:10])
        self.assertEqual([row["status"] for row in rows[:3]], ["collected", "partial", "failed"])
        self.assertEqual(rows[0]["price"], "$39.99")
        self.assertEqual(rows[0]["product_details"], {"Features": {"Material": "Wood"}})
        self.assertIn("| wood desk | 9 / 9 |", markdown)
        self.assertIn("Easy to assemble &amp; built to last.", markdown)
        self.assertIn("- Tool-free", markdown)
        self.assertIn("部分采集 1，失败 1", markdown)
        self.assertIn("### 共性卖点", markdown)
        self.assertIn("- **安装简便**（7 / 9 个 ASIN）", markdown)

    def test_verification_stops_detail_collection_and_keeps_candidates(self):
        asins = ["B000000001", "B000000002"]
        page = FixturePage({
            search_url("desk"): search_page(asins),
            f"{AMAZON_US}/dp/{asins[0]}?language=en_US": '<html><input id="captchacharacters"></html>',
        })

        report = collect_report(page, "desk", max_pages=1)

        self.assertEqual([row["status"] for row in report["products"]], ["failed", "skipped"])
        self.assertIn("验证", report["detail_stop"])
        self.assertEqual(len(page.visits), 2)

    def test_manual_verification_resumes_same_item_without_repeating_previous_items(self):
        asins = ["B000000001", "B000000002", "B000000003"]
        urls = [f"{AMAZON_US}/dp/{asin}?language=en_US" for asin in asins]
        page = FixturePage({search_url("desk"): search_page(asins), urls[0]: detail_page("First"),
                            urls[1]: "<html><label>I am human</label></html>", urls[2]: detail_page("Last")})
        page.set, page.browser, page.tab_id = Mock(), Mock(), "same-tab"
        messages = []

        def user_finished(_):
            page.document = make_session_ele(detail_page("Second"))

        with patch("amazon_competitor.scraping.collection.sleep", side_effect=user_finished):
            report = collect_report(page, "desk", 1, manual=ManualVerification(messages.append, True))

        self.assertEqual(page.visits, [search_url("desk"), *urls])
        self.assertEqual([item["bullet_points"] for item in report["products"]], [["First"], ["Second"], ["Last"]])
        page.set.window.normal.assert_called_once()
        page.browser.activate_tab.assert_called_once_with("same-tab")
        page.set.window.mini.assert_called_once()
        self.assertIn("等待手动验证", messages[0])
        self.assertIn("已完成", messages[-1])

    def test_manual_verification_timeout_keeps_completed_items(self):
        asins = ["B000000001", "B000000002"]
        page = FixturePage({search_url("desk"): search_page(asins),
                            f"{AMAZON_US}/dp/{asins[0]}?language=en_US": detail_page("First"),
                            f"{AMAZON_US}/dp/{asins[1]}?language=en_US": "<html><b>I am human</b></html>"})
        page.set, page.browser, page.tab_id = Mock(), Mock(), "tab"
        report = collect_report(page, "desk", 1, manual=ManualVerification(Mock(), True, timeout=0))
        self.assertIn("超时", report["detail_stop"])
        self.assertEqual(report["products"][0]["bullet_points"], ["First"])
        self.assertEqual(len(page.visits), 3)

    def test_unrecognized_search_page_is_reported(self):
        page = FixturePage({
            search_url("desk"): "<html><h1>Service unavailable</h1></html>",
        })
        report = collect_report(page, "desk", max_pages=1)
        self.assertTrue(report["search_error"])
        self.assertEqual(report["products"], [])

    def test_postal_search_reuses_loaded_page_and_keeps_card_data_after_detail_failure(self):
        asin = "B000000001"
        query = "standing desk"
        url = search_url(query)
        card = f"""
            <span id="glow-ingress-line2">New York 10001</span>
            <div data-component-type="s-search-result" data-asin="{asin}">
              <h2>Standing desk</h2>
              <span class="title-differentiators">Three height presets</span>
              <span class="a-price"><span class="a-offscreen">$99.98</span></span>
              <button aria-label="4.5 out of 5 stars, rating details"></button>
              <a aria-label="5,108 ratings">5.1K</a>
            </div>
        """
        page = FixturePage({url: f"<html>{card}</html>", f"{AMAZON_US}/dp/{asin}": "<html></html>"})

        def load_search_page(target, postal_code, *, initial_url):
            target.get(initial_url)

        with patch("amazon_competitor.scraping.collection.apply_delivery_zip", side_effect=load_search_page) as delivery:
            report = collect_report(page, query, max_pages=1, postal_code="10001", product_limit=1)
        delivery.assert_called_once_with(page, "10001", initial_url=url)
        self.assertEqual(page.visits, [url, f"{AMAZON_US}/dp/{asin}"])
        product, = report["products"]
        self.assertEqual((product["status"], product["price"], product["rating"], product["rating_count"]),
                         ("partial", "$99.98", 4.5, 5108))
        self.assertEqual(product["price_source"], "搜索结果报价")
        self.assertEqual(product["product_details"]["搜索结果卡片"]["主要卖点"], "Three height presets")

    def test_product_price_uses_current_offer_or_reports_unavailable(self):
        asin = "B000000001"
        url = f"{AMAZON_US}/dp/{asin}?language=en_US"
        related = '<div id="recommendations"><span class="a-price"><span class="a-offscreen">$9.99</span></span></div>'
        title = '<span id="productTitle">Wood Desk</span>'
        with_offer = """
            <div id="corePriceDisplay_desktop_feature_div">
              <span class="a-price a-text-price"><span class="a-offscreen">$149.99</span></span>
              <span class="a-price priceToPay"><span class="a-offscreen">$109.99</span></span>
            </div>
        """
        unavailable = """
            <div id="buybox"><div id="availability">
              This item cannot be shipped to your selected delivery location.
            </div></div>
            <div id="corePrice_feature_div">
              <span class="a-price a-text-price"><span class="a-offscreen">$149.99</span></span>
            </div>
        """
        for body, expected_price, expected_note in (
            (with_offer, "$109.99", None),
            (unavailable, None, "当前配送地址不可送达"),
        ):
            with self.subTest(price=expected_price):
                page = FixturePage({url: f"<html>{title}{related}{body}</html>"})
                product, = collect_report(page, asin, max_pages=1, asin=asin)["products"]
                self.assertEqual(product["price"], expected_price)
                self.assertEqual(product.get("price_note"), expected_note)

    def test_delivery_postal_code_must_be_confirmed_before_collecting(self):
        asin = "B000000001"
        url = f"{AMAZON_US}/dp/{asin}?language=en_US"
        for failure in (None, CollectionError("Amazon 未确认邮编")):
            with self.subTest(failure=failure):
                page = FixturePage({url: detail_page("Compact desk.")})
                with patch("amazon_competitor.scraping.collection.apply_delivery_zip", side_effect=failure) as apply:
                    report = collect_report(page, asin, max_pages=1, asin=asin, postal_code="10001")
                apply.assert_called_once_with(page, "10001")
                self.assertEqual(report["delivery"], {"postal_code": "10001", "confirmed": failure is None})
                if failure is None:
                    self.assertEqual(page.visits, [url])
                    self.assertEqual(report["products"][0]["price"], "$39.99")
                else:
                    self.assertEqual(page.visits, [])
                    self.assertEqual(report["products"], [])
                    self.assertIn("10001", report["search_error"])

    def test_detail_rating_review_counts_and_category_ranks(self):
        asin = "B000000001"
        url = f"{AMAZON_US}/dp/{asin}?language=en_US"
        signals = """
            <span id="acrPopover" title="4.8 out of 5 stars">4.8</span>
            <span id="acrCustomerReviewText">(13,481)</span>
            <div id="reviewsMedley">
              <div data-hook="cr-filter-info-review-rating-count">13,481 global ratings | 900 global reviews</div>
            </div>
            <div id="detailBulletsWrapper_feature_div">
              <ul><li><span class="a-text-bold">Best Sellers Rank:</span>
                #1,235 in Electronics (See Top 100 in Electronics)<br>#21 in Computer Tablets
              </li></ul>
            </div>
            <div id="prodDetails"><table><tr><th>Best Sellers Rank</th><td>#21 in Computer Tablets</td></tr></table></div>
        """
        page = FixturePage({url: detail_page("Compact tablet.").replace("</html>", signals + "</html>")})
        product, = collect_report(page, asin, max_pages=1, asin=asin)["products"]
        self.assertEqual(product["rating"], 4.8)
        self.assertEqual(product["rating_count"], 13481)
        self.assertEqual(product["review_count"], 900)
        self.assertEqual(product["feedback_count"], 13481)
        self.assertEqual(product["sales_ranks"], [
            {"rank": 1235, "category": "Electronics"},
            {"rank": 21, "category": "Computer Tablets"},
        ])

    def test_web_postal_code_validation(self):
        self.assertIsNone(parse_postal_code(""))
        self.assertEqual(parse_postal_code(" 02108 "), "02108")
        for malformed in (10001, "1000", "10001-1234", "１２３４５"):
            with self.subTest(malformed=malformed), self.assertRaises(ValueError):
                parse_postal_code(malformed)


class SellingPointsTest(unittest.TestCase):
    @staticmethod
    def product(number, bullets=(), **attributes):
        asin = f"B{number:09d}"
        return {
            "asin": asin,
            "url": f"{AMAZON_US}/dp/{asin}",
            "bullet_points": list(bullets),
            "product_details": {"Features": attributes, "Item Details": attributes},
        }

    def test_merges_bullets_and_attributes_without_double_counting_asins(self):
        product = self.product(
            1,
            ["Built-in USB-A ports keep devices charged.", "Includes two AC outlets."],
            **{"Additional Features": "USB charging ports"},
        )
        products = [
            product, product,
            self.product(2, **{"Additional Features": "Power Outlets"}),
            self.product(3, ["Adjustable PEGBOARD holds your tools."]),
            self.product(4, ["Quick installation with numbered components."]),
            self.product(5),
        ]

        sample_size, themes = analyze_selling_points(products)
        self.assertEqual(sample_size, 4)
        self.assertEqual([e.asin for e in dict(themes)["内置供电与充电"]], ["B000000001", "B000000002"])
        markdown = "\n".join(render_selling_points(products))
        common, minority = markdown.split("### 少数竞品强调的卖点")
        self.assertIn("**内置供电与充电**（2 / 4 个 ASIN）", common)
        self.assertIn("[B000000002](https://www.amazon.com/dp/B000000002) · 商品属性 · Additional Features: Power Outlets", common)
        self.assertIn("**挂板收纳**（1 / 4 个 ASIN）", minority)
        self.assertIn("五点描述 · Adjustable PEGBOARD holds your tools.", minority)

    def test_matches_unfamiliar_features_and_skips_explicit_negative_claims(self):
        products = [
            self.product(1, ["Not waterproof."], **{"Additional Features": "Magnetic cable clips"}),
            self.product(2, ["Includes a magnetic cable clip on the back."],
                         **{"Storage Options": "No Storage", "Water Resistance Level": "Not Water Resistant"}),
            self.product(3, ["Works without magnetic cable clips."]),
        ]

        _, themes = analyze_selling_points(products)

        self.assertEqual([label for label, _ in themes], ["Magnetic cable clips"])
        self.assertEqual([item.asin for item in themes[0][1]], ["B000000001", "B000000002"])

    def test_no_evidence_and_singleton_are_not_common(self):
        empty = "\n".join(render_selling_points([self.product(1)]))
        self.assertIn("分析样本为 0 个", empty)
        self.assertEqual(empty.count("没有符合此分类的卖点。"), 2)
        singleton = "\n".join(render_selling_points([self.product(2, ["Includes anti-collision protection."])]))
        common, minority = singleton.split("### 少数竞品强调的卖点")
        self.assertIn("没有符合此分类的卖点。", common)
        self.assertIn("**防碰撞保护**（1 / 1 个 ASIN）", minority)
