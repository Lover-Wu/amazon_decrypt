"""Search Amazon US and collect public product details by ASIN."""

from datetime import datetime, timezone
import os
from pathlib import Path
import re
from shutil import which
from urllib.parse import urlencode, urljoin, urlsplit

from DrissionPage import ChromiumOptions, ChromiumPage
from DrissionPage.errors import PageDisconnectedError

from ..model.assistance import supplement_details
from ..model.client import ModelError
from .detail import AmazonDetailCrawler


AMAZON_US = "https://www.amazon.com"
AMAZON_LANGUAGE = "en_US"
PRODUCT_LIMIT = 10
RESULT_CARDS = (
    "css:div[data-component-type='s-search-result'][data-asin], "
    "div.s-result-item[data-asin], div[role='listitem'][data-asin]"
)


class CollectionError(RuntimeError):
    pass


class CollectionStopped(CollectionError):
    pass


def open_page(page, url):
    loaded = page.get(url, timeout=25, retry=0)
    current_url = urlsplit(page.url)
    title = (page.title or "").lower()
    if ("robot check" in title or "amazon captcha" in title
            or current_url.path.startswith(("/ap/signin", "/errors/validateCaptcha"))
            or page.ele("css:#captchacharacters, form[action*='validateCaptcha']", timeout=0)):
        raise CollectionStopped("Amazon 显示了验证或登录页面，采集已停止")
    if not loaded or current_url.hostname not in {"www.amazon.com", "amazon.com"}:
        raise CollectionError("无法打开 Amazon 美国站页面")


def collect_candidates(page, keyword, max_pages, report):
    query = urlencode({"k": keyword, "language": AMAZON_LANGUAGE})
    url = f"{AMAZON_US}/s?{query}"
    visited_pages = set()
    seen_asins = set()
    for _ in range(max_pages):
        open_page(page, url)
        visited_pages.add(url)
        cards = page.eles(RESULT_CARDS, timeout=5)
        if not cards and not page.ele("css:.s-no-results, [data-component-type='s-no-results']", timeout=0):
            raise CollectionError("搜索页未识别到商品卡片或无结果提示")
        for card in cards:
            asin = (card.attr("data-asin") or "").strip().upper()
            if not re.fullmatch(r"[A-Z0-9]{10}", asin) or asin in seen_asins:
                continue
            seen_asins.add(asin)
            heading = card.ele("css:h2", timeout=0)
            report["products"].append({
                "rank": len(report["products"]) + 1,
                "asin": asin,
                "url": f"{AMAZON_US}/dp/{asin}",
                "search_title": heading.text.strip() if heading else None,
                "title": None,
                "price": None,
                "bullet_points": [],
                "product_details": {},
                "status": "skipped",
                "reason": None,
            })
            if len(report["products"]) == PRODUCT_LIMIT:
                return
        next_page = page.ele("css:a.s-pagination-next:not(.s-pagination-disabled)", timeout=0)
        if not next_page or not next_page.attr("href"):
            break
        url = urljoin(page.url, next_page.attr("href"))
        next_url = urlsplit(url)
        if (url in visited_pages or next_url.scheme != "https"
                or next_url.netloc not in {"www.amazon.com", "amazon.com"} or next_url.path != "/s"):
            break


def collect_report(page, keyword, max_pages, extraction_model=None):
    report = {
        "keyword": keyword,
        "marketplace": "Amazon US",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "requested_count": PRODUCT_LIMIT,
        "search_error": None,
        "detail_stop": None,
        "products": [],
    }
    try:
        collect_candidates(page, keyword, max_pages, report)
    except (CollectionError, PageDisconnectedError) as exc:
        report["search_error"] = (
            "浏览器连接断开，采集已停止" if isinstance(exc, PageDisconnectedError) else str(exc)
        )
        if isinstance(exc, (CollectionStopped, PageDisconnectedError)):
            for product in report["products"]:
                product["reason"] = report["search_error"]
            return report

    crawler = AmazonDetailCrawler(page=page)
    for product in report["products"]:
        if report["detail_stop"]:
            product["reason"] = report["detail_stop"]
            continue
        print(f"[{product['rank']}/{len(report['products'])}] {product['asin']}", flush=True)
        try:
            open_page(page, f"{product['url']}?language={AMAZON_LANGUAGE}")
            asin = re.search(r"/(?:dp|gp/product)/([A-Z0-9]{10})(?:/|$)", urlsplit(page.url).path)
            if not asin or asin[1] != product["asin"]:
                raise CollectionError("详情页跳转到了其他商品或页面")
            title = page.ele("css:#productTitle", timeout=5)
            if not title or not title.text.strip():
                raise CollectionError("详情页缺少商品标题")
            product["title"] = title.text.strip()
            crawler.extract_current_details(product)
            if extraction_model and not report.get("ai_extraction_error"):
                try:
                    supplement_details(extraction_model, page, product)
                except ModelError as exc:
                    report["ai_extraction_error"] = str(exc)
            if product["bullet_points"]:
                product["status"] = "collected"
            else:
                product.update(status="partial", reason="详情页缺少五点描述")
        except (CollectionError, PageDisconnectedError) as exc:
            reason = "浏览器连接断开，采集已停止" if isinstance(exc, PageDisconnectedError) else str(exc)
            product.update(status="failed", reason=reason)
            if isinstance(exc, (CollectionStopped, PageDisconnectedError)):
                report["detail_stop"] = reason
    return report


def default_chrome_path():
    if os.name == "nt":
        for directory in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            root = os.environ.get(directory)
            if root:
                path = Path(root) / "Google" / "Chrome" / "Application" / "chrome.exe"
                if path.is_file():
                    return str(path)
    else:
        app = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
        if app.is_file():
            return str(app)
    return which("google-chrome") or which("google-chrome-stable") or which("chrome") or "chrome"


def collect_with_browser(keyword, max_pages, extraction_model=None, *, browser_path=None, headed=False):
    options = ChromiumOptions(read_file=False).auto_port().headless(not headed)
    options.set_pref("intl.accept_languages", "en-US,en")
    options.set_browser_path(str(browser_path.resolve()) if browser_path else default_chrome_path())
    page = ChromiumPage(options)
    try:
        return collect_report(page, keyword, max_pages, extraction_model)
    finally:
        try:
            page.quit(del_data=True)
        except PageDisconnectedError:
            pass
