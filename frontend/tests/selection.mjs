import test from "node:test";
import assert from "node:assert/strict";
import { rank, sortRows, trend, categories, weights } from "../src/selection.js";
const today = "2026-12-23";
const cost = { purchase: 6, freight: 1, fulfillment: 2, other: 0, fee: 10, ads: 5, returns: 0, target: 10 };
const items = ["a", "b", "c"].map((id) => ({
  id,
  market: "Amazon US",
  region: "12345",
  seller: id,
  brand: "Test",
  reviews: 10,
  demand: 600,
  price: 30,
}));
const history = {
  first: "2026-12-02",
  days: [
    ["2026-12-02", 25, 300],
    ["2026-12-22", 30, 600],
  ],
  negative: 4,
  topic: ["安装", 3],
};
const inputs = {
  today,
  costs: { a: cost },
  quotes: [{ name: "Supplier", product: "a" }],
  plans: { a: { kg: 0.3, length: 20, width: 10, height: 5 } },
  records: { a: history },
  risk: { a: "已核对" },
};
test("eight components and seven direct opportunity types", () => {
  const { rows, groups } = rank(items, inputs);
  const p = rows[0];
  assert.equal(
    Object.values(weights).reduce((a, b) => a + b),
    100,
  );
  assert.equal(p.coverage, 100);
  assert.equal(p.parts.length, 8);
  assert.equal(p.profit, 16.5);
  assert.deepEqual(
    p.tags,
    categories.filter((_, i) => i !== 6),
  );
  assert.equal(groups[0].brand.share, 100);
  assert.deepEqual(groups[0].priceBands, [0, 0, 3, 0, 0]);
  assert.equal(groups[0].priceChange, 20);
});
test("no invented demand, competition, profitability or growth", () => {
  const p = rank([{ ...items[0], demand: null, reviews: null }]).rows[0];
  assert.equal(p.coverage, 0);
  assert.equal(p.score, null);
  assert.deepEqual(p.tags, []);
  assert.equal(trend(history, "2027-01-02").growth, null);
  assert.equal(
    trend(
      {
        days: [
          ["2026-12-20", 2, 0],
          ["2026-12-22", 3, 1],
        ],
      },
      today,
    ).growth,
    null,
  );
});
test("high risk blocks and losses never generate leads; numeric losses rank ahead of unknown", () => {
  const rows = rank(items, {
    ...inputs,
    risk: { a: "高风险" },
    costs: { a: cost, c: { ...cost, purchase: 40 } },
  }).rows;
  assert.equal(rows[0].score, null);
  assert.deepEqual(rows[0].tags, []);
  assert.deepEqual(rows[2].tags, []);
  assert.deepEqual(
    rows.sort((a, b) => sortRows(a, b, "profit")).map((x) => x.id),
    ["c", "b", "a"],
  );
});
test("cross-market signal requires confirmed pair and comparable postal region", () => {
  const wm = items.map((p) => ({ ...p, id: p.id + "w", market: "Walmart" }));
  const am = items.map((p) => ({ ...p, seller: "x", reviews: 20000 }));
  const opts = { pairs: { '["a","aw"]': "已确认" } };
  const report = rank([...am, ...wm], opts);
  assert.equal(report.groups.length, 2);
  assert.ok(report.rows[3].tags.includes(categories[6]));
  assert.ok(!rank([...am, ...wm]).rows[3].tags.includes(categories[6]));
  assert.ok(
    !rank([...am, ...wm.map((p) => ({ ...p, region: "54321" }))], opts).rows[3].tags.includes(categories[6]),
  );
});
