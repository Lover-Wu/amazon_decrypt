import test from "node:test";
import assert from "node:assert/strict";
import { series, seasonality } from "../src/trends.js";
import { screen, context } from "../src/screening.js";
import { rank } from "../src/selection.js";
import { shortlist, createJob } from "../src/workflow.js";
const today = "2026-03-20";
const year = (y) =>
  Array.from({ length: 12 }, (_, i) =>
    [1, 10].map((d) => [
      y + "-" + String(i + 1).padStart(2, "0") + "-" + String(d).padStart(2, "0"),
      20,
      i === 11 ? 200 : i === 2 ? 40 : 100,
    ]),
  ).flat();
test("only replicated seasonal peaks and troughs with full years", () => {
  const days = [...year(2024), ...year(2025), ...year(2026)];
  const s = seasonality(days, 2, today);
  assert.equal(s.years, 2);
  assert.deepEqual(s.high, [12]);
  assert.deepEqual(s.low, [3]);
  assert.equal(s.history.at(-1).counts[2], 0);
  assert.deepEqual(seasonality(days, 1, today).high, []);
  const sparse = seasonality(days.slice(1), 2, today);
  assert.equal(sparse.years, 1);
  assert.ok(sparse.indices.every((i) => i === null));
});
test("empty and zero baseline do not imply growth", () => {
  const days = [
    ["2026-03-13", 1, 22],
    ["2026-03-14", 3, 0],
    ["2026-03-18", null, null],
    ["2026-03-20", 6, 11],
  ];
  assert.equal(series(days, 2, 7, today).change, null);
  assert.equal(series(days, 1, 7, today).change, 100);
  assert.equal(series([], 1, 30, today).average, null);
});
const p = {
  id: "p",
  title: "Orbit rechargeable children's toy",
  brand: "Orbit",
  market: "eBay",
  region: "10001",
  asin: "id",
  price: 29,
};
test("independent brand, transport, certification, returns and design cues", () => {
  const s = screen(p, context({ watch: "Orbit", pairs: { '["p","b"]': "已确认" } }, { p: { returns: 12 } }));
  for (const name of ["关注商标", "品牌授权", "带电与电池", "儿童用品", "高退货损耗", "相似外观线索"])
    assert.ok(
      s.flags.some((f) => f.name === name),
      name,
    );
  assert.equal(s.pending, true);
  assert.equal(screen({ title: "pineapple case" }).flags.length, 0);
  assert.ok(screen({ title: "乐高儿童玩具" }).flags.length >= 2);
});
test("review bound to evidence; a changed listing reopens it", () => {
  const s = screen(p);
  const settings = { manual: { p: "已核对" }, reviews: { p: { signature: s.signature, status: "已核对" } } };
  assert.equal(screen(p, settings).reviewed, true);
  assert.equal(screen({ ...p, title: p.title + " spray" }, settings).reviewed, false);
  assert.equal(screen(p, settings, { attributes: "品牌 Other" }).blocked, true);
});
test("urgent flags exclude automatic candidates and opportunities", () => {
  const bad = { ...p, title: "replica toy", demand: 600, reviews: 10 };
  const opts = { screening: context({}) };
  assert.deepEqual(rank([bad], opts).rows[0].tags, []);
  const job = createJob({ min: 5, max: 50, candidates: 2, maxKg: 1, kg: 0.5 });
  job.hits = [bad];
  shortlist(job, [bad], opts);
  assert.equal(job.products.length, 0);
  assert.match(job.filtered[0].reason, /仿冒/);
});
