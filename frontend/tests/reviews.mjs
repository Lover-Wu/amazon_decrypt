import test from "node:test";
import assert from "node:assert/strict";
import { keywords, matches, terms } from "../src/reviewWords.js";
test("按评论数去重，合并中英文及词形", () => {
  const rows = [
    { title: "Stable", body: "stable sturdy assembly" },
    { title: "稳定", body: "安装容易，质量很好" },
  ];
  assert.deepEqual(keywords(rows), [
    ["稳定性", 2],
    ["安装", 2],
  ]);
  assert(terms(rows[1]).has("质量"));
});
test("星级边界独立于正文情绪", () => {
  assert.deepEqual(
    ["好评", "中评", "差评", "全部"].map((f) => [1, 2, 3, 4, 5].filter((n) => matches(n, f))),
    [[4, 5], [3], [1, 2], [1, 2, 3, 4, 5]],
  );
});
test("公开摘录不计入差评", () => {
  assert.equal(matches(0, "差评"), false);
  assert.equal(matches(0, "未标星"), true);
});
