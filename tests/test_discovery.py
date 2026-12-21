import unittest
from amazon_competitor.discovery import merge


class DiscoveryTest(unittest.TestCase):
    def test_dedup_and_limit(self):
        old = [{"id":"1"}]
        a = [{"id":"1"},{"id":"3"}]
        b = [{"id":"2"},{"id":"3"}]
        result = merge(old,[("型号",a),("品牌",b)],2)
        self.assertEqual(result,[{"id":"2","origin":"品牌"},{"id":"3","origin":"型号"}])
        self.assertEqual(old,[{"id":"1"}])
        self.assertEqual(len(merge([], [("图搜",a)],1)),1)

