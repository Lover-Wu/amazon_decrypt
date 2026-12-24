"""Collect public US search listings with explicit location evidence."""
import json
import re
from hashlib import sha256
from time import sleep, monotonic
from urllib.parse import urlsplit, parse_qs, urlencode, quote
from socket import socket

from .library import dump, now
from .scraping.collection import ChromiumOptions, ChromiumPage, default_chrome_path

from . import markets

SITES = {**markets.HOSTS,"Amazon US":"amazon.com", "Walmart":"walmart.com", "eBay":"ebay.com"}


def store_code(market, raw):
    value = raw.strip()
    if "://" in value:
        url = urlsplit(value)
        site = SITES[market]
        if url.scheme != "https" or url.netloc not in (site, "www."+site):
            raise ValueError("店铺链接与所选平台不匹配")
        args = parse_qs(url.query)
        if market == "Amazon US":
            value = (args.get("seller") or args.get("me") or [""])[0]
        elif market == "eBay":
            match = re.match(r"^/usr/([\w.-]+)/?$",url.path)
            value = match[1] if match else (args.get("_ssn") or [""])[0]
        else:
            match = re.match(r"^/seller/(\d+)(?:/|$)",url.path)
            value = match[1] if match else ""
    if market == "Amazon US":
        value = value.upper()
    if not re.fullmatch({"Amazon US":r"[A-Z0-9]{8,20}", "eBay":r"[A-Za-z0-9_.-]{1,64}",
                         "Walmart":r"[0-9]{1,20}"}[market], value):
        raise ValueError("请提供有效卖家编号或卖家主页链接，品牌名不能代替编号")
    return value


def target_url(market, term, region, store):
    if market in markets.HOSTS:
        return markets.search_url(market,term)
    if market == "eBay":
        params = {"_nkw":term,"_fcid":"1","_stpos":region}
        if store:
            params.update(_ssn=store, _sasl=store, _saslop="1")
        return "https://www.ebay.com/sch/i.html?" + urlencode(params)
    if store:
        return "https://www.walmart.com/seller/"+store+"/all-items"
    return "https://www.walmart.com/search?"+urlencode({"q":term})


CARDS = r"""
const ebay=location.hostname.endsWith('ebay.com');
const cards=document.querySelectorAll(ebay?'li.s-card,li.s-item,li.su-item-card':'[data-item-id],[data-testid="item-stack"] [data-dca-id]');
return [...cards].slice(0,150).map(el=>{
 const get=s=>el.querySelector(s);
 const text=s=>get(s)?.textContent.trim()||'';
 const link=get(".su-item-card__title[href]")||get(ebay?'a[href*="/itm/"]':'a[href*="/ip/"]');
 const title=text(ebay?'.s-card__title,.s-item__title,.su-item-card__title':'[data-automation-id="product-title"]');
 const img=get("img[src*='ebayimg.com'],img[src*='walmartimages.com']");
 return {image:img?.currentSrc||img?.src||'',brand:text('[itemprop="brand"]'),url:link?.href||'',title,raw:el.innerText.slice(0,2000),
 price:text('.s-card__price,.s-item__price'),seller:text('.s-card__seller-info,.s-item__seller-info-text')};
});
"""


