import { aliases, library, key, type Product } from "./model";
import { searchText, priceNumber, productTitle } from "./shared.js";
import { recent } from "./business.js";
export type Item = {
  id: string;
  asin: string;
  market: string;
  region: string;
  title: string;
  seller: string;
  brand: string;
  price: number | null;
  rating: number | null;
  reviews: number | null;
  demand: number | null;
  image?: string;
  facts?: Record<string, string>;
  source?: string;
  url?: string;
  listed?: string;
  location_note?: string;
  keyword?: string;
  store?: string;
  original?: Product;
  updated?: string;
};
export function catalogItems(external: Item[]): Item[] {
  return [
    ...library.value.products
      .filter((p) => !p.demo)
      .map((p) => {
        const f = p.product_details?.["商品概览"] || {};
        return {
          id: key(p),
          asin: p.asin,
          region: p.region || "",
          market: p.market || "Amazon US",
          title: productTitle(p),
          keyword: library.value.batches.find((b) => b.id === p.batch)?.keyword,
          seller: String(f["卖家"] || ""),
          brand: String(f["品牌店铺"] || ""),
          rating: p.rating ?? null,
          price: priceNumber(p),
          reviews: p.rating_count ?? p.review_count ?? p.feedback_count ?? null,
          demand: recent(f["近期购买"]),
          original: p,
        };
      }),
    ...external,
  ];
}
export function matchItems(items: Item[], query: string) {
  const term = searchText(query);
  let translated = term;
  for (const alias of Object.keys(aliases.value).sort((a, b) => b.length - a.length))
    translated = translated.replaceAll(alias, " " + aliases.value[alias] + " ");
  const alternatives = [term, searchText(translated)].filter(Boolean).map((q) => q.split(/\s+/));
  return items.filter((p) => {
    const text = searchText([p.asin, p.seller, p.title, p.brand, p.keyword].join(" "));
    return !term || alternatives.some((parts) => parts.every((w) => text.includes(w)));
  });
}
