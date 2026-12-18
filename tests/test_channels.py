import unittest
from unittest.mock import Mock, patch
from amazon_competitor.channels import normalize, store_code, target_url, handle
from amazon_competitor.scraping.collection import search_url


class ChannelTests(unittest.TestCase):
    def test_store_urls(self):
        self.assertEqual(store_code("Amazon US","https://www.amazon.com/sp?seller=A123456789"),"A123456789")
        self.assertIn("me=A123456789",search_url("","A123456789"))
        self.assertEqual(store_code("Walmart","https://www.walmart.com/seller/1234/all-items"),"1234")
        self.assertEqual(store_code("eBay","https://www.ebay.com/usr/test.seller"),"test.seller")
        self.assertIn("_ssn=test.seller",target_url("eBay","A & B","36003","test.seller"))
        for bad in ["https://www.ebay.com.example.com/usr/name","https://127.0.0.1/usr/foo","http://www.ebay.com/usr/name","a/b"]:
            with self.assertRaises(ValueError):
                store_code("eBay",bad)

    def test_ebay_currencies_and_store(self):
        card=dict(title="Ear buds",raw="seller 99.5% positive",seller="",price="NT$ 1,230",url="https://www.ebay.com/itm/123456789000?ref=1")
        row=normalize("eBay",card,"36003")
        self.assertIsNone(row["price"])
        self.assertEqual(row["seller"],"seller")
        self.assertIsNone(normalize("eBay",card,"36003","other"))
        card["price"]="US $39.95"
        self.assertEqual(normalize("eBay",card,"36003")["price"],39.95)
        self.assertIsNone(normalize("eBay",dict(card,url="https://localhost/itm/123456789000"),"36003"))

    def test_walmart_price_rating(self):
        for price in ["current price Now $15.24, Was $23.99","Price $15.24"]:
            data=normalize("Walmart",dict(url="https://www.walmart.com/ip/Test/10001",title="Headphones",
                raw=price+"\n4.3 out of 5 Stars. 1,200 reviews"),"36003")
            self.assertEqual((data["price"],data["rating"],data["reviews"]),(15.24,4.3,1200))

    @patch("amazon_competitor.channels.collect",side_effect=ValueError("未确认邮编"))
    def test_failure_no_writes(self, collector):
        service=Mock()
        with self.assertRaises(ValueError):
            handle(service,dict(market="Walmart",query="蓝牙耳机",region="36003",limit=3))
        service.library.db.assert_not_called()
        service.collection_lock.release.assert_called_once()
