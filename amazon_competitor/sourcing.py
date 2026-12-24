"""Public 1688 search cards, local image comparison inputs and indicative FX."""
import json
import re
from socket import socket
from time import sleep, monotonic
from urllib.parse import quote, urlsplit

import requests
from fastapi.responses import Response

from .library import dump, now

CARDS = """
return [...document.querySelectorAll('a[href*="detail.1688.com/offer/"]')].map(a=>{
 const img=a.querySelector('img');
 const text=sel=>a.querySelector(sel)?.textContent.trim()||'';
 return {link:a.href, visible:a.innerText, image:img?.currentSrc||img?.src||img?.dataset.src||'',
  price:text('[class*="priceValue"]'),qty:text('[class*="hoverPriceQty"]'),
  vendor:text('[class*="shopName"]')};
});
"""


def image_allowed(url):
    parts = urlsplit(url)
    return parts.scheme == "https" and (
        (re.fullmatch(r"ae\d+\.alicdn\.com",parts.netloc) and parts.path.startswith(("/kf/","/imgextra/"))) or
        (parts.netloc in ("img.kwcdn.com","img.temu.com") and parts.path.startswith(("/product/","/goods/"))) or
        (re.fullmatch(r"p\d+[-a-z0-9]*\.(?:tiktokcdn-us|tiktokcdn|tiktokcdn-eu)\.com",parts.netloc) and parts.path.startswith("/")) or
        (parts.netloc == "i.ebayimg.com" and parts.path.startswith("/images/")) or
        (parts.netloc in ("i5.walmartimages.com", "i5.walmartimages.ca") and parts.path.startswith("/asr/")) or
        (parts.netloc in ("m.media-amazon.com", "images-na.ssl-images-amazon.com")
         and parts.path.startswith("/images/I/")) or
        (re.fullmatch(r"(?:cbu\d+|img|gw|cbu)\.alicdn\.com", parts.netloc)
         and parts.path.startswith(("/img/", "/imgextra/"))))


def image_response(url):
    try:
        if len(url) > 1500 or not image_allowed(url):
            raise ValueError
        with requests.get(url, stream=True, allow_redirects=False, timeout=(4, 9)) as res:
            mime = res.headers.get("Content-Type", "").split(";")[0]
            if res.status_code != 200 or mime not in ("image/jpeg", "image/png", "image/webp", "image/avif"):
                raise ValueError
            content = bytearray()
            for chunk in res.iter_content(65536):
                content.extend(chunk)
                if len(content) > 6000000:
                    raise ValueError
            return Response(bytes(content), media_type=mime)
    except (ValueError, requests.RequestException):
        return Response(status_code=404)


def exchange():
    try:
        res = requests.get("https://api.frankfurter.dev/v1/latest?base=USD&symbols=CNY", timeout=8)
        res.raise_for_status()
        data = res.json()
        rate = float(data["rates"]["CNY"])
        if data["base"] == "USD" and 0 < rate < 100:
            return dict(rate=rate, date=data["date"])
    except (KeyError, TypeError, ValueError, requests.RequestException):
        pass
    raise ValueError("参考汇率暂不可用，请手动填写结算汇率")


def parse_offer(card):
    code = re.match(r"^https?://detail\.1688\.com/offer/(\d+)\.html", card["link"])
    lines = [s.strip() for s in card["visible"].splitlines() if s.strip()]
    if not code or not lines:
        return
    price = re.search(r"[¥￥]\s*(\d+)(?:\s*\.(\d{1,4}))?", card["visible"])
    if not price:
        return
    amount = float(price[1]+"."+(price[2] or "0"))
    if amount <= 0:
        return
    vendor = card.get("vendor") or next((s for s in reversed(lines)
                                       if re.search(r"(公司|商行|经营部|工厂|厂|店|工作室)$", s)), "")
    qty = re.match(r"^[≥]\s*(\d+)\s*[件个副套条台只对]", card.get("qty", ""))
    img = card.get("image", "")
    return dict(id=code[1], title=lines[0][:200], vendor=vendor[:100], yuan=amount,
                moq=int(qty[1]) if qty else None, image=img if image_allowed(img) else "",
                url=f"https://detail.1688.com/offer/{code[1]}.html")


def supply_browser(service):
    from .scraping.collection import ChromiumOptions, ChromiumPage, default_chrome_path
    home = service.workspace.path.parent / ".supply-browser_data"
    with socket() as port:
        port.bind(("127.0.0.1",0))
        opts = ChromiumOptions(read_file=False).set_local_port(port.getsockname()[1])
    opts.set_user_data_path(str(home.resolve()))
    opts.set_browser_path(str(service.browser_path or default_chrome_path()))
    opts.set_argument("--start-minimized")
    return ChromiumPage(opts)


