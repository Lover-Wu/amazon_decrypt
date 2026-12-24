"""Public listing adapters. Missing delivery data is never attributed to a ZIP."""

import re
from hashlib import sha256
from urllib.parse import urlsplit, parse_qs, quote_plus, quote
from .library import dump

HOSTS = {"AliExpress": "aliexpress.com", "Temu": "temu.com", "TikTok Shop": "tiktok.com"}


def search_url(market, term):
    q = quote_plus(term)
    return {
        "AliExpress": "https://www.aliexpress.com/w/wholesale-"
        + quote(term.replace(" ", "-"), safe="")
        + ".html?SearchText="
        + q,
        "Temu": "https://www.temu.com/search_result.html?search_key=" + q,
        "TikTok Shop": "https://www.tiktok.com/shop/s?q=" + q,
    }[market]


CARDS = r"""
return Array.from(document.querySelectorAll('a[href]'))
.filter(a=>/\/item\/\d+|goods_id=|[-_]g-\d+|\/shop\/pdp\/|\/view\/product\/|\/product\/\d+/.test(a.href))
.slice(0,180).map(a=>{
 let box=a;
 for(let i=0;i<5&&box.parentElement&&!/[$]|USD/.test(box.innerText||'');i++){
   const p=box.parentElement;
   if(p.querySelectorAll('a[href]').length>4)break;
   box=p;
 }
 const img=box.querySelector('img');
 const title=a.title||img?.alt||box.querySelector('h2,h3,[class*="title"],[class*="Title"]')?.innerText||a.getAttribute('aria-label')||'';
 const price=box.querySelector('[class*="price-current"],[class*="currentPrice"],[data-testid="price"]')?.innerText;
 return {url:a.href,title,price:price||'',raw:(box.innerText||'').slice(0,1700),image:img?.currentSrc||img?.src||''};
});
"""


def parse(market, card, term):
    from .sourcing import image_allowed

    u = urlsplit(card["url"])
    host = HOSTS[market]
    if market == "AliExpress" and u.hostname in ("aliexpress.us", "www.aliexpress.us"):
        host = "aliexpress.us"
    if u.scheme != "https" or u.netloc not in (
        host,
        "www." + host,
        "shop." + host,
        "us." + host,
        "m." + host,
    ):
        return
    if market == "Temu":
        code = parse_qs(u.query).get("goods_id", [""])[0]
        m = re.search(r"[-_]g-(\d+)", u.path)
        code = m[1] if m else code
    else:
        pattern = (
            r"/item/(\d+)(?:\.html|/|$)"
            if market == "AliExpress"
            else r"/(?:shop/pdp|view/product|product)/(?:[^/]+/)?(\d+)(?:/|$)"
        )
        m = re.search(pattern, u.path)
        code = m[1] if m else ""
    if not re.fullmatch(r"\d{5,25}", code):
        return
    raw = card.get("raw", "")
    title = card.get("title", "").strip()
    if not title or len(title) < 4:
        title = next(
            (
                x.strip()
                for x in raw.splitlines()
                if len(x.strip()) >= 8 and "$" not in x and "sold" not in x.lower()
            ),
            "",
        )
    if not title:
        return
    source = card.get("price") or raw
    if "$" not in source and "USD" not in source:
        source = raw
    price = re.search(
        r"(?i)(?<![\w$])(?:US\s*\$|USD\s*\$?|\$)\s*([\d,]+(?:\.\d{1,2})?)(?![\d.])", source
    )
    value = None
    if price and not re.search(
        r"(?i)\b(?:CAD|AUD|HKD|MXN|SGD|NZD|CA|AU|HK|NT|MX|R|S)\s*\$|\d\s*(?:-|–|to)\s*\$|from\s*(?:US\s*)?\$",
        source,
    ):
        try:
            v = float(price[1].replace(",", ""))
            if 0 < v < 1e7:
                value = v
        except ValueError:
            pass
    image = card.get("image", "")
    rating = re.search(r"(\d(?:\.\d)?)\s*(?:out of 5|/5|stars)", raw, re.I)
    reviews = re.search(r"([\d,]+)\s+(?:ratings|reviews)", raw, re.I)
    link = "https://" + u.netloc + u.path
    if market == "Temu":
        link = "https://www.temu.com/goods.html?goods_id=" + code
    return dict(
        id="ext-" + sha256(dump([market.casefold(), code, ""]).encode()).hexdigest(),
        asin=code,
        market=market,
        region="",
        title=title[:500],
        keyword=term,
        url=link,
        price=value,
        listed="" if value else "币种或单价待核",
        image=image if image_allowed(image) else "",
        rating=float(rating[1]) if rating and float(rating[1]) <= 5 else None,
        reviews=int(reviews[1].replace(",", "")) if reviews and reviews[1][0].isdigit() else None,
        demand=None,
        seller="",
        brand="",
        source="网页采集",
    )


def listings(page, market, term, limit, progress):
    from .channels import check_page
    from time import sleep

    items = {}
    for _ in range(4):
        check_page(page, market, progress)
        for card in page.run_js(CARDS) or []:
            row = parse(market, card, term)
            if row and (row["id"] not in items or not items[row["id"]]["price"]):
                items[row["id"]] = row
            if len(items) >= limit:
                break
        if len(items) >= limit:
            break
        page.run_js("window.scrollBy(0,window.innerHeight)")
        sleep(2)
    if not items:
        raise ValueError(
            market + " 未识别到公开商品，请核实登录、站点地区与页面结果，或从多平台导入 CSV"
        )
    note = "未验证配送邮编，按无地区样本保存。$ 按美元暂估，请核实页面币种、优惠及运费。"
    return [dict(x, location_note=note) for x in items.values()], note, ""