def normalize(market, card, region, store="", term=""):
    url = urlsplit(card["url"])
    if url.scheme!="https" or url.netloc not in (SITES[market],"www."+SITES[market]):
        return
    ebay = market=="eBay"
    code = re.search(r"/itm/(?:[^/]+/)?(\d{9,15})(?:/|$)" if ebay else r"/ip/(?:[^/]+/)?(\d+)(?:/|$)",url.path)
    title = re.sub(r"Opens in a new window or tab|^New Listing", "", card["title"],flags=re.I).strip()
    if not code or not title or title.lower()=="shop on ebay":
        return
    raw = card["raw"]
    if ebay and not card.get("seller"):
        seller = re.search(r"(?m)^([\w.-]+)\s+\d+(?:\.\d+)?% positive",raw)
        if seller:
            card["seller"]=seller[1]
    amount = card["price"] if ebay else raw
    if ebay and not amount:
        amount = next((v for v in raw.splitlines() if re.match(r"^(US |NT|C |AU )?\$",v)),"")
    match = re.search(r"(?:(?:^|\s)US\s*\$|^\$)\s*([\d,]+(?:\.\d{1,2})?)" if ebay else
                      r"(?:current )?price\s*(?:Now |From )?\$([\d,]+(?:\.\d{1,2})?)",amount,re.I)
    price = float(match[1].replace(",","")) if match and not (ebay and " to " in amount) else None
    rating = re.search(r"([0-5](?:\.\d+)?) out of 5 stars?",raw,re.I)
    reviews = re.search(r"([\d,]+) (?:product ratings|reviews)\b",raw,re.I)
    if ebay and store and card.get("seller") and card["seller"].split()[0].lower()!=store.lower():
        return
    ident = sha256(dump([market.casefold(),code[1],region]).encode()).hexdigest()
    from .sourcing import image_allowed
    image = card.get("image") or ""
    facts = {}
    for field, pattern in {"code":r"\b(?:UPC|EAN|GTIN)\s*:?\s*(\d{8,14})\b",
                           "model":r"\bModel(?: Number)?\s*:\s*([\w.-]+)"}.items():
        found = re.search(pattern, raw, re.I)
        if found:
            facts[field] = found[1]
    return dict(image=image if image_allowed(image) else "",facts=facts,id="ext-"+ident,market=market,asin=code[1],region=region,title=title[:500],
                url="https://www."+SITES[market]+url.path, price=price, listed=amount[:70] if ebay else "",
                seller=store or re.split(r"\s",card.get("seller") or "")[0],brand=(card.get("brand") or "")[:100],
                rating=float(rating[1]) if rating else None,reviews=int(reviews[1].replace(",","")) if reviews else None,
                demand=None,source="网页采集",keyword=term,store=store)


def check_page(page, market, progress):
    until = monotonic()+240
    waiting = False
    while True:
        url = urlsplit(page.url)
        host = SITES[market]
        allowed = {prefix + host for prefix in ("", "www.", "shop.", "us.", "m.")}
        if market == "AliExpress":
            allowed.update(("aliexpress.us", "www.aliexpress.us"))
        if url.hostname not in allowed:
            raise ValueError("已离开所选站点，停止采集")
        if not re.search(r"robot or human|security measure|pardon our interruption|captcha|verify you|/blocked|/splashui",
                         (page.title or "")+" "+url.path,re.I):
            return
        if not waiting:
            progress(f"{market} 等待手动验证，请保留 Chrome 标签页，完成后自动继续")
            page.set.window.normal()
            waiting=True
        if monotonic()>until:
            raise ValueError("等待手动验证超时，请稍后再试")
        sleep(2)



