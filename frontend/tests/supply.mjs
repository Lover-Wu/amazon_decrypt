import test from "node:test";
import assert from "node:assert/strict";
import { estimate, similarity, fingerprint } from "../src/supply.js";
const f = {
  qty: 100,
  rate: 7,
  kg: 0.4,
  length: 20,
  width: 18,
  height: 10,
  divisor: 6000,
  perKg: 45,
  step: 0.5,
  minimum: 1,
  domestic: 30,
  extra: 100,
  fulfillment: 4,
  other: 1,
  fee: 15,
  ads: 8,
  returns: 3,
  target: 15,
};
test("体积重、汇率及整批利润", () => {
  const x = estimate(40, 14, f, 1);
  assert.equal(x.billed, 60);
  assert.equal(x.shipping, 2830);
  assert.equal(x.purchase, 2);
  assert.equal(x.budget, 4230);
  assert.ok(Math.abs(x.total - (40 * 0.74 - 5 - 42.3 / 7) * 100) < 1e-8);
});
test("实重进位、最低计费、起订量和缺失值", () => {
  assert.equal(estimate(40, 14, { ...f, kg: 0.601 }).billed, 60.5);
  assert.equal(estimate(40, 14, { ...f, minimum: 80 }).billed, 80);
  assert.equal(estimate(40, 14, f, 200), null);
  assert.equal(estimate(40, 14, { ...f, rate: 0 }), null);
  assert.equal(estimate(40, 14, { ...f, fee: "" }).calc, null);
  assert.equal(estimate(null, 14, f).total, null);
});
test("同图高分，异图低分", () => {
  const a = fingerprint(Array.from({ length: 4096 }, (_, i) => (i % 128 < 52 ? 0 : 255)));
  const b = fingerprint(Array.from({ length: 4096 }, (_, i) => (i < 2048 ? 0 : 255)));
  assert.equal(similarity(a, a), 100);
  assert.ok(similarity(a, b) < 60);
});
