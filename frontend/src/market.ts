import type { Product } from "./model";
import { priceNumber } from "./shared.js";

export const colors = ["#0c8566", "#4776bc", "#db953e", "#9467bc", "#279fa8", "#ce6974", "#82958f"];
export const percent = (n: number, total: number) =>
  total ? Number(((100 * n) / total).toFixed(1)) + "%" : "—";
export const usd = (n: number | null) =>
  n == null ? "—" : n.toLocaleString("en-US", { style: "currency", currency: "USD" });
export function brand(p: Product) {
  const details = p.product_details || {};
  for (const fields of Object.values(details)) {
    if (!fields || typeof fields !== "object") continue;
    for (const key of ["Brand", "品牌", "Brand Name"]) {
      const name = fields[key];
      if (typeof name === "string" && name.trim()) return name.trim().replace(/\s+/g, " ");
    }
  }
  return "";
}
export function brandGroups(items: Product[]) {
  const groups = new Map<string, { name: string; products: Product[] }>();
  for (const item of items) {
    const label = brand(item);
    const id = label.toLowerCase();
    if (!groups.has(id)) groups.set(id, { name: label || "未识别", products: [] });
    groups.get(id)!.products.push(item);
  }
  return [...groups.values()].sort((a, b) => b.products.length - a.products.length);
}
export function median(values: number[]) {
  const sorted = [...values].sort((a, b) => a - b),
    n = sorted.length;
  return n ? (sorted[(n - 1) >> 1] + sorted[n >> 1]) / 2 : null;
}
export function quote(p: Product) {
  const n = priceNumber(p);
  return n != null && Number.isFinite(n) && n > 0 ? n : null;
}
export function priceBands(items: Product[], width = 0) {
  const priced = items.flatMap((p) => {
    const value = quote(p);
    return value == null ? [] : [{ p, value }];
  });
  if (!priced.length) return [];
  const values = priced.map((x) => x.value);
  const span = Math.max(...values) - Math.min(...values);
  const raw = span ? span / 6 : Math.max(...values) / 5;
  const scale = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = width || Math.max(1, [1, 2, 2.5, 5, 10].find((n) => n * scale >= raw)! * scale);
  const groups = new Map<number, Product[]>();
  for (const { p, value } of priced) {
    const low = Math.floor(value / step) * step;
    if (!groups.has(low)) groups.set(low, []);
    groups.get(low)!.push(p);
  }
  return [...groups]
    .sort(([a], [b]) => a - b)
    .map(([low, products]) => ({ low, high: low + step, products }));
}
export function ranks(p: Product) {
  return (p.sales_ranks || []).filter(
    (r) => typeof r?.category === "string" && r.category.trim() && Number.isInteger(r.rank) && r.rank > 0,
  );
}
export function competition(
  items: Product[],
  threshold: number,
  field: "rating_count" | "review_count" = "rating_count",
) {
  const identified = items.filter((p) => brand(p));
  const brands = brandGroups(identified);
  const rated = items.filter((p) => Number.isSafeInteger(p[field]) && p[field]! >= 0);
  const strong = rated.filter((p) => p[field]! >= threshold);
  const total = identified.length;
  const leader = brands[0];
  const top = leader?.products.length || 0;
  return {
    total,
    top,
    leader,
    rated,
    strong,
    ratingMedian: median(rated.map((p) => p[field]!)),
    hhi: total
      ? Math.round(brands.reduce((sum, g) => sum + ((100 * g.products.length) / total) ** 2, 0))
      : null,
  };
}
