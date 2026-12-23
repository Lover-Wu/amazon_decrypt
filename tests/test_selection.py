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

    def test_long_history_is_product_specific_and_summary_stays_short(self):
        from datetime import date, timedelta
        initialize(self.db)
        for i in range(65):
            day = (date(2025,1,1)+timedelta(days=i)).isoformat()
            self.db.execute("INSERT INTO batches VALUES(?,?)",(i,day))
            for region in ("10001","36003"):
                self.db.execute("INSERT INTO snapshots VALUES(?,?,?,?,?)",
                    (i,"A","Amazon US",region,json.dumps({"price": "$10.00" if region=="10001" else "$20.00"})))
            self.db.execute("INSERT OR REPLACE INTO external_items VALUES(?,?,?)",
                            ("ext-only",json.dumps(dict(price=30,demand=100)),day))
        result=observations(self.db,"Amazon US/10001/A")["days"]
        self.assertEqual(len(result),65)
        self.assertEqual({r[1] for r in result},{10})
        self.assertEqual(len(observations(self.db,"ext-only")["days"]),65)
        self.assertEqual(observations(self.db,"ext-other")["days"],[])
        self.assertEqual(len(observations(self.db)["records"]["ext-only"]["days"]),31)

    def test_watch_change_thresholds_and_missing(self):
        from amazon_competitor.monitor import changes, signals
        before=dict(price=100,demand=1200)
        after=signals({"price":"$110","product_details":{"商品概览":{"近期购买":"1.5K+ bought in past month"}}})
        self.assertEqual({item[0] for item in changes(before,after,10,10)},{"需求异动","涨价"})
        self.assertFalse(list(changes(before,dict(price=109,demand=1499),10,10)))
        self.assertFalse(list(changes(before,{},10,10)))
        self.assertEqual(list(changes(before,dict(demand=900),10,10))[0][0],"需求异动")
