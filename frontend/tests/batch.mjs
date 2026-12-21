import test from "node:test";
import assert from "node:assert/strict";
import { evaluate, shortlist, availableRates } from "../src/batch.js";
const form = {
  qty: 100,
  rate: 7,
  kg: 0.4,
  length: 20,
  width: 18,
  height: 10,
  divisor: 6000,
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
function row(yuan = 30, verdict = "疑似同款", n = 3, range = []) {
  return evaluate(
    {},
    {
      detail: { tiers: [{ low: 100, yuan, range }], evidence: Array(n).fill({ passed: true }) },
      vision: { verdict },
    },
    39.99,
    form,
    1000,
  );
}
test("排除不同款、证据不足、区间报价和低利润", () => {
  assert.equal(
    shortlist([row(5, "不同"), row(5, "相似"), row(3, undefined, 2), row(4, undefined, 4, [1, 4]), row(300)]),
    undefined,
  );
});
test("批量运费只计一次，同利润优选高分", () => {
  const best = shortlist([row(40), row(30), row(30, undefined, 4)]);
  assert.equal(best.score, 100);
  assert.equal(best.result.budget, 4130);
});
test("带电筛选", () => {
  assert.deepEqual(availableRates([{ name: "普货" }, { name: "特货" }], true), [{ name: "特货" }]);
});

test("缺货仍可测算，禁止推荐或替换颜色", () => {
  const record = {
    detail: {
      evidence: Array(4).fill({ passed: true }),
      skus: [
        { yuan: 20, stock: 668 },
        { yuan: 30, stock: 0 },
      ],
      tiers: [{ low: 1, range: [20, 30] }],
    },
    spec: { index: 1 },
    vision: { verdict: "疑似同款" },
  };
  const run = () => evaluate({}, record, 39.99, form, 1000);
  const sold = run();
  assert.equal(sold.yuan, 30);
  assert.ok(sold.result.calc.profit > 0);
  assert.equal(shortlist([sold]), undefined);
  record.detail.skus[1].stock = 99;
  assert.equal(shortlist([run()]), undefined);
  record.detail.skus[1].stock = 100;
  assert.equal(shortlist([run()]).yuan, 30);
  record.spec.index = -1;
  assert.equal(run().yuan, null);
});

test("同一运费和售价下保本采购上限与原报价无关", () => {
  assert.equal(row(30).ceiling, row(40).ceiling);
  assert.equal(row(30).ceiling, 160.84);
});
