"""Search Amazon US and collect public product details by ASIN."""

from datetime import datetime, timezone
import os
from pathlib import Path
import re
from shutil import which
from socket import socket
from time import monotonic, sleep
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

from DrissionPage import ChromiumOptions, ChromiumPage
from DrissionPage.errors import ElementLostError, NoRectError, PageDisconnectedError

from ..model.assistance import supplement_details
from ..model.client import ModelError
from .detail import AmazonDetailCrawler, DISPLAY_PRICE, REVIEW_COUNT, STAR_RATING, amazon_image


AMAZON_US = "https://www.amazon.com"
AMAZON_LANGUAGE = "en_US"
PRODUCT_LIMIT = 10
RESULT_CARDS = (
    "css:div[data-component-type='s-search-result'][data-asin], "
    "div.s-result-item[data-asin], div[role='listitem'][data-asin]"
)
DELIVERY_LINK = "css:#nav-global-location-popover-link, #nav-global-location-popover-link-desktop"
DELIVERY_FIELD = "css:#GLUXZipUpdateInput"
DELIVERY_CONFIRM = (
    "xpath://*[@id='GLUXHiddenSuccessFooter']//*[@id='GLUXConfirmClose'] | "
    "//*[@role='dialog']//button[@name='glowDoneButton' or normalize-space(.)='Done' or normalize-space(.)='Continue']"
)


class ResearchPaused(Exception):
    pass


class CollectionError(RuntimeError):
    pass


class PostalRejected(CollectionError):
    pass


class CollectionStopped(CollectionError):
    pass


def verification_required(page):
    current = urlsplit(page.url)
    if current.hostname not in {"www.amazon.com", "amazon.com"}:
        raise CollectionStopped("页面已离开 Amazon 美国站，采集已停止")
    if current.path.startswith("/ap/"):
        raise CollectionStopped("Amazon 要求登录，采集已停止")
    title = (page.title or "").lower()
    return bool("robot check" in title or "amazon captcha" in title
                or current.path.startswith("/errors/validateCaptcha")
                or page.ele("css:#captchacharacters, form[action*='validateCaptcha']", timeout=0)
                or page.ele("xpath://*[normalize-space(.)='Check the box to continue.' or "
                            "normalize-space(.)='I am human']", timeout=0))


class ManualVerification:
    """Keep the same tab and call stack while the user handles Amazon's challenge."""

    def __init__(self, progress, minimize, timeout=300):
        self.progress = progress
        self.minimize = minimize
        self.timeout = timeout

    def wait(self, page, target):
        try:
            page.set.window.normal()
            page.browser.activate_tab(page.tab_id)
        except RuntimeError:
            # Desktop focus policies can prevent foreground activation.
            pass
        self.progress("等待手动验证 · 请在调研 Chrome 窗口完成验证，保留原标签页，5 分钟内将自动继续")
        deadline = monotonic() + self.timeout
        ready = 0
        while monotonic() < deadline:
            sleep(1)
            try:
                if verification_required(page) or not page.ele(
                        "css:#productTitle, #nav-search, #nav-main, #search, #glow-ingress-line2", timeout=0):
                    ready = 0
                    continue
                ready += 1
                if ready < 2:
                    continue
            except ElementLostError:
                ready = 0
                continue
            # A successful challenge may lead back to the homepage.
            actual, expected = urlsplit(page.url), urlsplit(target or page.url)
            expected_asin = re.search(r"/(?:dp|gp/product)/([A-Z0-9]{10})", expected.path)
            if target and actual.path != expected.path and not (expected_asin and expected_asin[1] in actual.path):
                loaded = page.get(target, timeout=25, retry=0)
                if verification_required(page):
                    ready = 0
                    continue
                if not loaded:
                    raise CollectionStopped("验证后未能恢复原页面，采集已停止")
            if self.minimize:
                try:
                    page.set.window.mini()
                except RuntimeError:
                    pass
            self.progress("手动验证已完成，正在恢复当前页面")
            return
        raise CollectionStopped("等待手动验证超时，采集已停止，已采集的商品会保留")


def check_verification(page, manual=None, target=None):
    if not verification_required(page):
        return False
    if manual is None:
        raise CollectionStopped("Amazon 显示了验证页面，采集已停止")
    manual.wait(page, target)
    return True


