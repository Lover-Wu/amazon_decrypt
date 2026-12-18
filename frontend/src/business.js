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

// A sample-level indicator, never a search-volume or sales estimate.
export function competition(rows) {
  const counts = rows
    .map((p) => p.reviews)
    .filter(Number.isFinite)
    .sort((a, b) => a - b);
  const known = rows.filter((p) => p.seller);
  const shops = new Map();
  for (const p of known) {
    const key = p.market + "/" + p.seller;
    shops.set(key, (shops.get(key) || 0) + 1);
  }
  const n = counts.length,
    median = n ? (counts[Math.floor(n / 2)] + counts[Math.floor((n - 1) / 2)]) / 2 : null;
  const share = known.length ? (100 * Math.max(...shops.values())) / known.length : null;
  const enough = rows.length >= 3 && n >= Math.max(3, rows.length / 2) && known.length >= rows.length / 2;
  const value = enough ? Math.round(70 * Math.min(Math.log10(1 + median) / 4, 1) + 0.3 * share) : null;
  return {
    n,
    median,
    share,
    known: known.length,
    value,
    label: value == null ? "样本不足" : value >= 70 ? "较高" : value >= 40 ? "中等" : "较低",
  };
}
export function offers(current, all, quotes, qty) {
  if (!current || !Number.isInteger(qty) || qty <= 0) return [];
  const tokenize = (s) =>
    new Set(words(s).filter((v) => !["new", "pack", "pro", "black", "white"].includes(v)));
  const wanted = tokenize(current.title);
  const out = [];
  for (const q of quotes) {
    const original = all.find((p) => p.id === q.product);
    const direct = current.id === q.product;
    const terms = tokenize((original?.title || "") + " " + (q.tags || ""));
    const common = Array.from(wanted).filter((w) => terms.has(w));
    const tagged = (q.tags || "")
      .split(/[,，、]/)
      .map((t) => t.trim().toLowerCase())
      .filter((t) => t.length >= 2 && current.title.toLowerCase().includes(t));
    if (!direct && common.length < 2 && !tagged.length) continue;
    const amount = Math.max(qty, q.moq);
    out.push({
      ...q,
      source: original?.asin,
      unit: q.price + q.freight,
      amount,
      budget: amount * (q.price + q.freight),
      direct,
      reason: direct ? "本品报价" : [...new Set([...tagged, ...common])].slice(0, 4).join(" · "),
    });
  }
  return out.sort((a, b) => a.budget - b.budget || a.days - b.days);
}
