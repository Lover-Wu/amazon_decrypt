"""Local daily observations and review evidence for product selection."""
from collections import Counter, deque
from datetime import datetime, timezone
import re


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS selection_days(
          product TEXT, day TEXT, price REAL, demand INTEGER, PRIMARY KEY(product,day));
        CREATE TRIGGER IF NOT EXISTS selection_capture AFTER INSERT ON external_items
        BEGIN
          INSERT OR REPLACE INTO selection_days VALUES(
            NEW.id,date(NEW.updated),json_extract(NEW.payload,'$.price'),json_extract(NEW.payload,'$.demand'));
        END;
        INSERT OR IGNORE INTO selection_days
          SELECT id,date(updated),json_extract(payload,'$.price'),json_extract(payload,'$.demand')
          FROM external_items WHERE date(updated) IS NOT NULL;
    """)


TOPICS = {
    "安装": r"安装|组装|assembl|install|setup",
    "尺寸": r"尺寸|大小|\bsize|too (small|large|big|short)",
    "包装": r"包装|packag|box arrived",
    "耐用性": r"断裂|损坏|耐用|broke|break|durab|stopped working",
    "噪音": r"噪音|噪声|noisy|noise|loud",
    "续航": r"电池|续航|batter|charg",
    "连接": r"连接|配对|connect|pairing",
    "说明书": r"说明书|instruction|manual",
}


def observations(db, product=None):
    records = {}

    def entry(key):
        return records.setdefault(key, dict(first=None, days=deque(maxlen=1461 if product else 31), negative=0, topics=Counter()))

    def add(key, day, price, demand):
        if not day:
            return
        record = entry(key)
        if not record["first"]:
            record["first"] = day
        record["days"].append([day, price, demand])

    clause = " WHERE product=?" if product else ""
    params = (product,) if product else ()
    for row in db.execute("SELECT product,day,price,demand FROM selection_days" + clause + " ORDER BY day", params):
        add(*row)
    where = ""
    if product:
        if product.count("/") != 2:
            return {"days": list(entry(product)["days"])}
        where = " WHERE s.market=? AND s.region=? AND s.asin=?"
        params = product.split("/")
    rows = db.execute("""
        WITH daily AS (
          SELECT s.market||'/'||s.region||'/'||s.asin AS product,
            date(coalesce(json_extract(s.payload,'$.observed'),b.collected)) AS day,
            json_extract(s.payload,'$.price') AS price,
            json_extract(s.payload,'$.product_details.商品概览.近期购买') AS demand,
            row_number() OVER (
              PARTITION BY s.market,s.region,s.asin,date(coalesce(json_extract(s.payload,'$.observed'),b.collected))
              ORDER BY julianday(coalesce(json_extract(s.payload,'$.observed'),b.collected)) DESC,b.rowid DESC
            ) AS pos
          FROM snapshots s JOIN batches b ON b.id=s.batch""" + where + """)
        SELECT product,day,price,demand FROM daily WHERE pos=1 ORDER BY day""", params)
    for key, day, price, demand in rows:
        value = re.fullmatch(r"(?:US)?\$([\d,]+(?:\.\d+)?)", str(price or "").strip())
        count = re.search(r"(\d+(?:\.\d+)?)([km]?)\+?\s+bought in (?:the )?past month",
                          str(demand or "").replace(",", "").lower())
        add(key, day, float(value[1].replace(",", "")) if value and value[1][0].isdigit() else None,
            int(float(count[1]) * {"": 1, "k": 1000, "m": 1000000}[count[2]]) if count else None)

    if product:
        return {"days": list(entry(product)["days"])}

    for asin, region, title, body in db.execute("""
        SELECT asin,region,json_extract(payload,'$.title'),json_extract(payload,'$.body')
        FROM product_reviews WHERE json_extract(payload,'$.stars') BETWEEN 1 AND 2"""):
        record = entry(f"Amazon US/{region}/{asin}")
        record["negative"] += 1
        text = f"{title} {body}".lower()
        record["topics"].update(name for name, pattern in TOPICS.items() if re.search(pattern, text))
    for record in records.values():
        record["days"] = list(record["days"])
        record["topic"] = next(iter(record.pop("topics").most_common(1)), None)
    return {"date": datetime.now(timezone.utc).date().isoformat(), "records": records}