def walmart_location(page, region, progress):
    header = """return [...document.querySelectorAll('button')].find(b=>b.innerText.includes('How do you want'))?.innerText||''"""
    if region in page.run_js(header):
        return region, "页面地区 " + region
    progress("Walmart · 正在查询邮编附近的自提门店")
    page.run_js("""[...document.querySelectorAll('button')].find(b=>b.innerText.includes('How do you want'))?.click()""")
    sleep(2)
    page.run_js("""[...document.querySelectorAll('button')].find(b=>b.getClientRects().length&&/Supercenter|Neighborhood Market|Select a store|Store,|Walmart Store|, [A-Z]{2} [0-9]{5}/.test(b.innerText)&&!b.innerText.includes('How do you want'))?.click()""")
    field = page.ele('css:input[name=zipCodeOrCityState]',timeout=5)
    if not field:
        page.run_js("""[...document.querySelectorAll('button')].find(b=>b.innerText.includes('How do you want'))?.click()""")
        sleep(2)
        page.run_js("""[...document.querySelectorAll('button')].find(b=>b.getClientRects().length&&/Supercenter|Neighborhood Market|Select a store|Store,/.test(b.innerText))?.click()""")
        field=page.ele('css:input[name=zipCodeOrCityState]',timeout=5)
    if not field:
        return "", "无法确认 Walmart 地区"
    field.input(region,clear=True)
    sleep(1)
    field.input('\n')
    sleep(5)
    info = page.run_js(r"""const field=document.querySelector('input[name=zipCodeOrCityState]');
    if(!field||field.value.trim()!==arguments[0])return '';
    const list=[...document.querySelectorAll('input[name=pickup-store]')];
    const entries=list.map(r=>[r,(r.labels?.[0]?.innerText||r.parentElement.parentElement.innerText||'')])
      .filter(([r,t])=>t.match(/,\s*[A-Z]{2}\s+\d{5}/)&&t.match(/[\d.]+\s+miles? away/i))
      .sort((a,b)=>parseFloat(a[1].match(/([\d.]+)\s+miles? away/i)[1])-parseFloat(b[1].match(/([\d.]+)\s+miles? away/i)[1]));
    if(!entries.length)return '';
    (entries[0][0].labels?.[0]||entries[0][0]).setAttribute('data-pinyan-choice','yes');return entries[0][1].slice(0,250);""",region)
    if not info:
        return "", "已搜索附近门店，未确认配送邮编"
    choice=page.ele("css:[data-pinyan-choice]",timeout=2)
    if not choice:
        return "", "附近门店已更新，请重试"
    choice.click()
    sleep(1.5)
    picked = page.run_js("""return [...document.querySelectorAll('input[name=pickup-store]')].find(r=>r.checked)?.labels?.[0]?.innerText||''""")
    if not picked or info.splitlines()[0] not in picked:
        return "", "未能选中附近门店"
    save=page.ele("xpath://button[normalize-space(.)='Save' and not(@disabled)]",timeout=3)
    if save:
        save.click()
    sleep(7)
    store_pattern = r"const b=[...document.querySelectorAll('button')].find(b=>b.getClientRects().length&&/Supercenter|Neighborhood Market|Store,/.test(b.innerText)&&/, [A-Z]{2} [0-9]{5}/.test(b.innerText));return b?.innerText||''"
    if not page.run_js(store_pattern):
        page.run_js("""[...document.querySelectorAll('button')].find(b=>b.innerText.includes('How do you want'))?.click()""")
        sleep(1)
    store_text = page.run_js(store_pattern)
    match = re.search(r", [A-Z]{2} (\d{5})",store_text)
    if match and match[1] in info:
        page.run_js("""[...document.querySelectorAll('button')].find(b=>b.getAttribute('aria-label')==='Pickup')?.click()""")
        sleep(3)
        return match[1], f"搜索 {region} · 自提门店 {store_text.splitlines()[0]} {match[1]}，非配送邮编"
    actual = page.run_js(header)
    found = re.search(r"\b[0-9]{5}\b",actual)
    return "", f"按 {region} 搜索附近门店，页面仍显示 {actual.splitlines()[-1] if actual else '地区未确认'}"


def ebay_price(page, item, progress):
    progress("eBay · 核对美元原价 " + item["asin"])
    page.get(item["url"],timeout=22,retry=0)
    sleep(1)
    check_page(page, "eBay", progress)
    if item["asin"] not in urlsplit(page.url).path:
        return
    texts=page.run_js("""return [...document.querySelectorAll('.x-price-primary,.x-price-approx,.x-bin-price__content')].map(e=>e.innerText)""")
    for text in texts:
        match = re.search(r"(?:US\s*\$|USD\s*)\s*([\d,]+(?:\.\d{1,2})?)",text)
        if match:
            item["price"]=float(match[1].replace(",",""))
            return


