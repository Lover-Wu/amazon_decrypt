import test from "node:test";
import assert from "node:assert/strict";
import { brandGroups, competition, priceBands, median, quote } from "../src/market.ts";
const products = [
  { price: "$99.99", product_details: { 商品概览: { Brand: "A" } }, rating_count: 1020 },
  { price: "$100.00", product_details: { "Item details": { Brand: " a " } }, rating_count: 20 },
  { price: "$109", product_details: { 商品概览: { 品牌: "B" } }, rating_count: 0 },
  { price: null, product_details: { 商品概览: { 品牌店铺: "Renewed" } } },
];
test("品牌大小写归并，未识别品牌单列", () => {
  assert.deepEqual(
    brandGroups(products).map((b) => [b.name, b.products.length]),
    [
      ["A", 2],
      ["B", 1],
      ["未识别", 1],
    ],
  );
});
test("价格带左含右不含，忽略空报价", () => {
  assert.deepEqual(
    priceBands(products, 100).map((b) => [b.low, b.products.length]),
    [
      [0, 1],
      [100, 2],
    ],
  );
  assert.equal(quote({ price: "暂无报价" }), null);
  assert.equal(median([12, 4, 8, 6]), 7);
  assert.equal(median([]), null);
});
test("竞争指标只使用有效样本", () => {
  const stats = competition(products, 1000);
  assert.equal(stats.hhi, 5556);
  assert.equal(stats.strong.length, 1);
  assert.equal(stats.rated.length, 3);
  assert.equal(stats.ratingMedian, 20);
  assert.equal(competition([], 1000).hhi, null);
});
test("评论数门槛独立于评分数统计", () => {
  const stats = competition(
    [{ review_count: 150, rating_count: 1200 }, { rating_count: 1000 }],
    500,
    "review_count",
  );
  assert.equal(stats.rated.length, 1);
  assert.equal(stats.strong.length, 0);
});
