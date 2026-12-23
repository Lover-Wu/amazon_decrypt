import assert from "node:assert/strict";
import test from "node:test";
import { advance, allocate, assess, createJob, exportList, run, limitReason } from "../src/workflow.js";
import { defaults, charges, logistics } from "../src/comparison.js";
const config = {
  category: "headset",
  sites: ["Amazon US", "eBay"],
  words: 2,
  limit: 5,
  candidates: 3,
  offers: 2,
  maxCalls: 5,
  minutes: 2,
  zip: "36003",
  min: 10,
  max: 100,
  rating: 0,
  demand: 0,
  exclude: false,
  maxKg: 1,
  kg: 0.4,
  length: 10,
  width: 10,
  height: 10,
  qty: 10,
  minimum: 0,
  step: 0.5,
  divisor: 5000,
  perKg: 10,
  extra: 0,
  domestic: 0,
  fx: 7,
  budget: 500,
  cost: defaults(logistics),
  fees: { "Amazon US": { ...defaults(charges), base: 3, fee: 10, target: 25, source: "test" } },
  profit: 1,
  margin: 25,
};
const product = {
  id: "Amazon US/36003/B012345678",
  market: "Amazon US",
  asin: "B012345678",
  region: "36003",
  title: "Orbit ZX42 headphones",
  brand: "Orbit",
  price: 40,
  original: { product_details: { specs: { "Package Weight": "400 grams" } } },
};
const offer = {
  id: "42",
  title: "Orbit ZX42",
  vendor: "Supplier",
  image: "test",
  url: "https://detail.1688.com/offer/42.html",
};
const detail = {
  evidence: { a: { passed: true }, b: { passed: true }, c: { passed: true }, d: { passed: true } },
  attributes: "品牌 Orbit\n型号 ZX42",
  tiers: [{ low: 1, yuan: 30, unit: "个" }],
  skus: [{ name: "黑色", stock: 25, yuan: 30 }],
};
const mock = () => {
  const calls = [];
  return {
    calls,
    save() {},
    paused: () => false,
    inventory: async () => ({ items: [product], inputs: {} }),
    api: async (path, data) => {
      const a = data.action || data.market;
      calls.push(a);
      if (a === "workflow_terms") return { queries: ["headphones", "headset"] };
      if (a === "eBay") throw Error("unavailable");
      if (path === "channels") return { region: "36003", codes: [product.asin] };
      if (a === "workflow_supply") return { queries: ["耳机"] };
      if (a === "append") return { items: [offer, offer].map((o) => ({ ...o })) };
      if (a === "detail") return detail;
      if (a === "inspect") return { identity: { "Model Number": "ZX42", Brand: "Orbit" }, target: "image" };
      if (a === "vision") return { verdict: "疑似同款" };
      if (a === "spec") return { index: 0 };
      throw Error(a);
    },
  };
};
test("full selection despite failed site and duplicate listings", async () => {
  const j = createJob(config),
    s = mock();
  await run(j, s);
  assert.equal(j.status, "已完成");
  assert.equal(j.calls, 4);
  assert.equal(j.sample, 1);
  assert.equal(j.results.length, 1);
  const { total, rows } = allocate(j);
  assert.equal(total, 340);
  assert.equal(rows[0].selected, true);
  assert.ok(rows[0].margin > 25);
  assert.match(exportList(j, true), /Supplier/);
  assert.equal(s.calls.filter((x) => x === "spec").length, 1);
});
test("AI hard count pauses before dispatch; persisted queue resumes", async () => {
  const j = createJob({ ...config, maxCalls: 2 }),
    s = mock();
  await run(j, s);
  assert.equal(j.queue[0].kind, "vision");
  assert.equal(j.calls, 2);
  assert.equal(s.calls.includes("vision"), false);
  const copy = JSON.parse(JSON.stringify(j));
  copy.config.maxCalls = 4;
  await run(copy, s);
  assert.equal(copy.status, "已完成");
  assert.equal(s.calls.filter((a) => a === "detail").length, 1);
});
test("pause, time cap and no charge when paused", async () => {
  const j = createJob(config),
    s = mock();
  await run(j, { ...s, paused: () => true });
  assert.equal(j.calls, 0);
  j.elapsed = 120000;
  assert.match(limitReason(j), /时长/);
  await run(j, s);
  assert.equal(s.calls.length, 0);
});
test("missing stock, ambiguous sku, unknown weight or low margin cannot pass", () => {
  const base = { ...product, pack: { ...config, weightKnown: true } };
  const record = {
    detail,
    vision: { verdict: "疑似同款" },
    identity: { Brand: "Orbit", "Model Number": "ZX42" },
    spec: { index: 0 },
  };
  for (const extra of [{ stock: 0 }, { stock: null }, { stock: 9 }, { partial: true }, { yuan: 0 }]) {
    const row = assess(
      base,
      offer,
      { ...record, detail: { ...detail, skus: [{ ...detail.skus[0], ...extra }] } },
      config,
    );
    assert.ok(row.issues.length);
  }
  assert.ok(assess({ ...base, pack: { ...config } }, offer, record, config).issues.includes("重量待核"));
  assert.ok(assess(base, offer, record, { ...config, margin: 95 }).issues.includes("利润未达标"));
});
test("budget, alternate offers, duplicate sources and rejected rows", () => {
  const row = (id, offer, profit, budget, issues = []) => ({ p: { id }, offer, issues, profit, budget });
  const result = allocate({
    config,
    results: [
      row("b", 2, 9, 300),
      row("a", 1, 10, 400),
      row("a", 9, 8, 10),
      row("b", 1, 7, 50),
      row("c", 3, 5, 100),
      row("z", 4, 20, 5, ["bad"]),
    ],
  });
  assert.equal(result.total, 500);
  assert.deepEqual(
    result.rows.filter((r) => r.selected).map((r) => r.p.id),
    ["a", "c"],
  );
});
test("a failed model step consumes its reserved call and leaves a review row", async () => {
  const j = createJob(config),
    s = mock(),
    api = s.api;
  s.api = async (path, d) => {
    if (d.action === "vision") throw Error("model offline");
    return api(path, d);
  };
  await run(j, s);
  assert.equal(j.calls, 3);
  assert.equal(allocate(j).total, 0);
  assert.match(exportList(j, false), /model offline/);
});

test("manual exclusions release budget and confirmed duplicates stay alternatives", () => {
  const j = {
    config,
    confirmedPairs: [JSON.stringify(["a", "b"])],
    results: [
      { p: { id: "a" }, offer: "1", issues: [], profit: 10, budget: 350 },
      { p: { id: "b" }, offer: "2", issues: [], profit: 8, budget: 100 },
      { p: { id: "c" }, offer: "3", issues: [], profit: 7, budget: 300 },
    ],
  };
  assert.equal(allocate(j).total, 350);
  j.results[0].excluded = true;
  assert.equal(allocate(j).total, 400);
});

test("unreviewed risk evidence keeps a profitable batch out of procurement", async () => {
  const j = createJob(config),
    s = mock();
  s.inventory = async () => ({ items: [product], inputs: { screening: {} } });
  await run(j, s);
  assert.equal(allocate(j).total, 0);
  assert.match(j.results[0].issues.join(), /合规待核.*品牌授权/);
});
