import test from "node:test";
import assert from "node:assert/strict";
import { facts, evidence, estimate, defaults, charges, logistics, scenarios } from "../src/comparison.js";
const a = { title: "Orbit ZX-42 128GB 2 pack 20 x 10 cm UPC 012345678905", brand: "Orbit" };
test("extract identity and reconcile padded UPC", () => {
  const f = facts(a);
  assert.equal(f.model, "ZX-42");
  assert.equal(f.pack, "2");
  assert.equal(f.spec, "128GB");
  assert.equal(f.size, "20 x 10 cm");
  assert.equal(f.code, "012345678905");
  assert.equal(evidence(a, a, f, { ...f, code: "0" + f.code, model: "ZX42" }).score, 100);
});
test("conflicts take precedence over image and text", () => {
  for (const k of ["model", "brand", "code", "pack", "size", "spec"]) {
    const f = facts(a);
    assert.equal(
      evidence(a, a, f, { ...f, [k]: "123456789012" }, { verdict: "疑似同款", sim: 100 }).score,
      0,
    );
  }
  assert.equal(evidence(a, a, {}, {}, { verdict: "不同" }).score, 0);
});
const p = {
  ...defaults(logistics),
  yuan: 63,
  loss: 10,
  shipping: 14,
  fx: 7,
  length: 50,
  width: 20,
  height: 11,
  kg: 1,
  days: 60,
  cycle: 365,
  capital: 10,
};
const t = {
  ...defaults(charges),
  tax: 10,
  fee: 10,
  ads: 5,
  returns: 5,
  target: 10,
  storage: 100,
  divisor: 5000,
  base: 3,
  included: 1,
  step: 0.5,
  extra: 1,
};
test("landed cost, volumetric steps, storage, tax and financing", () => {
  const r = estimate(50, p, t);
  assert.equal(r.billed, 2.2);
  assert.equal(r.cost.fulfillment, 6);
  assert.equal(r.cost.purchase, 10);
  assert.equal(r.cost.freight, 2);
  assert.equal(r.duty, 0.9);
  assert.ok(Math.abs(r.storage - 2.2) < 1e-9);
  assert.ok(Math.abs(r.interest - 1.29) < 1e-9);
  assert.ok(Math.abs(r.profit - 17.61) < 1e-9);
  assert.equal(r.breakEven, 27.99);
  assert.equal(r.goal, 31.99);
  assert.equal(estimate(50, { ...p, height: 10 }, t).cost.fulfillment, 5);
  assert.equal(estimate(50, { ...p, kg: 4 }, t).cost.fulfillment, 9);
});
test("stress scenarios independent and combined", () => {
  const results = scenarios(50, p, t, { discount: 10, freightUp: 20, adsUp: 5, fxDown: 5 }).map(
    (x) => x.result,
  );
  assert.equal(results[1].sale, 45);
  assert.equal(results[2].cost.freight, 2.4);
  assert.equal(results[3].cost.ads, 10);
  assert.ok(results[4].cost.purchase > 10);
  assert.ok(results.slice(0, 5).every((r) => r.profit > results[5].profit));
  assert.equal(t.ads, 5);
});
test("invalid inputs cannot generate profits", () => {
  for (const bad of [{ fx: 0 }, { loss: 100 }, { length: 0 }, { yuan: "" }, { kg: -1 }])
    assert.equal(estimate(50, { ...p, ...bad }, t), null);
  for (const bad of [{ step: 0 }, { ads: 75 }, { base: "" }])
    assert.equal(estimate(50, p, { ...t, ...bad }), null);
  assert.equal(estimate(null, p, t), null);
  assert.equal(estimate(50, p, t, { fxDown: 100 }), null);
});
