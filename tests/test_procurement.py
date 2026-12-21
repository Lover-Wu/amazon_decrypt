import unittest
from amazon_competitor.procurement import parse_detail


class OfferTests(unittest.TestCase):
    def test_steps(self):
        d = parse_detail("耳机 - 阿里巴巴", "首页\n甲工厂\n关注\n入驻4年\n店铺回头率\n27%\n商品属性\n包装信息\n商品属性\n品牌\t中性\n包装信息", [
            "¥\n30\n.\n00\n\n1条起批\n60天老客价",
            "¥\n27\n.\n00\n\n200-799条",
            "¥\n25\n.\n00\n\n≥800条"])
        self.assertEqual([(t["low"],t["high"],t["yuan"]) for t in d["tiers"]],
                         [(1,199,30),(200,799,27),(800,None,25)])
        self.assertEqual(d["vendor"], "甲工厂")
        self.assertEqual(d["attributes"],"品牌\t中性")
        self.assertFalse(d["evidence"]["回头率"]["passed"])

    def test_variant_range(self):
        d = parse_detail("耳机", "", ["¥\n55\n.\n55\n ~ \n¥\n70\n.\n00\n\n1条起批"])
        self.assertEqual(d["tiers"][0]["range"], ["55.55","70.00"])
        self.assertFalse(d["evidence"])

    def test_no_quote(self):
        self.assertEqual(parse_detail("", "", ["登录后查看","¥18.00"])["tiers"], [])

