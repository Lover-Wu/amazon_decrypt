<script setup lang="ts">
import { context, preferences } from "./screening.js";
import Opportunity from "./Opportunity.vue";
import { rank, sortRows } from "./selection.js";
import Compare from "./Compare.vue";
import Supply from "./Supply.vue";
import { nextTick, computed, ref, onMounted, onUnmounted, watch } from "vue";
import { Sparkles, ArrowRight, Download, Upload } from "lucide-vue-next";
import { api, reload, dateText, type Product } from "./model";
import { catalogItems, matchItems, type Item } from "./catalogItems";
import { competition, offers, aggregate, calculate, fields, words } from "./business.js";
type Quote = {
  tags?: string;
  product: string;
  name: string;
  price: number;
  freight: number;
  moq: number;
  days: number;
  updated?: string;
};
type Costs = Record<string, number | string>;
type Report = {
  sections?: Record<string, string>;
  context?: Record<string, any>;
  separate_metrics?: boolean;
  summary: string;
  model: string;
  created: string;
  items: (Item & { score?: number; profit?: number })[];
};
type Data = {
  external: Item[];
  costs: Record<string, Costs>;
  quotes: Quote[];
  reports: Report[];
};
const props = defineProps<{
  zip: string;
  discovery?: boolean;
  initial?: { item: Item; tab: string };
}>();
const emit = defineEmits<{ detail: [Product[]]; center: [item?: Item]; business: [Item, string] }>();
const data = ref<Data>({ external: [], costs: {}, quotes: [], reports: [] });
const tab = ref("智能选品"),
  tabs = [
    "智能选品",
    "全平台搜索",
    "1688 找货",
    "同款比价",
    "利润测算",
    "店铺研究",
    "关键词研究",
    "供应链",
    "多平台导入",
  ];
const market = ref(""),
  region = ref(props.discovery ? "" : props.zip || "36003"),
  search = ref(""),
  seller = ref(""),
  phrase = ref(""),
  length = ref(1);
const target = ref(""),
  selected = ref<string[]>([]),
  busy = ref(""),
  message = ref(""),
  error = ref(""),
  reportIndex = ref(0);
const minRating = ref<number | string>(""),
  minMargin = ref<number | string>(""),
  maxPrice = ref<number | string>(""),
  order = ref("score");
const cost = ref<Costs>({}),
  sale = ref<number | string>(""),
  quote = ref({ name: "", price: "", freight: "", moq: "", days: "" } as Record<string, string | number>);
const file = ref<HTMLInputElement>();
const csv = ref(""),
  preview = ref<{ sample: Item[]; total: number; updates: number }>();
const money = (n?: number | null) => (n == null ? "—" : "$" + n.toFixed(2));
const percent = (n?: number | null) => (n == null ? "—" : n.toFixed(1) + "%");
const markets = computed(() => [...new Set(all.value.map((p) => p.market))]);
const regions = computed(() => [...new Set(all.value.map((p) => p.region).filter(Boolean))]);
const all = computed(() => catalogItems(data.value.external));
const scope = computed(() =>
  matchItems(
    all.value.filter(
      (p) => (!market.value || market.value === p.market) && (!region.value || region.value === p.region),
    ),
    search.value,
  ),
);
const signal = ref<{ date: string; records: Record<string, any> }>({ date: "", records: {} });
const opportunity = ref(props.discovery ? "全部商机" : ""),
  minProfit = ref<number | string>("");
