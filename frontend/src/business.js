export const fields = {
  purchase: "采购单价",
  freight: "头程运费",
  fulfillment: "履约配送",
  other: "其他单件成本",
  fee: "平台费率 %",
  ads: "广告占比 %",
  returns: "退货损耗率 %",
  target: "目标利润率 %",
};
export function calculate(price, c) {
  if (!c || Object.keys(fields).some((k) => !Number.isFinite(c[k]) || c[k] < 0)) return null;
  const fixed = c.purchase + c.freight + c.fulfillment + c.other;
  const rate = (c.fee + c.ads + c.returns) / 100;
  if (c.fee + c.ads + c.returns + c.target >= 100) return null;
  const up = (n) => Math.ceil(n * 100 - 1e-8) / 100;
  const profit = price > 0 ? price * (1 - rate) - fixed : null;
  return {
    profit,
    margin: profit == null ? null : (100 * profit) / price,
    breakEven: up(fixed / (1 - rate)),
    goal: up(fixed / (1 - rate - c.target / 100)),
  };
}
export function recent(value) {
  const m = String(value || "").match(/([\d,.]+)([km]?)\+?\s+bought in (?:the )?past month/i);
  if (!m) return null;
  const n = Number(m[1].replaceAll(",", "")) * ({ k: 1000, m: 1000000 }[m[2].toLowerCase()] || 1);
  return Number.isFinite(n) ? Math.floor(n) : null;
}
export function score(p) {
  if (p.rating == null || p.demand == null || p.reviews == null || !(p.price > 0)) return null;
  const demand = 50 * Math.min(1, Math.log10(1 + p.demand) / 4);
  const satisfaction = (30 * p.rating) / 5;
  const entry = 20 * Math.max(0, 1 - Math.log10(1 + p.reviews) / 5);
  return Math.round(demand + satisfaction + entry);
}
export function aggregate(items, key) {
  const groups = new Map();
  for (const p of items) {
    for (const term of new Set(key(p))) {
      if (!term) continue;
      if (!groups.has(term)) groups.set(term, []);
      groups.get(term).push(p);
    }
  }
  return Array.from(groups, ([name, rows]) => {
    const avg = (k) => {
      const arr = rows.map((p) => p[k]).filter(Number.isFinite);
      return arr.length ? arr.reduce((a, b) => a + b, 0) / arr.length : null;
    };
    return {
      name,
      rows,
      count: rows.length,
      price: avg("price"),
      rating: avg("rating"),
      sellers: new Set(rows.map((p) => p.seller).filter(Boolean)).size,
    };
  }).sort((a, b) => b.count - a.count);
}
export function words(title, size = 1) {
  const words = title.toLowerCase().match(/[a-z][a-z0-9-]+|[\u4e00-\u9fff]{2,}/g) || [];
  const skip = new Set("with and for the to of in on by or at from an as is".split(" "));
  return words
    .slice(0, words.length - size + 1)
    .map((_, i) => words.slice(i, i + size))
    .filter((a) => !a.some((w) => skip.has(w)))
    .map((a) => a.join(" "));
}