def collect(service, market, region, term, store, limit, progress, page_region=False):
    url = target_url(market,term,region,store)
    with socket() as port:
        port.bind(("127.0.0.1",0))
        options=ChromiumOptions(read_file=False).set_local_port(port.getsockname()[1])
    options.set_browser_path(str(service.browser_path or default_chrome_path()))
    options.set_argument("--start-minimized")
    options.set_user_data_path(str((service.workspace.path.parent / (".channel-"+market+"_data")).resolve()))
    options.set_pref("intl.accept_languages","en-US,en")
    page = ChromiumPage(options)
    try:
        progress(f"{market} · 正在打开公开商品列表")
        page.get(url,timeout=35,retry=0)
        sleep(5)
        check_page(page,market,progress)
        if market in markets.HOSTS:
            return markets.listings(page,market,term,limit,progress)
        if market=="Walmart":
            if page_region:
                label=page.run_js("""return [...document.querySelectorAll('button')].find(b=>b.innerText.includes('How do you want'))?.innerText||''""")
                zipcode = re.search(r"\b[0-9]{5}\b",label)
                actual = zipcode[0] if zipcode else ""
                note = "使用 Walmart 页面地区 "+actual+"，非指定送货邮编"
            else:
                actual, note=walmart_location(page,region,progress)
        else:
            label = page.run_js("return document.querySelector('.shipping-entry')?.innerText||document.querySelector('.gh-ship-to__menu')?.innerText||''")
            actual = region if re.search(r"\b"+region+r"\b",label) else ""
            note = "已确认配送邮编 "+region if actual else "eBay 未确认配送邮编"
        progress(market+" · "+note)
        check_page(page,market,progress)
        current=urlsplit(page.url)
        if store and ((market=="Walmart" and not current.path.startswith("/seller/"+store+"/")) or
                      (market=="eBay" and parse_qs(current.query).get("_ssn")!=[store])):
            raise ValueError("店铺条件发生变化，已停止采集")
        if not actual:
            raise ValueError(note+"，未写入数据")
        items={}
        for attempt in range(3):
            for card in page.run_js(CARDS):
                p=normalize(market,card,actual,store,term)
                if p and p["id"] not in items:
                    if market=="Walmart" and store and term and not all(w in p["title"].lower() for w in term.lower().split()):
                        continue
                    items[p["id"]]=p
                    if len(items)>=limit:
                        break
            if len(items)>=limit:
                break
            page.run_js("window.scrollBy(0,window.innerHeight*2)")
            sleep(1.5)
        if not items:
            raise ValueError(note+"；未识别到商品，请检查关键词、店铺或页面状态")
        for p in items.values():
            p["location_note"]=note
            if market=="eBay" and not p["price"]:
                ebay_price(page,p,progress)
        return list(items.values()),note,actual
    finally:
        page.quit()


def handle(service, data):
    from .web import parse_postal_code, ASSETS
    from .web_analysis import search_keyword
    market = data.get("market")
    if market not in SITES:
        raise ValueError("请选择支持的平台")
    region = parse_postal_code(data.get("region"))
    limit = data.get("limit")
    if not region or type(limit) is not int or not 1<=limit<=30:
        raise ValueError("请填写美国邮编和 1 至 30 的整数数量")
    raw,keyword=data.get("store",""),data.get("query","")
    if not isinstance(raw,str) or not isinstance(keyword,str) or len(keyword)>120:
        raise ValueError("请检查店铺和关键词")
    if market in markets.HOSTS and raw.strip():
        raise ValueError("此平台仅支持关键词搜索")
    store=store_code(market,raw) if raw.strip() else ""
    keyword=keyword.strip()
    if not keyword and not store:
        raise ValueError("请输入关键词或店铺")
    if market=="Amazon US":
        response=service.handle_research(dict(query=keyword or "店铺全部商品",postal_code=region,
                                              product_limit=limit,merchant=store or None))
        result=json.loads(response.body)
        if result.get("paused"):
            return {"paused":True}
        success=[p for p in result.get("products",[]) if p.get("title") or p.get("search_title")]
        reason=result.get("error") or result.get("detail_stop") or result.get("search_error")
        if not success or not (result.get("delivery") or {}).get("confirmed"):
            raise ValueError(reason or "未找到商品")
        return dict(total=len(success),region=region,note=reason or "已确认配送邮编 "+region,
                    codes=[p["asin"] for p in success],store=store)
    if not service.collection_lock.acquire(False):
        raise ValueError("有采集任务正在运行，请稍后重试")
    try:
        def progress(msg):
            service.workspace.set_progress("research",msg)
        progress("正在准备 "+market+" 商品搜索")
        term=search_keyword(keyword,json.loads((ASSETS/"search-terms.json").read_text(encoding="utf-8")))[0] if keyword else ""
        items,note,actual=collect(service,market,region,term,store,limit,progress,data.get("page_region") is True)
        with service.library.db() as db:
            stamp=now()
            db.executemany("INSERT OR REPLACE INTO external_items VALUES(?,?,?)",
                           [(p["id"],dump(p),stamp) for p in items])
        return dict(total=len(items),note=note,region=actual,codes=[p["asin"] for p in items],store=store)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"{market} 页面读取失败（{type(exc).__name__}），请检查网络和浏览器") from exc
    finally:
        service.workspace.set_progress("research")
        service.collection_lock.release()
