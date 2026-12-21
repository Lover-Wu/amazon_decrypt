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
