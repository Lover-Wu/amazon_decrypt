import json
import sqlite3
import unittest
from amazon_competitor.selection import observations, initialize


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("""
        CREATE TABLE external_items(id PRIMARY KEY,payload,updated);
        CREATE TABLE snapshots(batch,asin,market,region,payload);
        CREATE TABLE batches(id,collected);
        CREATE TABLE product_reviews(asin,region,payload);
        """)

    def test_backfill_and_daily_refresh(self):
        def put(date, price):
            self.db.execute("INSERT OR REPLACE INTO external_items VALUES(?,?,?)",
                            ("test",json.dumps(dict(price=price,demand=40)),date))
        put("2026-01-01",20)
        initialize(self.db)
        put("2026-01-02",21)
        put("2026-01-02",22)
        initialize(self.db)
        data = observations(self.db)["records"]["test"]
        self.assertEqual(data["days"],[["2026-01-01",20,40],["2026-01-02",22,40]])

    def test_amazon_daily_latest_and_low_star_topics(self):
        initialize(self.db)
        for index,price in enumerate(["$20.00","$25.50"]):
            self.db.execute("INSERT INTO batches VALUES(?,?)",(index,"2026-01-01"))
            payload = dict(price=price,product_details={"商品概览":{"近期购买":"1.5K+ bought in past month"}})
            self.db.execute("INSERT INTO snapshots VALUES(?,?,?,?,?)",
                            (index,"ASIN","Amazon US","10001",json.dumps(payload)))
        for stars in (1,2,5):
            self.db.execute("INSERT INTO product_reviews VALUES(?,?,?)",
                            ("ASIN","10001",json.dumps(dict(stars=stars,body="安装 install setup"))))
        row = observations(self.db)["records"]["Amazon US/10001/ASIN"]
        self.assertEqual(row["days"],[["2026-01-01",25.5,1500]])
        self.assertEqual(row["negative"],2)
        self.assertEqual(row["topic"],("安装",2))