def open_page(page, url, manual=None):
    loaded = page.get(url, timeout=25, retry=0)
    resumed = check_verification(page, manual, url)
    if not loaded and not resumed:
        raise CollectionError("无法打开 Amazon 美国站页面")
    return resumed


def delivery_matches(page, postal_code):
    location = page.ele("css:#glow-ingress-line2, #glow-ingress-line2-desktop", timeout=3)
    return bool(location and re.search(rf"\b{postal_code}\b", location.text))


def confirm_delivery(page, postal_code):
    # Amazon can replace the dialog or reload the page immediately after Apply.
    deadline = monotonic() + 8
    while monotonic() < deadline:
        try:
            for error in page.eles("css:#GLUXZipError, #GLUXZipServerError", timeout=0):
                if error.states.is_displayed and error.states.has_rect:
                    raise PostalRejected(f"Amazon 未接受邮编 {postal_code}")
            for button in page.eles(DELIVERY_CONFIRM, timeout=0):
                if button.states.is_displayed and button.states.has_rect and button.states.is_enabled:
                    # Avoid measuring screen coordinates during the closing animation.
                    button.click(by_js=True)
                    return
            if delivery_matches(page, postal_code):
                return
        except (ElementLostError, NoRectError):
            pass
        sleep(0.2)


def apply_delivery_zip(page, postal_code, *, initial_url=None, progress=None, manual=None):
    landing = initial_url or f"{AMAZON_US}/?language={AMAZON_LANGUAGE}"
    open_page(page, landing, manual)
    if delivery_matches(page, postal_code):
        if progress:
            progress(f"已沿用配送邮编 {postal_code}，无需打开弹窗")
        return
    if progress:
        progress(f"正在打开配送弹窗，设置邮编 {postal_code}")
    link = page.ele(DELIVERY_LINK, timeout=5)
    if not link and manual and check_verification(page, manual, landing):
        if delivery_matches(page, postal_code):
            return
        link = page.ele(DELIVERY_LINK, timeout=5)
    if not link:
        raise CollectionError("未找到 Amazon 的配送地址设置")
    link.click(by_js=None)
    if not page.wait.ele_displayed(DELIVERY_FIELD, timeout=12):
        if manual and check_verification(page, manual, landing) and delivery_matches(page, postal_code):
            return
        raise CollectionError("Amazon 配送弹窗未提供美国邮编输入框")
    field = page.ele(DELIVERY_FIELD, timeout=0)
    apply = page.ele("css:#GLUXZipUpdate input, #GLUXZipUpdate button", timeout=5)
    if not field or not apply:
        raise CollectionError("Amazon 配送弹窗未提供完整的邮编表单")
    field.input(postal_code, clear=True)
    apply.click(by_js=None)
    if progress:
        progress(f"正在等待 Amazon 确认邮编 {postal_code}")
    confirm_delivery(page, postal_code)
    header = (
        "xpath://*[@id='glow-ingress-line2' or @id='glow-ingress-line2-desktop']"
        f"[contains(normalize-space(.), '{postal_code}')]"
    )
    if not page.wait.ele_displayed(header, timeout=10):
        open_page(page, landing, manual)
    check_verification(page, manual, landing)
    if not delivery_matches(page, postal_code):
        raise CollectionError(f"Amazon 未确认配送邮编 {postal_code}")


def search_url(keyword, merchant=None):
    if merchant:
        return AMAZON_US + "/s?" + urlencode({"me": merchant, **({"k": keyword} if keyword else {})})
    return f"{AMAZON_US}/s?{urlencode({'k': keyword})}"


def read_search_card(card):
    price = card.ele("css:.a-price:not(.a-text-price) .a-offscreen", timeout=0)
    stars = card.ele("css:[aria-label*='out of 5 stars'], .a-icon-alt", timeout=0)
    count = card.ele("css:a[aria-label*='ratings'], a[aria-label*='reviews']", timeout=0)
    feature = card.ele("css:.title-differentiators", timeout=0)
    price_text = re.sub(r"\s+", "", price.raw_text or price.text) if price else ""
    star_match = STAR_RATING.search(stars.attr("aria-label") or stars.text) if stars else None
    count_match = REVIEW_COUNT.search(count.attr("aria-label") or count.text) if count else None
    fields = {}
    image = amazon_image(card.ele("css:img.s-image", timeout=0))
    if image:
        fields["image"] = image
    if DISPLAY_PRICE.fullmatch(price_text):
        fields["price"] = price_text
    if star_match and 0 <= float(star_match[1]) <= 5:
        fields["rating"] = float(star_match[1])
    if count_match:
        key = "rating_count" if count_match[2].lower().startswith("rating") else "review_count"
        fields[key] = int(count_match[1].replace(",", ""))
    if feature and feature.text.strip():
        fields["feature"] = feature.text.strip()
    return fields


