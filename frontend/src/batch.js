import { estimate } from "./supply.js";

export function evaluate(offer, record, sale, form, freight) {
  const detail = record?.detail;
  const metrics = Object.values(detail?.evidence || {});
  const passed = metrics.filter((m) => m.passed).length;
  const score = metrics.length >= 2 ? passed * 25 : null;
  const verdict = record?.vision?.verdict || "待识别";
  const tier = detail?.tiers.find((t) => t.low <= form.qty && (!t.high || form.qty <= t.high));
  const yuan = tier && !tier.range?.length ? tier.yuan : null;
  // The carrier amount already includes chargeable weight. Add domestic and extra fees only once.
  const result =
    freight > 0 && Number.isFinite(form.extra) && form.extra >= 0
      ? estimate(sale, yuan, { ...form, perKg: 0, extra: form.extra + freight }, tier?.low)
      : null;
  const margin = result?.calc?.margin;
  const issue =
    verdict === "不同"
      ? "排除不同款"
      : !detail
        ? "待采详情"
        : !tier
          ? "未达报价档"
          : !yuan
            ? "需确认规格"
            : verdict !== "疑似同款"
              ? "待核对款式"
              : score === null || score < 75
                ? "供应商待核实"
                : !freight
                  ? "待询运费"
                  : margin == null
                    ? "待补全成本"
                    : margin < form.target
                      ? "利润未达标"
                      : "";
  return {
    range: tier?.range,
    offer,
    detail,
    score,
    passed,
    count: metrics.length,
    verdict,
    yuan,
    result,
    issue,
  };
}

export function shortlist(rows) {
  return rows
    .filter((r) => !r.issue && r.result?.calc?.profit > 0)
    .sort((a, b) => b.result.calc.profit - a.result.calc.profit || b.score - a.score)[0];
}

export function availableRates(rates, battery) {
  return rates.filter((r) => !battery || !/普货|禁电|不带电|无电/.test(r.name));
}
