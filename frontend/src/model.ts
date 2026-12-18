import { computed, ref } from "vue";
import { priceNumber, productTitle, searchText } from "./shared.js";

export type Product = {
  asin: string;
  parent_asin?: string;
  seller_id?: string;
  variants?: { asin: string; options: Record<string, string>; price?: string; current?: boolean }[];
  title?: string;
  search_title?: string;
  price?: string;
  price_source?: string;
  price_note?: string;
  rating?: number;
  rating_count?: number;
  review_count?: number;
  feedback_count?: number;
  region?: string;
  batch?: string;
  market?: string;
  observed?: string;
  status?: string;
  demo?: boolean;
  reason?: string;
  images?: string[];
  bullet_points?: string[];
  description?: string;
  product_details?: Record<string, any>;
  sales_ranks?: { rank: number; category: string }[];
};
export type Report = {
  asins?: string[];
  auto_analyze?: boolean;
  keyword: string;
  products: Product[];
  workspace_id?: string;
  delivery?: { postal_code: string };
  generated_at?: string;
  details_at?: string;
  demo?: boolean;
  search_note?: string;
  search_keyword?: string;
  steps?: string[];
  screenshots?: string[];
  detail_stop?: string;
  search_error?: string;
  requested_count?: number;
};
export type Batch = {
  id: string;
  keyword: string;
  size: number;
  region: string;
  collected: string;
  origin: string;
};
export type Task = {
  asins: string[];
  processed: number | null;
  pause: number;
  id: string;
  keyword: string;
  started: string;
  region: string;
  target: number;
  state: string;
  batch: string;
  steps: string[];
  screenshots: string[];
};
export type Analysis = {
  model: string;
  count: number;
  analyzed_count?: number;
  summary: string;
  notes?: string[];
  findings: { title: string; detail: string; asins: string[] }[];
};
export type Archive = {
  products: Product[];
  batches: Batch[];
  tasks: Task[];
  analyses: { id: string; batch: string; payload: Analysis; question: string; created: string }[];
};
export const key = (p: Product) => [p.market || "Amazon US", p.region || "", p.asin].join("/");
export const dateText = (d?: string) =>
  d && !isNaN(Date.parse(d))
    ? new Date(d).toLocaleString("zh-CN", {
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "时间未记录";
export const counts = (p: Product) =>
  [
    p.rating_count != null && p.rating_count.toLocaleString() + " 条评分",
    p.review_count != null && p.review_count.toLocaleString() + " 条评论",
    p.feedback_count != null &&
      ![p.review_count, p.rating_count].includes(p.feedback_count) &&
      p.feedback_count.toLocaleString() + " 条评价",
  ].filter(Boolean);
export const library = ref<Archive>({ products: [], batches: [], tasks: [], analyses: [] });
export const error = ref("");
export async function api(path: string, data?: unknown) {
  const res = await fetch(
    "/api/" + path,
    data
      ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) }
      : {},
  );
  if (!res.ok) throw Error((await res.json().catch(() => ({}))).error || "请求失败，请检查本地服务");
  return path === "excel" ? res.blob() : res.json();
}
export async function reload() {
  library.value = await api("library");
}
export const aliases = ref<Record<string, string>>({});
export const defaults = {
  text: "",
  field: "all",
  min: "",
  max: "",
  rating: "",
  region: "",
  rank: "",
  status: "",
  reviews: "",
  sort: "",
  brand: "",
};
export const filter = ref({ ...defaults });
export function filtered(items: Product[]) {
  const f = filter.value;
  let term = searchText(f.text);
  for (const alias of Object.keys(aliases.value).sort((a, b) => b.length - a.length)) {
    term = term.replaceAll(alias, " " + aliases.value[alias] + " ");
  }
  const hits = items.filter((p) => {
    const price = priceNumber(p);
    if ((f.region && f.region !== p.region) || (f.status && f.status !== p.status)) return false;
    if (
      (f.min !== "" && (price == null || price < +f.min)) ||
      (f.max !== "" && (price == null || price > +f.max))
    )
      return false;
    if (
      (f.rating && (p.rating ?? -1) < +f.rating) ||
      (f.rank && (p.sales_ranks?.[0]?.rank ?? Infinity) > +f.rank)
    )
      return false;
    if (f.reviews !== "" && (p.rating_count ?? p.feedback_count ?? Infinity) > +f.reviews) return false;
    if (
      f.brand &&
      !searchText(
        p.product_details?.["商品概览"]?.Brand || p.product_details?.["Item details"]?.Brand || "",
      ).includes(searchText(f.brand))
    )
      return false;
    if (!f.text) return true;
    const fields: Record<string, string> = {
      title: productTitle(p) + " " + p.asin,
      details: JSON.stringify([p.description, p.bullet_points, p.product_details]),
      rank: JSON.stringify(p.sales_ranks || []),
    };
    const text = searchText(fields[f.field] || Object.values(fields).join(" "));
    return [searchText(f.text), searchText(term)].some((q) =>
      q.split(" ").every((word) => text.includes(word)),
    );
  });
  if (f.sort === "rating") hits.sort((a, b) => (b.rating ?? 0) - (a.rating ?? 0));
  if (f.sort === "asc" || f.sort === "desc") {
    const sign = f.sort === "asc" ? 1 : -1;
    hits.sort((a, b) => sign * ((priceNumber(a) ?? sign * Infinity) - (priceNumber(b) ?? sign * Infinity)));
  }
  return hits;
}
export const prices = computed(() =>
  library.value.products.map(priceNumber).filter((v): v is number => v != null),
);
export function download(blob: Blob, name: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1500);
}