def keep_search_evidence(product):
    listing = product.get("search_listing")
    if not listing:
        return
    if not product["price"] and "price" in listing and product.get("price_note") != "当前配送地址不可送达":
        product["price"] = listing["price"]
        product["price_source"] = "搜索结果报价"
    for field in ("rating", "rating_count", "review_count"):
        if product[field] is None and field in listing:
            product[field] = listing[field]
    if "feature" in listing:
        product["product_details"]["搜索结果卡片"] = {"主要卖点": listing["feature"]}
    if product["status"] != "collected" and product["search_title"]:
        product["status"] = "partial"


def collect_candidates(page, keyword, max_pages, report, *, first_page_ready=False, product_limit=PRODUCT_LIMIT, manual=None):
    merchant = report.get("merchant")
    url = search_url(keyword, merchant)
    if first_page_ready:
        url = page.url
    visited_pages = set()
    seen_asins = set()
    for index in range(max_pages):
        if index or not first_page_ready:
            open_page(page, url, manual)
        visited_pages.add(url)
        if merchant and parse_qs(urlsplit(page.url).query).get("me") != [merchant]:
            raise CollectionError("店铺筛选条件已丢失，已停止采集")
        if urlsplit(page.url).path != "/s":
            raise CollectionError("Amazon 搜索已跳转到其他页面")
        if report.get("delivery") and not delivery_matches(page, report["delivery"]["postal_code"]):
            raise CollectionError("搜索结果页未确认所选配送邮编")
        cards = page.eles(RESULT_CARDS, timeout=10)
        if not cards and check_verification(page, manual, url):
            if report.get("delivery") and not delivery_matches(page, report["delivery"]["postal_code"]):
                raise CollectionError("验证后搜索页未确认所选配送邮编")
            cards = page.eles(RESULT_CARDS, timeout=10)
        if not cards and not page.ele("css:.s-no-results, [data-component-type='s-no-results']", timeout=0):
            raise CollectionError("搜索页未识别到商品卡片或无结果提示")
        for card in cards:
            asin = (card.attr("data-asin") or "").strip().upper()
            if not re.fullmatch(r"[A-Z0-9]{10}", asin) or asin in seen_asins:
                continue
            heading = (card.ele("css:a[href*='/dp/'] h2, h2 a[href*='/dp/']", timeout=0)
                       or card.ele("css:h2", timeout=0))
            if not heading or not heading.text.strip():
                continue
            seen_asins.add(asin)
            record = product_record(asin, len(report["products"]) + 1, heading.text.strip())
            link = card.ele("xpath:.//a[.//h2 and contains(@href, '/dp/')]", timeout=0)
            if link:
                product_url = urlsplit(urljoin(page.url, link.attr("href") or ""))
                product_path = re.match(rf"(.*/dp/{asin})(?:/|$)", product_url.path)
                if product_url.scheme == "https" and product_url.netloc in {"www.amazon.com", "amazon.com"} and product_path:
                    record["url"] = f"{AMAZON_US}{product_path[1]}"
            listing = read_search_card(card)
            if listing:
                record["search_listing"] = listing
                if listing.get("image"):
                    record["images"] = [listing["image"]]
            report["products"].append(record)
            if len(report["products"]) == product_limit:
                return
        next_page = page.ele("css:a.s-pagination-next:not(.s-pagination-disabled)", timeout=0)
        if not next_page or not next_page.attr("href"):
            break
        url = urljoin(page.url, next_page.attr("href"))
        next_url = urlsplit(url)
        if (url in visited_pages or next_url.scheme != "https"
                or next_url.netloc not in {"www.amazon.com", "amazon.com"} or next_url.path != "/s"):
            break


def product_record(asin, rank=1, search_title=None):
    return {
        "rank": rank, "asin": asin, "url": f"{AMAZON_US}/dp/{asin}",
        "search_title": search_title, "title": None, "price": None,
        "rating": None, "rating_count": None, "review_count": None, "feedback_count": None, "sales_ranks": [],
        "bullet_points": [], "product_details": {}, "status": "skipped", "reason": None,
    }


