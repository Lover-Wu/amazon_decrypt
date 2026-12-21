import test from "node:test";
import assert from "node:assert/strict";
import { matchEvidence, csv } from "../src/matching.js";
function evidence(title = "Soundcore Q20i", model = "A3004", verdict = "疑似同款") {
  return matchEvidence(
    "Soundcore Q20i",
    { title },
    {
      identity: { Brand: "Soundcore", "Model Number": "A3004", "Model Name": "Q20i" },
      detail: { attributes: "型号\t\n" + model },
      vision: { verdict },
    },
  );
}
test("型号交叉核对与不同款排除", () => {
  assert.equal(evidence().points, 100);
  assert.equal(evidence(undefined, "A3005").points, 0);
  assert.equal(evidence("适用Soundcore Q20i 耳套").points, 0);
  assert.equal(evidence(undefined, undefined, "不同").points, 0);
  assert.equal(evidence("Soundcore Q20iX").points, 75);
});
test("中文 CSV 引号、换行和公式防护", () => {
  assert.equal(csv([["中,文", '"a"\n', "=1"]]), '\ufeff"中,文","""a""\n","\'=1"');
});

test("缩进的详情品牌优先于标题", () => {
  const proof = matchEvidence(
    "Soundcore Q20i",
    { title: "Soundcore Q20i" },
    {
      identity: { Brand: "Soundcore" },
      detail: { attributes: "芯片\n\t品牌\t\n其他" },
      vision: { verdict: "疑似同款" },
    },
  );
  assert.equal(proof.points, 65);
  assert.match(proof.reason, /其他/);
});
