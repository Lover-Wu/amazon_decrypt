import unittest
from amazon_competitor.sourcing import image_allowed, parse_offer

class SourcingTests(unittest.TestCase):
    def test_card(self):
        card=dict(link="http://detail.1688.com/offer/12345.html?source=x",
                  visible="头戴式耳机\n首单减2元\n¥\n12\n.55\n4800+件\n测试有限公司")
        p=parse_offer(card)
        self.assertEqual(p["yuan"],12.55)
        self.assertIsNone(p["moq"])
        self.assertEqual(p["vendor"],"测试有限公司")
        self.assertEqual(parse_offer(dict(card,qty="≥50副"))["moq"],50)
        self.assertIsNone(parse_offer(dict(card,visible="无价格")))
    def test_image_scope(self):
        self.assertTrue(image_allowed("https://cbu01.alicdn.com/img/ibank/xxx.jpg"))
        self.assertTrue(image_allowed("https://m.media-amazon.com/images/I/test.jpg"))
        for url in ["http://localhost:8765","https://cbu01.alicdn.com.example.org/img/xxx","https://m.media-amazon.com@localhost/images/I/abc"]:
            self.assertFalse(image_allowed(url))


class PreviewTests(unittest.TestCase):
    def test_preview_does_not_overwrite_supply_search(self):
        from threading import Lock
        from unittest.mock import MagicMock, patch
        from amazon_competitor.sourcing import Sourcing
        service, library = MagicMock(), MagicMock()
        service.collection_lock = Lock()
        source = Sourcing(library, service)
        library.reset_mock()
        with patch("amazon_competitor.sourcing.search", return_value=[{"id":"42"}]):
            res = source.handle(dict(action="preview", term="耳机", limit=1))
        self.assertEqual(res["items"][0]["id"], "42")
        library.db.assert_not_called()
        self.assertFalse(service.collection_lock.locked())
        with self.assertRaises(ValueError):
            source.handle(dict(action="search", term="耳机", limit=1))
