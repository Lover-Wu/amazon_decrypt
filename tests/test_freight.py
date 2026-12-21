import unittest
from unittest.mock import patch
from amazon_competitor.freight import freight, parse_rates


class FreightTests(unittest.TestCase):
    def test_rates(self):
        data = '''quote([{"info":"Over Limit","sum":1},
        {"express":"B","info":"success","sum":"123","weight":4},
        {"express":"A","info":"Success","sum":90,"weight":"5"},
        {"express":"C","info":"Success","sum":null,"weight":5}]);'''
        self.assertEqual([r["yuan"] for r in parse_rates(data)], [90,123])

    @patch("amazon_competitor.freight.requests.post")
    def test_inputs(self, post):
        for weight in (0,-1,True,0.012,float("inf")):
            with self.assertRaises(ValueError):
                freight(dict(l=1,w=2,h=3,weight=weight))
        post.assert_not_called()

    @patch("amazon_competitor.freight.requests.post")
    def test_unavailable(self, post):
        post.return_value.content = b'quote([])'
        with self.assertRaisesRegex(ValueError, "暂无"):
            freight(dict(l=1,w=2,h=3,weight=1))

