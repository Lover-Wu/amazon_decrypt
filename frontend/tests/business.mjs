import test from "node:test";
import assert from "node:assert/strict";
import { aggregate, calculate, score, recent, words } from "../src/business.js";
const cost = { purchase: 30, freight: 5, fulfillment: 8, other: 2, fee: 15, ads: 10, returns: 5, target: 20 };
test("每件利润、目标售价与保本向上取整", () => {
  const x = calculate(100, cost);
  assert.equal(x.profit, 25);
  assert.equal(x.margin, 25);
  assert.equal(x.goal, 90);
  assert.equal(x.breakEven, 64.29);
  assert.equal(calculate(60, cost).profit, -3);
  assert.equal(calculate(100, { ...cost, target: 70 }), null);
  assert.equal(calculate(100, { ...cost, ads: "" }), null);
});
test("近月提示和缺失值", () => {
  assert.equal(recent("1.5K+ bought in past month"), 1500);
  assert.equal(recent("200+ bought in past month"), 200);
  assert.equal(recent("unknown"), null);
  const p = { price: 12, rating: 4.5, demand: 300, reviews: 900 };
  assert.ok(score(p) > score({ ...p, demand: 100 }));
  assert.equal(score({ ...p, reviews: null }), null);
});
test("重复标题词按商品统计，缺失价格不当作零", () => {
  const rows = [
    { title: "Standing desk standing desk", price: 20 },
    { title: "standing desk", price: null },
  ];
  const groups = aggregate(rows, (p) => words(p.title, 2));
  assert.equal(groups[0].name, "standing desk");
  assert.equal(groups[0].count, 2);
  assert.equal(groups[0].price, 20);
});
