import { screen } from "./screening.js";
import { rank } from "./selection.js";
import { estimate, facts } from "./comparison.js";
import { matchEvidence, csv } from "./matching.js";
import { supplierRisk, skuIssue } from "./batch.js";

export const stages = {
  terms: "AI 生成关键词",
  trends: "Google Trends 热度",
  search: "多站采集",
  rank: "去重与市场评分",
  expand: "AI 生成采购词",
  supply: "1688 找货",
  detail: "采集规格与阶梯价",
  vision: "AI 视觉核对",
  spec: "AI 匹配 SKU",
  evaluate: "核价与利润测算",
};
export const aiSteps = ["terms", "expand", "vision", "spec"];
export function createJob(config) {
  return {
    config: JSON.parse(JSON.stringify(config)),
    created: new Date().toISOString(),
    calls: 0,
    elapsed: 0,
    done: 0,
    queue: [{ kind: "terms" }],
    hits: [],
    log: [],
    products: [],
    filtered: [],
    results: [],
    offers: [],
    status: "待运行",
  };
}
export function limitReason(job) {
  if (!job.queue.length) return "";
  if (job.elapsed >= job.config.minutes * 60000) return "已达时长上限";
  if (aiSteps.includes(job.queue[0].kind) && job.calls >= job.config.maxCalls) return "已达 AI 次数上限";
  return "";
}
const unbranded = (v) => /^(generic|no brand|unbranded|无品牌|无牌|中性)$/i.test(v?.trim() || "");
function packaging(item, plan, config) {
  const saved = plan?.input;
  const info = Object.values(item.original?.product_details || {}).flatMap((o) =>
    o && typeof o === "object" ? Object.entries(o) : [],
  );
  const raw = String(
    info.find(([k]) => /^(Package Weight|Shipping Weight|包装重量|商品包装重量)$/i.test(k))?.[1] || "",
  );
  const m = raw.match(/^([\d.]+)\s*(kilograms?|kg|grams?|g|pounds?|lbs?|ounces?|oz|千克|克)$/i);
  const kg = m
    ? Number(m[1]) *
      (/^(g|grams?|克)$/i.test(m[2])
        ? 0.001
        : /^(lbs?|pounds?)$/i.test(m[2])
          ? 0.45359237
          : /^(oz|ounces?)$/i.test(m[2])
            ? 0.02834952
            : 1)
    : 0;
  const dims = saved?.length > 0 && saved.width > 0 && saved.height > 0;
  const measured = saved?.kg > 0 ? saved.kg : kg;
  return {
    kg: measured || config.kg,
    length: dims ? saved.length : config.length,
    width: dims ? saved.width : config.width,
    height: dims ? saved.height : config.height,
    assumed: !measured || !dims,
    weightKnown: !!measured,
  };
}
export function shortlist(job, items, inputs) {
  const c = job.config,
    seen = new Set(),
    list = [];
  const ids = new Set(job.hits.map((h) => JSON.stringify([h.market, h.region, h.asin])));
  for (const p of items) {
    if (!ids.has(JSON.stringify([p.market, p.region, p.asin])) || seen.has(p.id)) continue;
    seen.add(p.id);
    list.push(p);
  }
  const { rows, groups } = rank(list, inputs);
  job.groups = groups;
  job.sample = list.length;
  const chosen = [];
  const pairs = inputs.pairs || {};
  job.confirmedPairs = Object.keys(pairs).filter(
    (k) => pairs[k] === "已确认" && JSON.parse(k).every((id) => seen.has(id)),
  );
  for (const p of rows.sort(
    (a, b) => (b.score ?? -1) - (a.score ?? -1) || (b.demand ?? 0) - (a.demand ?? 0),
  )) {
    const pack = packaging(p, inputs.plans?.[p.id], c);
    const brand = facts(p).brand;
    const why = p.blocked
      ? "高风险"
      : !(p.price > 0)
        ? "缺美元售价"
        : p.price < c.min || p.price > c.max
          ? "售价超范围"
          : c.rating > 0 && !(p.rating >= c.rating)
            ? "评分不足或未知"
            : c.demand > 0 && !(p.demand >= c.demand)
              ? "购买提示不足或未知"
              : c.exclude && brand && !unbranded(brand)
                ? "排除品牌"
                : pack.kg > c.maxKg
                  ? "超重"
                  : chosen.length >= c.candidates
                    ? "超出研究名额"
                    : "";
    if (why) {
      job.filtered.push({
        market: p.market,
        asin: p.asin,
        reason:
          p.blocked && p.audit?.flags.length
            ? why + " · " + p.audit.flags.map((f) => f.name).join("、")
            : why,
      });
      continue;
    }
    const { market, asin, region, id, title, price, score, coverage, demand, pressure, url } = p;
    chosen.push({
      market,
      asin,
      region,
      id,
      title,
      price,
      score,
      coverage,
      demand,
      pressure,
      pack,
      audit: p.audit
        ? {
            pending: p.audit.pending,
            names: p.audit.flags.map((f) => f.name),
            evidence: p.audit.flags.map((f) => JSON.stringify([f.name, f.evidence])),
            watch: inputs.screening.watch,
          }
        : null,
      brand,
      url: url || "https://www.amazon.com/dp/" + encodeURIComponent(asin),
    });
  }
  job.products = chosen;
  return chosen.map((_, i) => ({ kind: "expand", i }));
}
export function assess(p, o, record, c) {
  const { detail: d, vision, spec } = record;
  const sku = d?.skus?.[spec?.index];
  const tier = d?.tiers?.find((t) => t.low <= c.qty && (!t.high || t.high >= c.qty));
  const matching = matchEvidence(p.title, o, record),
    risk = supplierRisk(d);
  const yuan = sku?.yuan || (!d?.skus?.length && tier && !tier.range?.length ? tier.yuan : null);
  const rule = c.fees[p.market];
  const volume = p.pack.length * p.pack.width * p.pack.height;
  const billed =
    Math.ceil(Math.max(c.minimum, c.qty * p.pack.kg, (c.qty * volume) / c.divisor) / c.step - 1e-9) * c.step;
  const shipping = billed * c.perKg + c.domestic + c.extra;
  const calc = yuan
    ? estimate(p.price, { ...c.cost, ...p.pack, fx: c.fx, yuan, shipping: shipping / c.qty }, rule)
    : null;
  const budget = calc
    ? Math.ceil((calc.cost.purchase + calc.cost.freight + calc.duty) * c.fx * c.qty * 100 - 1e-7) / 100
    : null;
  const issues = [];
  if (p.audit) {
    const extra = screen(p, { watch: p.audit.watch }, d).flags.filter(
      (f) => !p.audit.evidence?.includes(JSON.stringify([f.name, f.evidence])),
    );
    const pending = [...(p.audit.pending ? p.audit.names : []), ...extra.map((f) => f.name)];
    if (pending.length) issues.push("合规待核：" + pending.join("、"));
  }
  if (!o.vendor && !d?.vendor) issues.push("供应商名称待核");
  if (!d) issues.push("缺详情");
  if (!tier || o.moq > c.qty) issues.push("未达采购档位");
  if (skuIssue(sku, c.qty)) issues.push(skuIssue(sku, c.qty));
  if (tier && sku?.yuan && !tier.range?.length && tier.yuan !== sku.yuan) issues.push("档位与规格价不同");
  if (vision?.verdict !== "疑似同款" || matching.points < 75 || matching.blocked) issues.push("同款证据不足");
  if (risk.level !== "较低风险") issues.push("供应商待核");
  if (
    c.exclude &&
    (!unbranded(p.brand) || !unbranded(d?.attributes?.match(/(?:^|\n)\s*品牌\s+([^\n]+)/)?.[1]))
  )
    issues.push("品牌待核");
  if (!p.pack.weightKnown) issues.push("重量待核");
  if (!(calc?.profit > 0 && calc.margin >= c.margin && calc.profit >= c.profit))
    issues.push(calc ? "利润未达标" : "成本不完整");
  if (budget > c.budget) issues.push("单批超预算");
  return {
    p,
    offer: o.id,
    link: o.url,
    vendor: d?.vendor || o.vendor,
    sku: sku?.name,
    stock: sku?.stock,
    yuan,
    billed,
    shipping,
    budget,
    profit: calc?.profit,
    margin: calc?.margin,
    breakEven: calc?.breakEven,
    score: matching.points,
    reason: matching.reason,
    verdict: vision?.verdict,
    visual: vision?.reason,
    specReason: spec?.reason,
    risk: risk.level,
    riskNote: risk.reason,
    issues,
    at: d?.at,
    unit: tier?.unit,
  };
}
export function allocate(job) {
  const seen = new Set(),
    supply = new Set(),
    rows = [];
  let total = 0;
  for (const row of [...job.results].sort((a, b) => (b.profit ?? -Infinity) - (a.profit ?? -Infinity))) {
    let reason = row.excluded ? "人工排除" : row.issues.join(" · ");
    if (!reason) {
      if (seen.has(row.p.id)) reason = "同商品备选";
      else if (
        Array.from(seen).some((id) => job.confirmedPairs?.includes(JSON.stringify([row.p.id, id].sort())))
      )
        reason = "已确认同款备选";
      else if (supply.has(row.offer)) reason = "同货源已选，避免重复采购";
      else if (total + Math.round(row.budget * 100) > Math.round(job.config.budget * 100))
        reason = "剩余预算不足";
      else {
        total += Math.round(row.budget * 100);
        seen.add(row.p.id);
        supply.add(row.offer);
      }
    }
    rows.push({ ...row, reasonText: reason || "候选", selected: !reason });
  }
  return { rows: rows.sort((a, b) => Number(b.selected) - Number(a.selected)), total: total / 100 };
}
export function exportList(job, only) {
  const headers = [
    "状态",
    "平台",
    "编号",
    "邮编",
    "商品",
    "原页",
    "售价 USD",
    "选品分",
    "竞争分",
    "供应商",
    "1688",
    "SKU",
    "单位",
    "库存",
    "采购量",
    "报价 CNY",
    "头程 CNY/批",
    "预算 CNY",
    "单件利润 USD",
    "利润率 %",
    "保本售价 USD",
    "匹配分",
    "匹配依据",
    "视觉判断",
    "视觉依据",
    "规格依据",
    "风险",
    "风险依据",
    "包装依据",
    "报价时间",
    "费用来源",
  ];
  return csv([
    headers,
    ...allocate(job)
      .rows.filter((r) => !only || r.selected)
      .map((r) => [
        r.reasonText,
        r.p.market,
        r.p.asin,
        r.p.region,
        r.p.title,
        r.p.url,
        r.p.price,
        r.p.score,
        r.p.pressure,
        r.vendor,
        r.link,
        r.sku,
        r.unit,
        r.stock,
        job.config.qty,
        r.yuan,
        r.shipping?.toFixed(2),
        r.budget,
        r.profit?.toFixed(2),
        r.margin?.toFixed(2),
        r.breakEven,
        r.score,
        r.reason,
        r.verdict,
        r.visual,
        r.specReason,
        r.risk,
        r.riskNote,
        r.p.pack.assumed ? "含预设值" : "商品记录",
        r.at,
        job.config.fees[r.p.market].source,
      ]),
  ]);
}
export async function advance(job, api, inventory) {
  const step = job.queue[0],
    { kind, i, n } = step,
    c = job.config,
    p = job.products[i],
    o = job.offers[n];
  const request = (action, more = {}) => api("sourcing", { action, product: p.id, id: o?.id, ...more });
  const next = (kind, extra = {}) => [{ kind, i, n, ...extra }];
  switch (kind) {
    case "terms": {
      const data = await api("business", {
        action: "workflow_terms",
        text: c.category,
        min: c.min,
        max: c.max,
        exclude: c.exclude,
      });
      job.terms = data.queries.slice(0, c.words);
      return [
        ...(c.google ? [{ kind: "trends" }] : []),
        ...job.terms.flatMap((query) => c.sites.map((market) => ({ kind: "search", query, market }))),
        { kind: "rank" },
      ];
    }
    case "trends": {
      job.google = await api("google-trends", { query: job.terms[0], window: "today 12-m" });
      return [];
    }
    case "search": {
      const result = await api("channels", {
        query: step.query,
        market: step.market,
        region: c.zip,
        limit: c.limit,
        store: "",
      });
      if (result.paused) throw Error("采集暂停，请先处理任务中心的验证或续采");
      for (const asin of result.codes) job.hits.push({ market: step.market, region: result.region, asin });
      return [];
    }
    case "rank": {
      const { items, inputs } = await inventory();
      return shortlist(job, items, inputs);
    }
    case "expand": {
      const res = await api("business", { action: "workflow_supply", text: p.title.slice(0, 500) });
      p.terms = res.queries;
      return next("supply", { attempt: 0 });
    }
    case "supply": {
      const res = await request("append", { term: p.terms[step.attempt], limit: Math.min(c.offers * 3, 30) });
      if (!res.items.length) throw Error("没有找到货源");
      const unique = [...new Map(res.items.map((x) => [x.id, x])).values()];
      return unique
        .sort((a, b) => matchEvidence(p.title, b, {}).points - matchEvidence(p.title, a, {}).points)
        .slice(0, c.offers)
        .map((offer) => ({ kind: "detail", i, n: job.offers.push(offer) - 1 }));
    }
    case "detail": {
      const detail = await request("detail");
      const cached = await request("inspect");
      o.record = { detail, identity: cached.identity, vision: cached.vision, spec: cached.spec };
      if (!cached.target || !o.image || matchEvidence(p.title, o, o.record).blocked) return next("evaluate");
      if (!cached.vision) return next("vision");
      return next(
        cached.vision.verdict === "疑似同款" && detail.skus?.length && !cached.spec ? "spec" : "evaluate",
      );
    }
    case "vision": {
      o.record.vision = await request("vision");
      return next(
        o.record.vision.verdict === "疑似同款" && o.record.detail.skus?.length ? "spec" : "evaluate",
      );
    }
    case "spec":
      o.record.spec = await request("spec");
      return next("evaluate");
    case "evaluate": {
      const r = assess(p, o, o.record || {}, c);
      if (o.failure) r.issues.unshift(o.failure);
      job.results.push(r);
      delete o.record;
      return [];
    }
    default:
      throw Error("未知任务步骤");
  }
}
export function recover(job, message) {
  const { kind, i, n, attempt } = job.queue[0],
    p = job.products[i];
  if (kind === "terms" || kind === "rank" || kind === "evaluate") return null;
  if (kind === "trends") return [];
  if (kind === "search") {
    if (job.queue[1]?.kind === "rank" && !job.hits.length) return null;
    return [];
  }
  if (kind === "supply" && attempt + 1 < p.terms.length) return [{ kind, i, attempt: attempt + 1 }];
  if (kind === "expand" || kind === "supply") {
    p.failure = message;
    job.results.push({ p, issues: [message] });
    return [];
  }
  job.offers[n].failure = message;
  return [{ kind: "evaluate", i, n }];
}
export async function run(job, services) {
  const { api, inventory, save, paused } = services;
  job.status = "运行中";
  while (job.queue.length) {
    const reason = limitReason(job);
    if (paused() || reason) {
      job.status = reason || "已暂停";
      break;
    }
    const step = job.queue[0],
      start = Date.now();
    const label = [
      stages[step.kind],
      step.market,
      step.query,
      job.products[step.i]?.asin,
      job.offers[step.n]?.id,
    ]
      .filter(Boolean)
      .join(" · ");
    if (aiSteps.includes(step.kind)) job.calls++;
    job.current = label;
    save();
    let tasks;
    try {
      tasks = await advance(job, api, inventory);
      job.log.unshift("完成 · " + label);
    } catch (e) {
      const msg = String(e).slice(0, 360);
      job.log.unshift("失败 · " + label + " · " + msg);
      tasks =
        /Failed to fetch|NetworkError|任务暂停|采集暂停|已有任务|有采集任务正在运行|已有分析进行中/.test(msg)
          ? null
          : recover(job, msg);
      if (!tasks) {
        job.status = "等待重试";
        break;
      }
    } finally {
      job.elapsed += Math.max(0, Date.now() - start);
    }
    job.queue.splice(0, 1, ...tasks);
    job.done++;
    job.current = "";
    save();
  }
  if (!job.queue.length) {
    job.status = "已完成";
    job.finished = new Date().toISOString();
  }
  save();
}
