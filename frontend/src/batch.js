import { estimate } from "./supply.js";

export function supplierRisk(detail) {
  const metrics = Object.entries(detail?.evidence || {});
  const issues = metrics.filter(([, m]) => !m.passed).map(([k, m]) => k + m.value + "未达参考线");
  if (metrics.length < 4) issues.push("仅披露 " + metrics.length + "/4 项");
  const brand = detail?.attributes?.match(/(?:^|\n)[ \t]*品牌\s+([^\n]+)/)?.[1]?.trim();
  if (brand && /其他|无品牌|中性/.test(brand)) issues.push("品牌标注为" + brand);
  const level = !detail
    ? "待评估"
    : metrics.filter(([, m]) => !m.passed).length >= 2
      ? "高风险"
      : issues.length
        ? "需复核"
        : "较低风险";
  return { level, reason: issues.join(" · ") || "四项指标达标，仍需核实授权" };
}

export function skuIssue(sku, qty) {
  if (!sku) return "待匹配规格";
  if (sku.partial) return "规格未展开";
  if (!sku.yuan) return "单价待核";
  if (sku.stock == null) return "库存待核";
  if (sku.stock === 0) return "缺货 · 仅试算";
  return sku.stock < qty ? "库存不足" : "";
}

export function evaluate(offer, record, sale, form, freight) {
  const detail = record?.detail;
  const metrics = Object.values(detail?.evidence || {});
  const passed = metrics.filter((m) => m.passed).length;
  const score = metrics.length >= 2 ? passed * 25 : null;
  const verdict = record?.vision?.verdict || "待识别";
  const tier = detail?.tiers.find((t) => t.low <= form.qty && (!t.high || form.qty <= t.high));
  const sku = detail?.skus?.[record?.spec?.index];
  const hasSkus = !!detail?.skus?.length;
  const risk = supplierRisk(detail);
  const yuan = !tier
    ? null
    : hasSkus
      ? sku && !sku.partial
        ? detail.tiers.length > 1 && !tier.range?.length
          ? tier.yuan
          : sku.yuan
        : null
      : !tier.range?.length
        ? tier.yuan
        : null;
  // The carrier amount already includes chargeable weight. Add domestic and extra fees only once.
  const result =
    freight > 0 && Number.isFinite(form.extra) && form.extra >= 0
      ? estimate(sale, yuan, { ...form, perKg: 0, extra: form.extra + freight }, tier?.low)
      : estimate(sale, yuan, form, tier?.low);
  const margin = result?.calc?.margin;
  const issue =
    verdict === "不同"
      ? "排除不同款"
      : !detail
        ? "待采详情"
        : !tier
          ? "未达报价档"
          : hasSkus && skuIssue(sku, form.qty)
            ? skuIssue(sku, form.qty)
            : !yuan
              ? "需确认规格"
              : verdict !== "疑似同款"
                ? "待核对款式"
                : score === null || score < 75
                  ? "供应商待核实"
                  : risk.level === "高风险" || risk.reason.includes("品牌标注")
                    ? "高风险待核"
                    : margin == null
                      ? "待补全成本"
                      : margin < form.target
                        ? "利润未达标"
                        : "";
  return {
    ceiling:
      result?.calc?.profit == null
        ? null
        : Math.floor((yuan + result.calc.profit * form.rate) * 100 + 1e-8) / 100,
    sku,
    risk,
    spec: record?.spec,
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