function stored(key: string) {
  try {
    return JSON.parse(localStorage.getItem(key) || "{}") || {};
  } catch {
    return {};
  }
}
const risk = ref<Record<string, string>>(stored("pinyan.selection.risks"));
function mark(id: string, event: Event) {
  risk.value[id] = (event.target as HTMLSelectElement).value;
  try {
    localStorage.setItem("pinyan.selection.risks", JSON.stringify(risk.value));
  } catch {
    error.value = "风险标记未保存，请检查浏览器存储空间";
  }
}
const version = ref(0);
const localInputs = computed(() => {
  void version.value;
  const plans: Record<string, any> = {};
  for (const x of all.value) {
    const plan = stored("pinyan.compare.plan." + x.id);
    if (plan.input) plans[x.id] = plan.input;
  }
  return { plans, pairs: stored("pinyan.compare.pairs") };
});
const engine = computed(() =>
  rank(scope.value, {
    ...localInputs.value,
    costs: data.value.costs,
    quotes: data.value.quotes,
    records: signal.value.records,
    today: signal.value.date || undefined,
    risk: risk.value,
    screening: context({ ...preferences(), manual: risk.value }, data.value.costs),
  }),
);
const rows = computed(() =>
  engine.value.rows
    .filter(
      (p) =>
        (!opportunity.value ||
          (opportunity.value === "全部商机" ? p.tags.length : p.tags.includes(opportunity.value))) &&
        (minProfit.value === "" || (p.profit ?? -Infinity) >= Number(minProfit.value)) &&
        (!seller.value || JSON.stringify([p.market, p.seller]) === seller.value) &&
        (!phrase.value || words(p.title, length.value).includes(phrase.value)) &&
        (minRating.value === "" || (p.rating ?? -1) >= Number(minRating.value)) &&
        (maxPrice.value === "" || (p.price ?? Infinity) <= Number(maxPrice.value)) &&
        (minMargin.value === "" || (p.margin ?? -Infinity) >= Number(minMargin.value)),
    )
    .sort((a, b) => sortRows(a, b, order.value)),
);
const sampled = scope;
const stores = computed(() =>
  aggregate(sampled.value, (p: Item) => (p.seller ? [JSON.stringify([p.market, p.seller])] : [])),
);
const terms = computed(() => aggregate(sampled.value, (p: Item) => words(p.title, length.value)));
const groups = computed(() => (tab.value === "店铺研究" ? stores.value : terms.value));
const current = computed(() => scope.value.find((p) => p.id === target.value));
const result = computed(() => calculate(sale.value, cost.value));
const quantity = ref(100);
const matching = computed(() => offers(current.value, all.value, data.value.quotes, quantity.value));
const pressure = computed(() => competition(sampled.value));
function shop(p: Item) {
  emit("center", p);
}
function exportReport(r: Report) {
  const lines = [
    "选品研究报告",
    dateText(r.created) + " · " + r.model,
    r.context ? JSON.stringify(r.context) : "",
    ...r.items.map((p) =>
      [
        p.market,
        p.region,
        p.asin,
        p.title,
        money(p.price),
        "评分 " + (p.rating ?? "—"),
        "利润 " + money(p.profit),
      ].join(" · "),
    ),
    "选品结论",
    r.summary,
    ...Object.entries(r.sections || {}).flat(),
  ];
  const href = URL.createObjectURL(
    new Blob(["\ufeff" + lines.join("\r\n\r\n")], {
      type: "text/plain;charset=utf-8",
    }),
  );
  const a = document.createElement("a");
  a.href = href;
  a.download = "品研-选品研究报告.txt";
  a.click();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
}
const quotes = computed(() =>
  data.value.quotes
    .filter((q) => q.product === target.value)
    .sort((a, b) => a.price + a.freight - b.price - b.freight),
);
const report = computed(() => data.value.reports[reportIndex.value]);
const page = ref(1);
const count = computed(() => (tab.value === "智能选品" ? rows.value.length : groups.value.length));
const start = computed(() => (page.value - 1) * 20);
function clear() {
  seller.value = phrase.value = "";
  minRating.value = maxPrice.value = minMargin.value = "";
  order.value = "score";
  opportunity.value = minProfit.value = "";
  selected.value = [];
}
function choose(p: Item, t: string) {
  target.value = p.id;
  tab.value = t;
}
function drill(name: string) {
  clear();
  if (tab.value === "店铺研究") seller.value = name;
  else phrase.value = name;
  tab.value = "智能选品";
}
function loadCost() {
  cost.value = { ...data.value.costs[target.value] };
  sale.value = current.value?.price ?? "";
}
function resetQuote() {
  quote.value = { name: "", price: "", freight: "", moq: "", days: "" };
}
watch(
  scope,
  (items) => {
    if (!items.some((p) => p.id === target.value)) target.value = items[0]?.id || "";
  },
  { immediate: true },
);
watch(
  target,
  () => {
    loadCost();
    resetQuote();
  },
  { immediate: true },
);
watch([tab, scope, length, rows], () => {
  page.value = 1;
});
watch([region, market, search], () => {
  const keep = opportunity.value;
  clear();
  opportunity.value = keep;
});
watch(tab, () => {
  if (tab.value === "智能选品") version.value++;
  message.value = error.value = "";
});
watch(rows, () => {
  selected.value = selected.value.filter((id) => rows.value.some((p) => !p.blocked && p.id === id));
});
const scanError = ref("");
let timer = 0;
async function scan() {
  try {
    const result = await api("business/selection");
    if (!result.records) throw Error("需要新版服务");
    signal.value = result;
    scanError.value = "";
  } catch {
    scanError.value = "历史与评论数据暂不可用，请确认已重启 V2.9 服务。";
    signal.value = { date: "", records: {} };
  }
  version.value++;
}
async function rescan() {
  if (busy.value) return;
  busy.value = "scan";
  try {
    await Promise.all([reload(), refresh(), scan()]);
  } catch (e) {
    error.value = String(e);
  } finally {
    busy.value = "";
  }
}
onUnmounted(() => window.clearInterval(timer));
async function refresh() {
  data.value = await api("business");
}
async function act(action: string, payload: object = {}) {
  if (busy.value) return;
  error.value = message.value = "";
  busy.value = action;
  try {
    const res = await api("business", { ...payload, action });
    if (action === "preview") {
      preview.value = res;
      return;
    }
    await refresh();
    if (action === "analyze") reportIndex.value = 0;
    if (action === "quote") resetQuote();
    if (action === "import") {
      await scan();
      preview.value = undefined;
      csv.value = "";
      market.value = "";
      region.value = search.value = "";
      message.value = "已导入 " + res.total + " 件商品，已清除地区和平台筛选。";
    } else
      message.value =
        action === "analyze" ? "已生成选品研究报告" : action === "remove" ? "已移除报价" : "已保存到本机";
  } catch (e) {
    error.value = String(e);
  } finally {
    busy.value = "";
  }
}
async function upload(e: Event) {
  const el = e.target as HTMLInputElement,
    file = el.files?.[0];
  el.value = "";
  preview.value = undefined;
  if (!file) return;
  if (file.size > 1000000) {
    error.value = "文件不能超过 1 MB";
    return;
  }
  try {
    csv.value = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
    await act("preview", { csv: csv.value });
  } catch {
    error.value = "请另存为 UTF-8 CSV";
  }
}
function analyze() {
  const candidates = rows.value.filter((p) => !p.blocked && selected.value.includes(p.id));
  const items = candidates.map((p) => ({
    id: p.id,
    market: p.market,
    asin: p.asin,
    region: p.region,
    price: p.price,
    rating: p.rating,
    reviews: p.reviews,
    demand: p.demand,
    score: p.score,
    title: p.title.slice(0, 200),
    profit: p.profit == null ? null : +p.profit.toFixed(2),
    margin: p.margin == null ? null : +p.margin.toFixed(2),
  }));
  void act("analyze", {
    items,
    context: {
      关键词: search.value || phrase.value,
      平台: market.value || "多平台",
      地区: region.value || "全部",
      样本量: rows.value.length,
      竞争参考: engine.value.groups.length === 1 ? engine.value.groups[0].pressure.label : "按平台及邮编分组",
      商机类型: opportunity.value || "全部",
      评价数中位数: engine.value.groups.length === 1 ? engine.value.groups[0].pressure.median : null,
      采购数量: quantity.value,
      候选到仓报价: candidates.map((p) => {
        const quote = offers(p, all.value, data.value.quotes, quantity.value).find((q) => q.direct);
        return {
          编号: p.asin,
          单件美元: quote?.unit ?? null,
          起订量: quote?.moq ?? null,
        };
      }),
    },
  });
}
function adopt(q: Quote) {
  cost.value.purchase = q.price;
  cost.value.freight = q.freight;
  tab.value = "利润测算";
}
function remove(q: Quote) {
  if (confirm("移除 " + q.name + " 的报价？")) void act("remove", q);
}
onMounted(async () => {
  void scan();
  timer = window.setInterval(() => {
    if (
      tab.value === "智能选品" &&
      signal.value.date &&
      signal.value.date !== new Date().toISOString().slice(0, 10)
    )
      void rescan();
  }, 60000);
  try {
    await refresh();
    if (props.initial) {
      const { item, tab: dest } = props.initial;
      market.value = item.market;
      region.value = item.region;
      await nextTick();
      if (!scope.value.some((p) => p.id === item.id)) throw Error("该商品已不在商品库，请重新搜索");
      choose(item, dest);
    }
    loadCost();
    if (!scope.value.length) region.value = "";
  } catch (e) {
    error.value = String(e);
  }
});
</script>
<template>
  <section class="biz">
    <div class="headline">
      <div>
        <h1>{{ discovery && tab === "智能选品" ? "商机发现" : "选品与经营" }}</h1>
        <p>从商品样本到采购决策 · 统一按美元测算</p>
      </div>
      <button
        v-if="tab === '智能选品'"
        class="primary"
        :disabled="!selected.length || !!busy || rows.some((p) => p.blocked && selected.includes(p.id))"
        @click="analyze"
      >
        <Sparkles />{{ busy === "analyze" ? "分析中…" : "AI 研究报告 · " + selected.length + "/5" }}
      </button>
    </div>
    <div class="group tabs">
      <button
        v-for="t in tabs"
        :key="t"
        :class="{ active: tab === t }"
        @click="t === '全平台搜索' ? emit('center') : (tab = t)"
      >
        {{ t }}
      </button>
    </div>
    <div v-if="tab !== '多平台导入'" class="group filters top">
      <select aria-label="平台" v-model="market">
        <option value="">全部平台</option>
        <option v-for="m in markets" :key="m">{{ m }}</option>
      </select>
      <select aria-label="美国邮编" v-model="region">
        <option value="">全部邮编</option>
        <option v-for="r in regions" :key="r" :value="r">美国 · {{ r }}</option>
      </select>
      <input type="search" placeholder="输入中文商品名、品牌、卖家或编号" v-model="search" />
      <small>{{ sampled.length }} 条样本 · {{ stores.length }} 家已识别店铺</small>
    </div>
    <p class="alert" v-if="error">{{ error }}</p>
    <p v-if="message" class="notice">{{ message }}</p>
    <template v-if="tab === '智能选品'">
      <p v-if="scanError" class="alert">{{ scanError }}</p>
      <Opportunity
        :rows="engine.rows"
        :groups="engine.groups"
        :keyword="search"
        :day="signal.date || '历史待载入'"
        :selected="opportunity"
        @filter="
          (value) => {
            clear();
            opportunity = value;
          }
        "
        @refresh="rescan"
      />
      <details v-if="report" class="card" :open="message === '已生成选品研究报告'">
        <summary>AI 研究报告 · {{ dateText(report.created) }} · {{ report.items.length }} 件</summary>
        <select v-model.number="reportIndex">
          <option v-for="(r, i) in data.reports" :key="i" :value="i">
            {{ dateText(r.created) }} · {{ r.model }}
          </option>
        </select>
        <p v-for="i in report.items" :key="i.market + i.region + i.asin">
          <b>{{ i.market }} · {{ i.asin }} · {{ i.region || "未设邮编" }}</b
          >　{{ money(i.price) }}　近月购买 {{ i.demand?.toLocaleString() ?? "—"
          }}{{ i.market === "Amazon US" && i.demand != null ? "+" : "" }}　评分 {{ i.rating ?? "—" }}　选品分
          {{ i.score ?? "—" }}　单件利润
          {{ money(i.profit) }}
        </p>
        <details v-if="!report.separate_metrics">
          <summary>旧版模型记录可能存在报价或推断偏差，点击查看原文</summary>
          <div class="advice">{{ report.summary }}</div>
        </details>
        <template v-else>
          <div class="row wrap">
            <h3>选品结论</h3>
            <button class="link" @click="exportReport(report)"><Download />下载报告</button>
          </div>
          <small v-if="report.context"
            >{{ report.context.关键词 }} · {{ report.context.样本量 }} 条样本 · 竞争参考
            {{ report.context.竞争参考 }}</small
          >
          <div class="advice">{{ report.summary }}</div>
          <small>模型根据有限样本归纳，产品功能、供货和利润需独立核实。</small>
          <div v-for="(body, name) in report.sections" :key="name">
            <h3>{{ name }}</h3>
            <div class="advice">{{ body }}</div>
          </div></template
        >
      </details>
      <div class="card">
        <div class="row wrap">
          <h2>选品排行 · {{ rows.length }}</h2>
          <button class="link" @click="clear">重置条件</button>
        </div>
        <div class="group criteria">
          <label
            >最高售价<input type="number" min="0" step="0.01" v-model.number="maxPrice" placeholder="不限"
          /></label>
          <label
            >最低评分<input
              type="number"
              min="0"
              max="5"
              step=".1"
              v-model.number="minRating"
              placeholder="不限"
          /></label>
          <label>最低利润率 %<input type="number" v-model.number="minMargin" placeholder="不限" /></label>
          <label
            >最低利润 $<input type="number" step=".01" v-model.number="minProfit" placeholder="不限"
          /></label>
          <select v-model="order" aria-label="排序">
            <option value="score">综合分优先</option>
            <option value="profit">单件利润优先</option>
            <option value="growth">购买增长优先</option>
            <option value="coverage">数据覆盖率优先</option>
            <option value="demand">购买量优先</option>
            <option value="margin">利润率优先</option>
            <option value="price">价格从低到高</option>
          </select>
        </div>
        <p class="notice" v-if="seller || phrase">
          {{ seller ? "店铺 · " + JSON.parse(seller).join(" / ") : "标题词 · " + phrase }}
        </p>
        <details>
          <summary>评分依据与数据范围</summary>
          <p>
            需求 20（购买量对数，1 万封顶）、利润 25（利润率 40% 封顶）、竞争 15（竞争分越低越高）、趋势
            10（持平得一半，±50% 封顶或归零）。 供应 10（已录入直接报价供应商，3 家封顶）、差异化 10（至少 3
            条低星评论中首位重复主题占比）、物流 5（V2.8 实重与体积重取大，体积系数 5000，0.5 至 3 kg
            递减）、风险 5（手动核对）。
            缺失项不计分也不折算满分。覆盖率为已知项权重之和。高风险排末且不进入商机，风险标记仅保存在本浏览器。首次入库不代表新品上架，差评话题不代表问题可解决。
          </p>
          <p>
            每个平台、编号、邮编组合计一条。Amazon
            的购买量为页面提示下限，评价数优先采用评分人数。利润率来自已保存的成本。AI
            仅分析勾选商品的指标和已有评论摘要，可能产生模型费用。
          </p>
        </details>
        <div class="scroll">
          <table>
            <thead>
              <tr>
                <th>勾选</th>
                <th>商品</th>
                <th>选品分</th>
                <th>售价</th>
                <th>近月购买</th>
                <th>评分 / 评价数</th>
                <th>单件利润 / 利润率</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="p in rows.slice(start, start + 20)" :key="p.id">
                <td>
                  <input
                    type="checkbox"
                    :aria-label="p.asin"
                    v-model="selected"
                    :value="p.id"
                    :disabled="p.blocked || (selected.length >= 5 && !selected.includes(p.id))"
                  />
                </td>
                <td>
                  <button v-if="p.original" class="link title" @click="$emit('detail', [p.original])">
                    {{ p.title }}</button><a
                    v-else-if="p.url"
                    class="link title"
                    :href="p.url"
                    target="_blank"
                    rel="noreferrer"
                    >{{ p.title }} ↗</a
                  ><b v-else>{{ p.title }}</b
                  ><small
                    >{{ p.market }} · {{ p.asin }} · {{ p.region || "未设邮编" }} ·
                    {{ p.seller || "卖家未知" }}</small
                  >
                  <small v-if="p.tags.length" class="signals">{{ p.tags.join(" · ") }}</small>
                  <small v-if="p.location_note">{{ p.location_note }}</small>
                  <button
                    class="link"
                    v-if="
                      p.original?.seller_id ||
                      (p.url &&
                        ((['Walmart', 'eBay'].includes(p.market) && p.store) ||
                          (p.market === 'eBay' && p.seller)))
                    "
                    @click="shop(p)"
                  >
                    采集该店
                  </button>
                </td>
                <td>
                  <span class="tag">{{ p.blocked ? "风险拦截" : (p.score ?? "—") }}</span>
                  <small>覆盖 {{ p.coverage }}%</small>
                  <button class="link" @click="emit('business', p, '趋势与风险')">
                    {{ p.audit?.flags.length ? p.audit.status + " · " + p.audit.flags.length : "趋势与风险" }}
                  </button>
                  <details class="reason">
                    <summary>评分明细</summary>
                    <div v-for="part in p.parts" :key="part.name">
                      {{ part.name }} {{ part.points ?? "待补" }} / {{ part.max }}
                    </div>
                    <small
                      >竞争分 {{ p.pressure ?? "—" }} · 购买变化 {{ percent(p.growth) }} · 报价商
                      {{ p.vendorCount }} 家</small
                    >
                    <small v-if="p.topic"
                      >低星主题 {{ p.topic[0] }} · {{ p.topic[1] }} / {{ p.negative }}</small
                    >
                    <small
                      >采购 {{ money(p.purchase) }} · 参考计费重 {{ p.light?.toFixed(2) ?? "—" }} kg</small
                    >
                    <label
                      >品牌及合规风险<select :value="p.review" @change="mark(p.id, $event)">
                        <option>未核对</option>
                        <option :disabled="p.audit?.pending">已核对</option>
                        <option>高风险</option>
                      </select></label
                    >
                  </details>
                </td>
                <td>
                  {{ p.price == null && p.listed ? p.listed : money(p.price) }}
                </td>
                <td>
                  {{ p.demand?.toLocaleString() ?? "—" }}{{ p.original && p.demand != null ? "+" : "" }}
                </td>
                <td>
                  {{ p.rating ?? "—" }} /
                  {{ p.reviews?.toLocaleString() ?? "—" }}
                </td>
                <td :class="{ loss: (p.margin ?? 0) < 0 }">
                  <b>{{ money(p.profit) }}</b>
                  <small>{{ p.margin == null ? "待测算" : percent(p.margin) }}</small>
                </td>
                <td>
                  <button class="link" @click="choose(p, '利润测算')">测算</button
                  ><button class="link" @click="choose(p, '供应链')">报价</button>
                  <button class="link" @click="choose(p, '同款比价')">比价</button>
                  <button class="link" @click="choose(p, '1688 找货')">找货</button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-if="!rows.length">
          {{
            opportunity
              ? "暂无符合此规则的商机。可查看全部商品，补充采购成本或积累历史数据。"
              : "没有符合条件的商品，请调整邮编或筛选条件。"
          }}
        </p>
      </div></template
    >
    <template v-else-if="['同款比价', '利润测算', '供应链', '1688 找货'].includes(tab)">
      <select class="product" v-model="target" aria-label="选择商品">
        <option v-for="p in scope" :key="p.id" :value="p.id">
          {{ p.market }} · {{ p.region }} · {{ p.asin }} · {{ p.title }}
        </option>
      </select>
      <p v-if="!current" class="notice">请先选择有数据的平台与邮编。</p>
      <Compare
        v-else-if="tab === '同款比价'"
        :key="current.id"
        :base="current"
        :items="all"
        :costs="data.costs"
        @supply="tab = '1688 找货'"
        @saved="
          async () => {
            await refresh();
            loadCost();
          }
        "
      />
      <Supply
        v-else-if="tab === '1688 找货'"
        :key="current.id"
        :product="current"
        :saved="data.costs[current.id]"
        @saved="
          async () => {
            await refresh();
            loadCost();
          }
        "
      />
      <template v-else-if="tab === '利润测算'">
        <form class="card" @submit.prevent="act('cost', { product: target, ...cost })">
          <div class="row wrap">
            <h2>单件利润测算</h2>
            <button type="button" @click="tab = '同款比价'">精细测算与敏感性分析</button>
            <button type="button" class="link" @click="tab = '供应链'">使用供应商报价 <ArrowRight /></button>
          </div>
          <p>所有金额为每件美元成本，费率按售价计算。没有的项目填 0，未知费用请保留空白。</p>
          <div class="entry">
            <label v-for="(name, k) in fields" :key="k"
              >{{ name
              }}<input
                type="number"
                v-model.number="cost[k]"
                required
                min="0"
                step="0.01"
                :max="name.includes('%') ? 100 : 10000000"
                placeholder="待填写"
            /></label>
          </div>
          <div class="group criteria">
            <label>试算售价<input type="number" v-model.number="sale" step=".01" min=".01" required /></label
            ><button class="primary" :disabled="!!busy || !result">保存成本</button
            ><button type="button" @click="loadCost">恢复已存值</button>
          </div>
          <div class="stats">
            <div
              v-for="(v, k) in {
                单件利润: money(result?.profit),
                利润率: percent(result?.margin),
                保本售价: money(result?.breakEven),
                目标售价: money(result?.goal),
              }"
              :key="k"
            >
              <small>{{ k }}</small><strong :class="{ loss: v.includes('-') }">{{ v }}</strong>
            </div>
          </div>
          <p v-if="!result">需填全非负成本，且费率与目标利润率之和小于 100%。</p>
          <small
            >利润 = 售价 ×（1 − 平台费率 − 广告占比 − 退货损耗率）−
            各项单件成本。保存后排行使用实际采集售价，试算售价不会改写历史。</small
          >
        </form></template
      >
      <template v-else
        ><form class="card" @submit.prevent="act('quote', { ...quote, product: target })">
          <h2>供应商报价</h2>
          <p>同一商品下，同名供应商再次保存将更新报价。采购预算按起订量和单件到仓成本估算。</p>
          <label
            >供货关键词<input
              class="product"
              v-model.trim="quote.tags"
              placeholder="可填型号、品类或短语，逗号分隔"
              maxlength="180"
          /></label>
          <label>供应商名称<input required v-model.trim="quote.name" maxlength="80" /></label>
          <div class="entry">
            <label
              v-for="(name, k) in {
                price: '单件采购价',
                freight: '单件头程',
                moq: '起订量（件）',
                days: '交期（天）',
              }"
              :key="k"
              >{{ name
              }}<input
                type="number"
                required
                :min="k === 'price' ? 0.01 : k === 'moq' ? 1 : 0"
                :step="['days', 'moq'].includes(k) ? 1 : 0.01"
                v-model.number="quote[k]"
            /></label>
          </div>
          <button class="primary" :disabled="!!busy">保存报价</button>
        </form>
        <div class="card">
          <div class="row wrap">
            <h2>供应商匹配</h2>
            <label>采购件数 <input type="number" min="1" v-model.number="quantity" /></label>
          </div>
          <p>
            根据供货关键词或两个以上共同标题词匹配已有报价，按满足起订量的采购总额排序。相似款需向供应商确认规格和报价。
          </p>
          <div v-for="q in matching" :key="q.product + q.name" class="row wrap offer">
            <div>
              <b>{{ q.name }}</b><small>{{ q.source }} · {{ q.reason }} · {{ q.days }} 天</small>
            </div>
            <div>
              {{ money(q.unit) }} / 件 · 实购 {{ q.amount }} 件<small
                >采购总额 {{ money(q.budget) }} · 比最低多 {{ money(q.budget - matching[0].budget) }}</small
              >
            </div>
            <button @click="adopt(q)">
              {{ q.direct ? "代入测算" : "按参考价试算" }}
            </button>
          </div>
          <p v-if="!matching.length">暂无可匹配的报价，请录入供应商和供货关键词。</p>
          <h2>到仓成本比价 · {{ quotes.length }} 家</h2>
          <div class="row wrap offer" v-for="q in quotes" :key="q.name">
            <div>
              <b>{{ q.name }}</b><small
                >{{ dateText(q.updated) }} · {{ q.moq }} 件起订 · 交期 {{ q.days }} 天</small
              >
            </div>
            <div>
              到仓 {{ money(q.price + q.freight) }} / 件<small
                >起订预算 {{ money((q.price + q.freight) * q.moq) }}</small
              >
            </div>
            <div class="group">
              <button @click="adopt(q)">代入测算</button
              ><button
                class="link"
                @click="
                  quote = {
                    tags: q.tags || '',
                    name: q.name,
                    price: q.price,
                    freight: q.freight,
                    moq: q.moq,
                    days: q.days,
                  }
                "
              >
                编辑</button
              ><button class="link" @click="remove(q)">移除</button>
            </div>
          </div>
        </div></template
      >
    </template>
    <section v-else-if="tab === '多平台导入'" class="card">
      <h2>导入其他平台商品</h2>
      <p>
        支持 eBay、Walmart 等平台的 UTF-8
        CSV。按模板填写平台、编号、标题与美元售价，其余可留空。仅导入本地数据，不连接外部店铺账号。
      </p>
      <div class="group">
        <a class="link" href="/api/business/template" download><Download />下载 CSV 模板</a
        ><button class="primary" @click="file?.click()"><Upload />选择文件</button
        ><input hidden type="file" accept=".csv" ref="file" @change="upload" />
      </div>
      <template v-if="preview"
        ><p>
          共 {{ preview.total }} 条，其中 {{ preview.updates }} 条将更新同平台、编号和邮编的记录。以下预览前 5
          条。
        </p>
        <p v-for="p in preview.sample" :key="p.id">
          {{ p.market }} · {{ p.asin }} · {{ p.title }} · {{ money(p.price) }}
        </p>
        <button class="primary" :disabled="!!busy" @click="act('import', { csv })">确认导入</button></template
      >
      <h3>已导入 {{ data.external.length }} 件</h3>
      <button
        v-for="m in [...new Set(data.external.map((p) => p.market))]"
        :key="m"
        class="link"
        @click="
          market = m;
          region = search = '';
          tab = '智能选品';
        "
      >
        {{ m }} · {{ data.external.filter((p) => p.market === m).length }} 件
        <ArrowRight />
      </button>
    </section>
    <section v-else class="card">
      <div class="row wrap">
        <h2>{{ tab }} · {{ groups.length }}</h2>
        <select v-if="tab === '关键词研究'" v-model.number="length" aria-label="词组长度">
          <option :value="1">单词</option>
          <option :value="2">双词短语</option>
          <option :value="3">三词短语</option>
        </select>
      </div>
      <p>
        {{
          tab === "店铺研究"
            ? "按平台和卖家名称分组，缺失卖家的商品不参与统计。"
            : "按标题中出现该词的商品条数排序。覆盖率仅反映当前样本，不代表搜索量。"
        }}
        点击一行可查看对应商品。
      </p>
      <div v-if="tab === '关键词研究'" class="notice">
        <b
          >当前样本竞争参考 · {{ pressure.label }}
          {{ pressure.value == null ? "" : pressure.value + " / 100" }}</b
        >
        <p>
          评价数中位数 {{ pressure.median ?? "—" }} · 头部卖家占比 {{ percent(pressure.share) }} · 可识别卖家
          {{ pressure.known }} 条
        </p>
        <small
          >评价门槛占 70%（按对数，1 万封顶），最大卖家在已知卖家样本中的商品占比占 30%。至少 3
          条有效评价数且卖家、评价覆盖均达一半才估算。建议限定单平台与同一邮编。</small
        >
      </div>
      <button
        class="row groupRow"
        v-for="g in groups.slice(start, start + 20)"
        :key="g.name"
        @click="drill(g.name)"
      >
        <div>
          <b>{{ tab === "店铺研究" ? JSON.parse(g.name).join(" · ") : g.name }}</b><small
            >{{ g.count }} 条 · 覆盖 {{ percent((100 * g.count) / sampled.length) }}</small
          ><i :style="{ width: (100 * g.count) / sampled.length + '%' }"></i>
        </div>
        <span>均价 {{ money(g.price) }}</span
        ><span>均分 {{ g.rating?.toFixed(2) ?? "—" }}</span
        ><span v-if="tab === '关键词研究'">{{ g.sellers }} 家卖家 · {{ competition(g.rows).label }}</span
        ><ArrowRight />
      </button>
      <p v-if="!groups.length">没有可统计的样本。</p>
    </section>
    <div v-if="['智能选品', '店铺研究', '关键词研究'].includes(tab) && count > 20" class="group">
      <button :disabled="page === 1" @click="page--">上一页</button>{{ page }} / {{ Math.ceil(count / 20)
      }}<button :disabled="start + 20 >= count" @click="page++">下一页</button>
    </div>
  </section>
