import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from DrissionPage._elements.session_element import make_session_ele

from amazon_competitor.analysis.selling_points import analyze_selling_points
from amazon_competitor.cli import main
from amazon_competitor.reporting import render_selling_points
from amazon_competitor.scraping.collection import AMAZON_US, collect_report


def search_page(asins, next_page=""):
    cards = [
        f'<div data-component-type="s-search-result" data-asin="{asin}"><h2>Search title</h2></div>'
        for asin in asins
    ]
    return "<html>" + "".join(cards) + next_page + "</html>"


def detail_page(bullet):
    return f"""<html><span id="productTitle">Wood Desk Wood Desk Compact</span>
    <div id="feature-bullets"><ul><li>{bullet}</li></ul></div>
    <span class="a-price"><span class="a-offscreen">$39.99</span></span>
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
    def test_cli_collects_first_ten_unique_asins_and_writes_both_outputs(self):
        asins = [f"B{number:09d}" for number in range(13)]
        search_url = f"{AMAZON_US}/s?k=wood+desk&language=en_US"
        pages = {
            search_url: search_page(
                [asins[0], asins[1], asins[0], "bad", *asins[2:6]],
                '<a class="s-pagination-next" href="/s?k=wood+desk&amp;language=en_US&amp;page=2">Next</a>',
            ),
            f"{search_url}&page=2": search_page([asins[5], *asins[6:]]),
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
        self.assertEqual(page.visits, [search_url, f"{search_url}&page=2"] +
                         [f"{AMAZON_US}/dp/{asin}?language=en_US" for asin in asins[:10]])
        rows = data["products"]
        self.assertEqual([row["asin"] for row in rows], asins[:10])
        self.assertEqual([row["status"] for row in rows[:3]], ["collected", "partial", "failed"])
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
            f"{AMAZON_US}/s?k=desk&language=en_US": search_page(asins),
            f"{AMAZON_US}/dp/{asins[0]}?language=en_US": '<html><input id="captchacharacters"></html>',
        })

        report = collect_report(page, "desk", max_pages=1)

        self.assertEqual([row["status"] for row in report["products"]], ["failed", "skipped"])
        self.assertIn("验证", report["detail_stop"])
        self.assertEqual(len(page.visits), 2)

    def test_unrecognized_search_page_is_reported(self):
        page = FixturePage({
            f"{AMAZON_US}/s?k=desk&language=en_US": "<html><h1>Service unavailable</h1></html>",
        })
        report = collect_report(page, "desk", max_pages=1)
        self.assertTrue(report["search_error"])
        self.assertEqual(report["products"], [])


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
