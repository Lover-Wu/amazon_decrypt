import { preferences } from "./screening.js";
export function snapshot() {
  const plans = {};
  const prefix = "pinyan.compare.plan.";
  for (const key of Object.keys(localStorage)) {
    if (key.startsWith(prefix)) {
      const data = JSON.parse(localStorage.getItem(key) || "{}");
      if (data.input) plans[key.slice(prefix.length)] = data.input;
    }
  }
  const { watch, pairs, manual, checks, reviews } = preferences();
  const settings = {
    watch,
    pairs,
    manual,
    checks: Object.fromEntries(
      Object.entries(checks).map(([k, v]) => [k, { sim: v.sim, verdict: v.verdict }]),
    ),
    reviews: Object.fromEntries(
      Object.entries(reviews).map(([k, v]) => [k, { status: v.status, signature: v.signature }]),
    ),
  };
  return { plans, settings };
}
