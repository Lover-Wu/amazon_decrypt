import { screen } from "./screening.js";
import { calculate, competition } from "./business.js";
export const weights = {
  市场需求: 20,
  利润空间: 25,
  竞争环境: 15,
  需求趋势: 10,
  供应保障: 10,
  差异化: 10,
  物流便利: 5,
  风险核对: 5,
};
export const categories = [
  "高需求低竞争",
  "低成本高利润",
  "近期入库增长",
  "少评价高需求",
  "差评改进",
  "高采购价差",
  "跨站竞争差",
  "轻小高利润",
];
const clamp = (x) => Math.min(1, Math.max(0, x));
const valid = Number.isFinite;
const average = (values) => (values.length ? values.reduce((a, b) => a + b, 0) / values.length : null);
const key = (p) => JSON.stringify([p.market, p.region || ""]);
function concentration(items, field) {
  const counts = new Map();
  let total = 0,
    top = 0;
  for (const item of items) {
    const v = item[field]?.trim().toLowerCase();
    if (!v) continue;
    total++;
    counts.set(v, (counts.get(v) || 0) + 1);
    top = Math.max(top, counts.get(v));
  }
  return { total, unique: counts.size, share: total ? (100 * top) / total : null };
}
export function trend(record, today) {
  const age = (d) => (Date.parse(today) - Date.parse(d)) / 86400000;
  const days = (record?.days || []).filter((d) => age(d[0]) >= 0 && age(d[0]) <= 30);
  function change(i) {
    const entries = days.filter((d) => valid(d[i]) && d[i] >= 0);
    const a = entries[0],
      b = entries.at(-1);
    if (!a || age(b[0]) > 7 || age(a[0]) - age(b[0]) < 7 || a[i] <= 0) return null;
    return (100 * (b[i] - a[i])) / a[i];
  }
  return {
    growth: change(2),
    priceChange: change(1),
    fresh: age(record?.first) >= 0 && age(record?.first) <= 30,
  };
}
function segment(items) {
  const pressure = competition(items);
  const brand = concentration(items, "brand"),
    seller = concentration(items, "seller");
  const demands = items
    .map((p) => p.demand)
    .filter(valid)
    .sort((a, b) => b - a);
  const sum = demands.reduce((a, b) => a + b, 0);
  const bands = (field, limits) => {
    const bins = Array(limits.length + 1).fill(0);
    for (const p of items) if (valid(p[field])) bins[limits.filter((x) => p[field] >= x).length]++;
    return bins;
  };
  const mean = (k) => average(items.map((x) => x[k]).filter(valid));
  return {
    market: items[0].market,
    region: items[0].region,
    total: items.length,
    pressure,
    brand,
    seller,
    top:
      sum && demands.length >= 5 && demands.length >= items.length / 2
        ? (100 * demands.slice(0, 3).reduce((a, b) => a + b, 0)) / sum
        : null,
    demandCount: demands.length,
    priceBands: bands("price", [10, 25, 50, 100]),
    reviewBands: bands("reviews", [50, 200, 1000]),
    growth: mean("growth"),
    priceChange: mean("priceChange"),
    growing: items.filter((x) => valid(x.growth)).length,
    prices: items.filter((x) => valid(x.priceChange)).length,
    newCount: items.filter((x) => x.fresh).length,
  };
}
export function rank(
  items,
  {
    costs = {},
    quotes = /** @type {{name:string, product:string}[]} */ ([]),
    records = {},
    plans = {},
    risk = {},
    screening = undefined,
    pairs = {},
    today = new Date().toISOString().slice(0, 10),
  } = {},
) {
  const vendors = new Map();
  for (const q of quotes) {
    if (!vendors.has(q.product)) vendors.set(q.product, new Set());
    vendors.get(q.product).add(q.name.trim().toLowerCase());
  }
  const bins = new Map(),
    byId = new Map();
  for (const item of items) {
    const row = { ...item, ...trend(records[item.id], today) };
    if (!bins.has(key(row))) bins.set(key(row), []);
    bins.get(key(row)).push(row);
    byId.set(row.id, row);
  }
  const groups = new Map([...bins].map(([k, rows]) => [k, segment(rows)]));
  const gaps = new Set();
  for (const [pair, state] of Object.entries(pairs)) {
    if (state !== "已确认") continue;
    const ps = JSON.parse(pair).map((id) => byId.get(id));
    const a = ps.find((p) => p?.market === "Amazon US"),
      w = ps.find((p) => p?.market === "Walmart");
    if (a && w && a.region === w.region && a.demand >= 500) {
      const pa = groups.get(key(a)).pressure.value,
        pw = groups.get(key(w)).pressure.value;
      if (pa != null && pw != null && pa - pw >= 15) gaps.add(w.id);
    }
  }
  const rows = [...byId.values()].map((p) => {
    const c = costs[p.id],
      calc = calculate(p.price, c);
    const profit = calc?.profit ?? null,
      margin = calc?.margin ?? null;
    const g = groups.get(key(p)),
      pressure = g.pressure.value;
    const vendorCount = vendors.get(p.id)?.size || 0,
      record = records[p.id],
      topic = record?.topic;
    const plan = plans[p.id],
      weight = plan?.kg,
      volume = plan?.length * plan?.width * plan?.height;
    const light = weight > 0 && volume > 0 ? Math.max(weight, volume / 5000) : null;
    const audit = screening ? screen(p, screening) : null;
    const review = risk[p.id] === "高风险" ? "高风险" : audit?.pending ? "未核对" : risk[p.id] || "未核对",
      blocked = review === "高风险" || !!audit?.blocked;
    const ratios = {
      市场需求: valid(p.demand) ? clamp(Math.log10(1 + p.demand) / 4) : null,
      利润空间: valid(margin) ? clamp(margin / 40) : null,
      竞争环境: pressure == null ? null : 1 - pressure / 100,
      需求趋势: valid(p.growth) ? clamp(0.5 + p.growth / 100) : null,
      供应保障: vendorCount ? clamp(vendorCount / 3) : null,
      差异化: record?.negative >= 3 ? (topic?.[1] >= 2 ? topic[1] / record.negative : 0) : null,
      物流便利: light == null ? null : clamp((3 - light) / 2.5),
      风险核对: review === "未核对" ? null : review === "已核对" ? 1 : 0,
    };
    let coverage = 0,
      points = 0;
    const parts = Object.entries(weights).map(([name, max]) => {
      const ratio = ratios[name];
      if (ratio != null) {
        coverage += max;
        points += ratio * max;
      }
      return { name, max, points: ratio == null ? null : Math.round(ratio * max * 10) / 10 };
    });
    const score = blocked || !coverage ? null : Math.round(points);
    const tags = [];
    if (!blocked && !(profit != null && profit <= 0)) {
      if (p.demand >= 500 && pressure != null && pressure < 40) tags.push(categories[0]);
      if (margin >= 25 && c?.purchase > 0 && c.purchase <= 10) tags.push(categories[1]);
      if (p.fresh && p.growth >= 25 && p.demand >= 100) tags.push(categories[2]);
      if (valid(p.reviews) && p.reviews < 100 && p.demand >= 500) tags.push(categories[3]);
      if (record?.negative >= 3 && topic?.[1] >= 2 && topic[1] / record.negative >= 0.4)
        tags.push(categories[4]);
      if (c?.purchase > 0 && p.price >= 3 * c.purchase) tags.push(categories[5]);
      if (gaps.has(p.id)) tags.push(categories[6]);
      if (light != null && light <= 1 && margin >= 25) tags.push(categories[7]);
    }
    return {
      ...p,
      score,
      parts,
      coverage,
      profit,
      margin,
      tags,
      audit,
      blocked,
      review,
      pressure,
      vendorCount,
      topic,
      negative: record?.negative,
      light,
      purchase: c?.purchase,
    };
  });
  return { rows, groups: [...groups.values()] };
}
export function sortRows(a, b, field) {
  if (a.blocked !== b.blocked) return Number(a.blocked) - Number(b.blocked);
  const left = a[field],
    right = b[field];
  if (!valid(left) || !valid(right)) return Number(valid(right)) - Number(valid(left));
  return (
    (field === "price" ? left - right : right - left) ||
    (b.profit ?? -Infinity) - (a.profit ?? -Infinity) ||
    0
  );
}