def search(service, term, limit):
    page = supply_browser(service)
    try:
        url = "https://s.1688.com/selloffer/offer_search.htm?keywords="+quote(term, encoding="gbk")
        page.get(url, timeout=35, retry=0)
        results = {}
        deadline = monotonic()+22
        waiting = False
        restored = False
        while monotonic()<deadline:
            sleep(1)
            host = urlsplit(page.url).hostname or ""
            if not host:
                continue
            if host in ("www.1688.com","1688.com","work.1688.com","i.1688.com","www.taobao.com") and not restored:
                restored=True
                page.get(url, timeout=30, retry=0)
                continue
            if not any(host.endswith("."+domain) or host==domain for domain in ("1688.com","taobao.com","alibaba.com")):
                raise ValueError(f"页面跳转到 {host}，已停止")
            if host=="s.1688.com":
                cards = page.run_js(CARDS) or [] if "/selloffer/" in page.url else []
                for card in cards:
                    item = parse_offer(card)
                    if item and (item["id"] in results or len(results)<limit) and (item["image"] or item["id"] not in results):
                        results[item["id"]] = item
                if len(results)>=limit and all(i["image"] for i in results.values()):
                    break
                if results:
                    page.run_js("window.scrollBy(0,600)")
                    continue
            if waiting and not restored and host=="s.1688.com" and term not in page.title and "/selloffer/" not in page.url:
                restored=True
                page.get(url,timeout=30,retry=0)
            if not waiting and (host!="s.1688.com" or re.search("安全验证|滑动验证|请登录后|访问受限|扫码登录", page.title+page.run_js("return document.body.innerText.slice(0,600)"))):
                waiting = True
                page.set.window.normal()
                service.workspace.set_progress("research","1688 等待手动验证或登录，完成后自动继续")
                deadline=monotonic()+240
        if not results:
            raise ValueError("未读取到 1688 公开报价，请检查关键词或登录状态，原结果已保留")
        return list(results.values())
    finally:
        page.quit()


class Sourcing:
    def __init__(self, library, service):
        self.library, self.service = library, service
        with library.db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS offer_reviews(id TEXT PRIMARY KEY,payload TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS supply_searches(product TEXT PRIMARY KEY,payload TEXT)")

    def handle(self, data):
        action = data.get("action")
        if action=="freight":
            from .freight import freight
            return freight(data)
        if action=="exchange":
            return exchange()
        key = data.get("product")
        if action!="preview" and (not isinstance(key,str) or not 0<len(key)<=300):
            raise ValueError("请选择目标商品")
        if action in ("inspect","detail","vision","spec"):
            from .procurement import handle
            return handle(self,key,data)
        if action in ("picture","expand"):
            from .discovery import discover
            return discover(self,key,action,data.get("limit"))
        if action=="view":
            with self.library.db() as db:
                row=db.execute("SELECT payload FROM supply_searches WHERE product=?",(key,)).fetchone()
            return json.loads(row[0]) if row else {"items":[]}
        term, limit=data.get("term"),data.get("limit")
        if action not in ("search","preview","append") or not isinstance(term,str) or not 1<=len(term.strip())<=60 or type(limit)!=int or not 1<=limit<=30:
            raise ValueError("请填写关键词和 1–30 件的采集数量")
        if not self.service.collection_lock.acquire(False):
            raise ValueError("已有采集任务，请稍候再试")
        try:
            self.service.workspace.set_progress("research","正在读取 1688 货源 · "+term)
            result=dict(items=search(self.service,term.strip(),limit),term=term.strip(),at=now())
            if action=="preview":
                return result
            with self.library.db() as db:
                saved = result
                if action == "append":
                    row = db.execute("SELECT payload FROM supply_searches WHERE product=?", (key,)).fetchone()
                    old = json.loads(row[0])["items"] if row else []
                    ids = {o["id"] for o in result["items"]}
                    saved = dict(result, items=result["items"] + [o for o in old if o["id"] not in ids])
                db.execute("INSERT OR REPLACE INTO supply_searches VALUES(?,?)",(key,dump(saved)))
            return result
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("1688 采集失败，请检查 Chrome 和网络，原结果已保留") from exc
        finally:
            self.service.workspace.set_progress("research")
            self.service.collection_lock.release()