</template>
<style scoped>
.reason[open] {
  min-width: 185px;
  white-space: normal;
  line-height: 1.9;
}
.signals {
  color: var(--ink);
  white-space: normal;
  font-weight: 600;
}
fieldset {
  border: 0;
  padding: 0;
  margin: 0;
  min-width: 0;
}
.entry select {
  width: 100%;
  margin-top: 4px;
}
.tabs,
.top,
.card,
.product {
  margin-bottom: 16px;
}
.tabs button:not(.active) {
  background: transparent;
  border-color: transparent;
  color: var(--sub);
}
.top input {
  flex: 1;
  min-width: 170px;
}
.top select {
  max-width: 200px;
}
.criteria,
.entry,
.stats {
  margin: 16px 0;
}
.criteria label {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--sub);
}
.criteria input {
  width: 92px;
}
.entry {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
}
.entry input,
.product {
  display: block;
  width: 100%;
}
label input {
  margin-top: 4px;
}
.stats > div {
  background: #f2f8f5;
  padding: 16px;
  border-radius: 12px;
}
strong {
  display: block;
  font-size: 22px;
  color: var(--ink);
}
.loss {
  color: #b34126;
}
.scroll {
  overflow: auto;
  margin-top: 12px;
}
td small,
.offer small,
.groupRow small {
  display: block;
  margin-top: 4px;
}
.title {
  white-space: normal;
  text-align: left;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  overflow-wrap: anywhere;
}
td,
.offer,
.advice {
  overflow-wrap: anywhere;
}
summary {
  cursor: pointer;
  color: var(--ink);
  font-size: 13px;
}
details select {
  margin-top: 12px;
}
.advice {
  white-space: pre-line;
  line-height: 1.9;
}
.offer,
.groupRow {
  border: 0;
  border-radius: 0;
  border-top: 1px solid var(--border);
  padding: 14px 0;
}
.groupRow {
  width: 100%;
  text-align: left;
  white-space: normal;
  justify-content: space-between;
  flex-wrap: wrap;
}
.groupRow div {
  width: 42%;
  overflow-wrap: anywhere;
}
.groupRow i {
  display: block;
  margin-top: 5px;
  background: #4ca489;
  height: 4px;
  border-radius: 5px;
}
@media (max-width: 800px) {
  .entry,
  .stats {
    grid-template-columns: 1fr 1fr;
  }
  .groupRow div {
    width: 100%;
  }
  .tabs button {
    padding: 6px 8px;
  }
  .stats > div {
    padding: 10px;
  }
  strong {
    font-size: 18px;
  }
}
</style>