def prepare_delivery(page, postal_code, landing, progress, capture, retries, manual=None):
    options = {"initial_url": landing} if landing else {}
    if manual:
        options["manual"] = manual
    if progress:
        options["progress"] = progress
    for attempt in range(retries + 1):
        try:
            apply_delivery_zip(page, postal_code, **options)
            if progress:
                progress(f"配送邮编 {postal_code} 已确认")
            return
        except (PostalRejected, CollectionStopped, PageDisconnectedError):
            raise
        except (CollectionError, NoRectError, ElementLostError) as exc:
            if attempt == retries:
                raise
            if capture:
                capture(page, "delivery")
            if progress:
                reason = str(exc) if isinstance(exc, CollectionError) else "配送弹窗已变化"
                progress(f"{reason}，正在重新检查邮编 · 重试 {attempt + 1}/{retries}")
            sleep(2 ** attempt)


def collect_report(page, keyword, max_pages, extraction_model=None, *, asin=None, postal_code=None,
                   product_limit=PRODUCT_LIMIT, progress=None, capture=None, retries=0, manual=None,
                   asins=None, candidates=None, processed=0, checkpoint=None, merchant=None):
    first_search_with_zip = bool(postal_code and not asin and not asins and not candidates)
    report = {
        "keyword": keyword,
        "marketplace": "Amazon US",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "requested_count": len(asins) if asins else 1 if asin else product_limit,
        "search_error": None,
        "detail_stop": None,
        "products": [],
    }
    if postal_code:
        if progress:
            progress(f"正在确认 Amazon 配送邮编 {postal_code}")
        report["delivery"] = {"postal_code": postal_code, "confirmed": False}
        if merchant:
            report["merchant"] = merchant
        try:
            landing = search_url(keyword, merchant) if first_search_with_zip else None
            if manual and (asins or candidates or asin):
                landing = candidates[processed]["url"] if candidates and processed < len(candidates) else (
                    f"{AMAZON_US}/dp/{asins[0] if asins else asin}" if asins or asin else None)
                if landing:
                    landing += "?language=en_US"
            prepare_delivery(page, postal_code, landing, progress, capture, retries, manual)
        except (CollectionError, ElementLostError, NoRectError, PageDisconnectedError) as exc:
            reason = "浏览器连接断开" if isinstance(exc, PageDisconnectedError) else str(exc)
            if isinstance(exc, (ElementLostError, NoRectError)):
                reason = "配送弹窗已变化，无法确认邮编，请重新调研"
            if capture:
                capture(page, "delivery")
            report["search_error"] = f"未能设置配送邮编 {postal_code}：{reason}"
            return report
        report["delivery"]["confirmed"] = True
    try:
        if candidates:
            report["products"] = candidates
        elif asins:
            report["products"] = [product_record(code, i) for i, code in enumerate(asins, 1)]
        elif asin:
            report["products"].append(product_record(asin))
        else:
            if progress:
                progress(f"正在读取 Amazon 搜索结果 · {keyword}")
            for attempt in range(2 if retries else 1):
                try:
                    collect_candidates(page, keyword, max_pages, report,
                                       first_page_ready=first_search_with_zip and not attempt,
                                       product_limit=product_limit, manual=manual)
                except CollectionStopped:
                    raise
                except (CollectionError, ElementLostError, NoRectError) as exc:
                    if attempt or not retries or report["products"]:
                        if isinstance(exc, CollectionError):
                            raise
                        raise CollectionError("搜索页面发生变化，无法读取商品") from exc
                else:
                    if report["products"] or not retries:
                        break
                    if attempt:
                        raise CollectionError("重新加载后仍未找到商品，请检查关键词和配送地址")
                if capture:
                    capture(page, "search")
                if progress:
                    progress("未读取到商品，正在重新加载搜索页 · 重试 1/1")
                sleep(1)
    except (CollectionError, PageDisconnectedError) as exc:
        if capture:
            capture(page, "search")
        report["search_error"] = (
            "浏览器连接断开，采集已停止" if isinstance(exc, PageDisconnectedError) else str(exc)
        )
        if isinstance(exc, (CollectionStopped, PageDisconnectedError)):
            for product in report["products"]:
                product["reason"] = report["search_error"]
                keep_search_evidence(product)
            return report

    crawler = AmazonDetailCrawler(page=page)
    if checkpoint:
        checkpoint(report["products"], processed)
    for position, product in enumerate(report["products"][processed:], processed):
        if report["detail_stop"]:
            product["reason"] = report["detail_stop"]
            keep_search_evidence(product)
            continue
        print(f"[{product['rank']}/{len(report['products'])}] {product['asin']}", flush=True)
        if progress:
            progress(f"正在读取第 {product['rank']} / {len(report['products'])} 件商品 · {product['asin']}")
        try:
            detail_url = product["url"] if first_search_with_zip and not manual else f"{product['url']}?language={AMAZON_LANGUAGE}"
            if manual and postal_code and position == processed and landing == detail_url and page.url == detail_url:
                resumed = False
            else:
                resumed = open_page(page, detail_url, manual)
            title = page.ele("css:#productTitle", timeout=5)
            if not title and manual and check_verification(page, manual, detail_url):
                resumed = True
                title = page.ele("css:#productTitle", timeout=5)
            asin = re.search(r"/(?:dp|gp/product)/([A-Z0-9]{10})(?:/|$)", urlsplit(page.url).path)
            active = page.ele("css:input#ASIN", timeout=0)
            active_asin = (active.attr("value") or "").strip().upper() if active else ""
            if (not asin or asin[1] != product["asin"]
                    or (active_asin and active_asin != product["asin"])):
                raise CollectionError("详情页跳转到了其他商品或页面")
            if postal_code and (first_search_with_zip or resumed or manual) and not delivery_matches(page, postal_code):
                raise CollectionError("详情页未确认所选配送邮编")
            if not title or not title.text.strip():
                raise CollectionError("详情页缺少商品标题")
            product["title"] = title.text.strip()
            crawler.extract_current_details(product)
            if manual:
                link = page.ele("css:#sellerProfileTriggerId", timeout=0)
                href = link.attr("href") if link else None
                if isinstance(href, str):
                    code = parse_qs(urlsplit(href).query).get("seller", [""])[0]
                    if re.fullmatch(r"[A-Z0-9]{8,20}", code):
                        product["seller_id"] = code
                if merchant:
                    product["store_source"] = merchant
            if postal_code and manual:
                from ..reviews import read_reviews
                product["public_reviews"] = read_reviews(page)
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
            if capture:
                capture(page, "detail")
            product.update(status="failed", reason=reason)
            if isinstance(exc, (CollectionStopped, PageDisconnectedError)):
                report["detail_stop"] = reason
        keep_search_evidence(product)
        if checkpoint and not report["detail_stop"]:
            product["observed"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            checkpoint(report["products"], position + 1)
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


def collect_with_browser(keyword, max_pages, extraction_model=None, *, browser_path=None, headed=False, asin=None,
                         postal_code=None, product_limit=PRODUCT_LIMIT, progress=None,
                         profile=None, capture=None, retries=0, interactive=False, asins=None, candidates=None, processed=0, checkpoint=None, merchant=None):
    minimize = interactive and not headed
    options = ChromiumOptions(read_file=False).headless(not (headed or interactive))
    if minimize:
        options.set_argument("--start-minimized")
    if profile is None:
        options.auto_port()
    else:
        profile.mkdir(parents=True, exist_ok=True)
        with socket() as port:
            port.bind(("127.0.0.1", 0))
            options.set_local_port(port.getsockname()[1])
        options.set_user_data_path(str(profile.resolve()))
        if progress:
            progress("正在打开调研专用浏览器，检查上次配送设置")
    options.set_pref("intl.accept_languages", "en-US,en")
    options.set_browser_path(str(browser_path.resolve()) if browser_path else default_chrome_path())
    page = ChromiumPage(options)
    try:
        manual = ManualVerification(progress or print, minimize) if interactive else None
        if minimize:
            try:
                page.set.window.mini()
            except RuntimeError:
                pass
        return collect_report(page, keyword, max_pages, extraction_model, asin=asin, postal_code=postal_code,
                              product_limit=product_limit, progress=progress, capture=capture, retries=retries, manual=manual,
                              asins=asins, candidates=candidates, processed=processed, checkpoint=checkpoint, merchant=merchant)
    except ResearchPaused:
        raise
    except Exception:
        if capture:
            capture(page, "browser")
        raise
    finally:
        try:
            page.quit(del_data=profile is None)
        except PageDisconnectedError:
            pass
