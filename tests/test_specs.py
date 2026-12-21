import unittest
from amazon_competitor.specs import parse_rows, validate_choice


class SkuTests(unittest.TestCase):
    def test_prices(self):
        rows = parse_rows([
            dict(name="白色", dimension="颜色", price="¥189", text="库存668套"),
            dict(name="黑色", dimension="颜色", price="¥210", text="库存不足", sold=True),
        ])
        self.assertEqual([(r["yuan"],r["stock"]) for r in rows], [(189,668),(210,0)])
        for i, expected in [(0,-1),(1,1)]:
            self.assertEqual(validate_choice({"index":i},rows,{"Color":"Black"})["index"],expected)
        with self.assertRaises(ValueError):
            validate_choice({"index":2},rows,{})

    def test_unknown_range(self):
        row=parse_rows([dict(name="套装", price="¥20–30", text="库存1.5万",partial=True)])[0]
        self.assertIsNone(row["yuan"])
        self.assertIsNone(row["stock"])
        self.assertEqual(validate_choice({"index":0},[row],{})["index"],-1)

