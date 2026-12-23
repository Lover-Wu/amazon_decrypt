import test from "node:test";
import assert from "node:assert/strict";
import { combineResults, runQueue } from "../src/searchQueue.js";

test("live replaces only the same market, identifier and postal code", () => {
  const item = { asin: "123", region: "10001", market: "eBay", price: 8 };
  const rows = combineResults(
    [item, { ...item, market: "Walmart" }, { ...item, region: "20001" }],
    [{ ...item, price: 5 }],
  );
  assert.deepEqual(
    rows.map((r) => [r.live, r.item.price]),
    [
      [true, 5],
      [false, 8],
      [false, 8],
    ],
  );
});
test("queue isolates failures, reports pauses and retries only one site", async () => {
  const jobs = ["a", "b", "c"].map((market) => ({ market })),
    calls = [];
  await runQueue(
    jobs,
    async (m) => {
      calls.push(m);
      if (m === "a") throw Error("offline");
      return { paused: m === "b", count: 3 };
    },
    () => false,
  );
  assert.deepEqual(
    jobs.map((j) => j.state),
    ["失败", "已暂停", "已完成"],
  );
  assert.equal(jobs[0].note, "offline");
  await runQueue(
    [jobs[0]],
    async (m) => {
      calls.push(m);
      return { count: 4 };
    },
    () => false,
  );
  assert.deepEqual(calls, ["a", "b", "c", "a"]);
  assert.equal(jobs[0].count, 4);
});
test("stop after current request skips pending sites", async () => {
  const jobs = [{}, {}];
  let stop = false;
  await runQueue(
    jobs,
    async () => {
      stop = true;
      return { count: 1 };
    },
    () => stop,
  );
  assert.deepEqual(
    jobs.map((j) => j.state),
    ["已完成", "已取消"],
  );
});
