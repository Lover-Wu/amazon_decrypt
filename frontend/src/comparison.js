import { calculate } from "./business.js";

export const labels = {
  brand: "品牌",
  model: "型号",
  code: "UPC / EAN / GTIN",
  size: "商品尺寸",
  spec: "关键规格",
  pack: "包装件数",
  image: "公开主图 URL",
};
export function facts(p) {
  const fields = p.original?.product_details || {};
  const pairs = [fields, ...Object.values(fields)].flatMap((o) =>
    o && typeof o === "object" ? Object.entries(o) : [],
  );
  const get = (re) => String(pairs.find(([k, v]) => re.test(k) && typeof v !== "object")?.[1] || "");
  const t = p.title;
  const model = t.match(
    /\b(?=[a-z0-9-]*[a-z])(?=[a-z0-9-]*\d)(?!\d+(?:gb|tb|mm|mah|hz|pack|inch|pcs|kg|cm|oz|ml|w)\b)[a-z0-9][a-z0-9-]{2,}\b/i,
  );
  return {
    brand: get(/^(brand( name)?|品牌)$/i) || p.brand || "",
    model: get(/^(item model number|model( number| name)?|型号)$/i) || model?.[0] || "",
    code: get(/^(upc|ean|gtin|商品条码)$/i) || t.match(/\b(?:UPC|EAN|GTIN)[:\s]+(\d{8,14})\b/i)?.[1] || "",
    size:
      get(/^(product dimensions|size|尺寸)$/i) ||
      t.match(/\d+(?:\.\d+)?(?:\s*[x×]\s*\d+(?:\.\d+)?){1,2}\s*(?:inches|in|cm|mm)\b/i)?.[0] ||
      "",
    spec:
      get(/^(capacity|memory storage capacity|容量)$/i) || t.match(/\b\d+\s*(?:gb|tb|mah|ml)\b/i)?.[0] || "",
    pack:
      get(/^(number of items|item package quantity|包装件数)$/i) ||
      t.match(/(?:pack of\s*|包装数量[:： ]*)(\d+)/i)?.[1] ||
      t.match(/(\d+)[ -]?(?:pack|pcs|件装)/i)?.[1] ||
      "",
    image: p.original?.images?.[0] || p.image || "",
    ...p.facts,
  };
}
const clean = (v) =>
  String(v || "")
    .toLowerCase()
    .normalize("NFKC")
    .replace(/[\s-]/g, "");
export function evidence(a, b, left, right, visual = {}) {
  const same = [],
    conflicts = [];
  let points = 0;
  for (const [key, weight] of Object.entries({
    code: 65,
    model: 35,
    brand: 10,
    size: 8,
    spec: 12,
    pack: 8,
  })) {
    let x = clean(left[key]),
      y = clean(right[key]);
    if (!x || !y) continue;
    if (key === "code") {
      if (![x, y].every((v) => /^(?:\d{8}|\d{12,14})$/.test(v))) continue;
      x = x.padStart(14, "0");
      y = y.padStart(14, "0");
    }
    if (x === y) {
      same.push(labels[key]);
      points += weight;
    } else conflicts.push(labels[key]);
  }
  const tokens = (t) => new Set(t.toLowerCase().match(/[a-z0-9]{3,}|[\u4e00-\u9fff]{2,}/g) || []);
  const l = tokens(a.title),
    r = tokens(b.title),
    common = [...l].filter((x) => r.has(x));
  const overlap = common.length / Math.max(1, l.size + r.size - common.length);
  if (common.length) same.push("标题 " + Math.round(overlap * 100) + "%");
  points += overlap * 20;
  if (visual.sim != null) points += Math.max(0, visual.sim - 50) * 0.3;
  if (visual.verdict === "疑似同款") points += 20;
  if (visual.verdict === "不同") conflicts.push("视觉");
  return { same, conflicts, score: conflicts.length ? 0 : Math.min(100, Math.round(points)) };
}

export const logistics = {
  yuan: "每销售包装采购 ¥",
  fx: "人民币 / 美元",
  shipping: "单件头程 ¥",
  loss: "采购损耗 %",
  sample: "样品分摊 ¥",
  packing: "包装 ¥",
  length: "长 cm",
  width: "宽 cm",
  height: "高 cm",
  kg: "实重 kg",
  days: "库存天数",
  capital: "年资金成本 %",
  cycle: "占款天数",
};
export const charges = {
  fee: "平台佣金 %",
  ads: "广告 %",
  returns: "退货损耗 %",
  target: "目标利润率 %",
  tax: "进口税率 %",
  storage: "仓储 $/m³/月",
  other: "其他 $",
  divisor: "体积系数 cm³/kg",
  base: "首重 / 固定履约 $",
  included: "首重 kg",
  step: "续重步长 kg",
  extra: "每步续重 $",
};
export const shocks = {
  discount: "降价 %",
  freightUp: "头程上涨 %",
  adsUp: "广告增加百分点",
  fxDown: "人民币/美元下降 %",
};
export const defaults = (keys) => Object.fromEntries(Object.keys(keys).map((k) => [k, 0]));
export function estimate(price, p, t, s = {}) {
  const shock = { ...defaults(shocks), ...s };
  if (
    ![
      ...Object.keys(logistics).map((k) => p[k]),
      ...Object.keys(charges).map((k) => t[k]),
      ...Object.values(shock),
    ].every((v) => Number.isFinite(v) && v >= 0)
  )
    return null;
  const fx = p.fx * (1 - shock.fxDown / 100);
  if (!(fx > 0 && p.yuan > 0 && p.loss < 100 && shock.discount < 100 && price > 0)) return null;
  const cm = p.length * p.width * p.height;
  if ((t.storage * p.days && !cm) || (t.extra && (!t.step || !p.kg || !cm || !t.divisor))) return null;
  const billed = Math.max(p.kg, t.divisor ? cm / t.divisor : 0);
  const fulfillment =
    t.base + (t.extra ? Math.ceil(Math.max(0, billed - t.included) / t.step - 1e-9) * t.extra : 0);
  const purchase = (p.yuan / (1 - p.loss / 100) + p.sample + p.packing) / fx;
  const freight = (p.shipping * (1 + shock.freightUp / 100)) / fx;
  const duty = ((p.yuan / fx) * t.tax) / 100;
  const storage = ((cm / 1e6) * t.storage * p.days) / 30;
  const interest = ((((purchase + freight + duty) * p.capital) / 100) * p.cycle) / 365;
  const cost = {
    purchase,
    freight,
    fulfillment,
    other: t.other + duty + storage + interest,
    fee: t.fee,
    ads: t.ads + shock.adsUp,
    returns: t.returns,
    target: t.target,
  };
  const sale = price * (1 - shock.discount / 100);
  if (![sale, billed, ...Object.values(cost)].every(Number.isFinite)) return null;
  const result = calculate(sale, cost);
  return result
    ? {
        ...result,
        cost,
        sale,
        billed,
        duty,
        storage,
        interest,
        variable: (sale * (cost.ads + cost.fee + cost.returns)) / 100,
      }
    : null;
}
export function scenarios(price, p, t, s) {
  return [
    ["正常", {}],
    ["降价", { discount: s.discount }],
    ["头程上涨", { freightUp: s.freightUp }],
    ["广告上涨", { adsUp: s.adsUp }],
    ["汇率变化", { fxDown: s.fxDown }],
    ["组合压力", s],
  ].map(([name, shock]) => ({ name, result: estimate(price, p, t, shock) }));
}
