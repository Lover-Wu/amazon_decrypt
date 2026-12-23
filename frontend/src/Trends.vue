<script setup lang="ts">
import { computed, ref, onMounted, watch } from "vue";
import { api, reload, type Product } from "./model";
import { catalogItems, matchItems, type Item } from "./catalogItems";
import { screen, context, preferences, platformLinks } from "./screening.js";
import { series, seasonality } from "./trends.js";
import { trend } from "./selection.js";
import { csv } from "./matching.js";
import RankTrend from "./RankTrend.vue";
const props = defineProps<{ initial: string }>();
defineEmits<{ monitor: [Product]; business: [Item, string] }>();
const selected = ref(props.initial),
  items = ref<Item[]>([]),
  query = ref(""),
  site = ref(""),
  filter = ref("全部"),
  page = ref(1);
const opts = ref<any>(preferences()),
  terms = ref(opts.value.watch),
  costs = ref({}),
  records = ref<any>({});
const today = ref(new Date().toISOString().slice(0, 10)),
  days = ref<any[]>([]),
  period = ref(90),
  metric = ref(2);
const settings = computed(() => context(opts.value, costs.value));
const checked = computed(() =>
  items.value.map((p) => ({ p, a: screen(p, settings.value), ...trend(records.value[p.id], today.value) })),
);
const current = computed(() => checked.value.find((r) => r.p.id === selected.value));
const base = computed(() => {
  const ids = new Set(matchItems(items.value, query.value).map((x) => x.id));
  return checked.value.filter((r) => ids.has(r.p.id) && (!site.value || site.value === r.p.market));
});
const statuses = ["全部", "高风险", "待核验", "已核对", "未命中", "需求异动", "价格异动"];
const matches = (r: any, s: string) =>
  s === "全部" ||
  r.a.status === s ||
  (s === "需求异动" && Math.abs(r.growth) >= 25) ||
  (s === "价格异动" && Math.abs(r.priceChange) >= 10);
const rows = computed(() =>
  base.value
    .filter((r) => matches(r, filter.value))
    .sort((a, b) => statuses.indexOf(a.a.status) - statuses.indexOf(b.a.status)),
);
const pages = computed(() => Math.ceil(rows.value.length / 10));
const visible = computed(() => rows.value.slice((page.value - 1) * 10, page.value * 10));
watch([filter, site, query], () => {
  page.value = 1;
  selected.value = rows.value[0]?.p.id || "";
});
const message = ref(""),
  error = ref(""),
  loading = ref(false),
  note = ref(""),
  status = ref("未核对");
const prior = computed(() => opts.value.reviews[selected.value]);
function loadNote() {
  note.value = prior.value?.note || "";
  status.value = current.value?.a.reviewed
    ? "已核对"
    : opts.value.manual[selected.value] === "高风险"
      ? "高风险"
      : "未核对";
}
let version = 0;
async function loadDays() {
  const index = ++version;
  message.value = "";
  days.value = [];
  loadNote();
  if (!selected.value) return;
  try {
    const res = await api("business/trends?product=" + encodeURIComponent(selected.value));
    if (index === version) days.value = res.days || [];
  } catch (e) {
    if (index === version) error.value = String(e);
  }
}
watch(selected, loadDays);
async function refresh() {
  loading.value = true;
  error.value = message.value = "";
  try {
    const [, data, s] = await Promise.all([reload(), api("business"), api("business/selection")]);
    items.value = catalogItems(data.external);
    costs.value = data.costs;
    records.value = s.records || {};
    today.value = s.date || today.value;
    opts.value = preferences();
    terms.value = opts.value.watch;
    if (!current.value) selected.value = rows.value[0]?.p.id || "";
    else {
      const position = rows.value.findIndex((r) => r.p.id === selected.value);
      if (position >= 0) page.value = Math.floor(position / 10) + 1;
      await loadDays();
    }
  } catch (e) {
    error.value = String(e);
  } finally {
    loading.value = false;
  }
}
onMounted(refresh);
function saveTerms() {
  try {
    localStorage.setItem("pinyan.v31.watch", terms.value);
    opts.value.watch = terms.value;
    loadNote();
    message.value = "关注词已更新，已重新筛查。";
  } catch {
    error.value = "无法保存关注词";
  }
}
function review() {
  if (!current.value) return;
  if (status.value === "已核对" && !note.value.trim()) return;
  const id = selected.value;
  const saved = preferences();
  if (saved.watch !== opts.value.watch) {
    error.value = "其他页面已更改关注词，请刷新后复核";
    return;
  }
  saved.reviews[id] = {
    note: note.value,
    status: status.value,
    signature: current.value.a.signature,
    at: today.value,
  };
  saved.manual[id] = status.value;
  try {
    localStorage.setItem("pinyan.v31.reviews", JSON.stringify(saved.reviews));
    localStorage.setItem("pinyan.selection.risks", JSON.stringify(saved.manual));
    opts.value = saved;
    message.value = "复核记录已保存，后续新任务会使用此结果。";
    page.value = Math.max(1, Math.min(page.value, pages.value));
  } catch {
    error.value = "浏览器存储不足，请检查保存结果";
  }
}
const pct = (n: any) => (Number.isFinite(n) ? (n > 0 ? "+" : "") + n.toFixed(1) + "%" : "—");
const money = (n: any) => (Number.isFinite(n) ? "$" + n.toFixed(2) : "—");
function download() {
  const lines = [
    [
      "平台",
      "编号",
      "邮编",
      "标题",
      "状态",
      "类型",
      "命中证据",
      "核验建议",
      "参考网址",
      "30日购买变化",
      "30日价格变化",
      "人工备注",
      "记录日期",
    ],
  ];
  for (const r of rows.value) {
    const log = opts.value.reviews[r.p.id];
    for (const f of r.a.flags.length ? r.a.flags : [null])
      lines.push([
        r.p.market,
        r.p.asin,
        r.p.region,
        r.p.title,
        r.a.status,
        f?.name || "",
        f?.evidence || "",
        f?.advice || "",
        f?.url || "",
        pct(r.growth),
        pct(r.priceChange),
        log?.note || "",
        log?.at || "",
      ]);
  }
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csv(lines)], { type: "text/csv;charset=utf-8" }));
  a.download = "趋势与风险-" + today.value + ".csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
const stats = computed(() => series(days.value, metric.value, period.value, today.value));
const season = computed(() => seasonality(days.value, metric.value, today.value));
const fmt = (n: any) =>
  metric.value === 1 ? money(n) : Number.isFinite(n) ? Math.round(n).toLocaleString() : "—";
const plot = computed<{ x: number; y: number; date: string; value: number }[]>(() => {
  const s = stats.value;
  const low = s.min ?? 0,
    high = s.max ?? 0;
  return s.points.map((p: any) => ({
    ...p,
    x: 20 + 660 * (1 - (Date.parse(today.value) - Date.parse(p.date)) / 86400000 / (period.value - 1)),
    y: high === low ? 82 : 150 - (134 * (p.value - low)) / (high - low),
  }));
});
const graph = computed(() => plot.value.map((p) => p.x + "," + p.y).join(" "));
const policy = computed(() => platformLinks[current.value?.p.market as keyof typeof platformLinks]);
</script>
<template>
  <section class="trends">
    <div class="line">
      <h1>趋势与风险</h1>
      <button @click="refresh" :disabled="loading">{{ loading ? "读取中…" : "刷新样本" }}</button><button
        @click="download"
        :disabled="!rows.length"
      >
        导出筛查 CSV
      </button>
    </div>
    <p v-if="error" class="alert">{{ error }}</p>
    <p v-if="message" class="notice">{{ message }}</p>
    <section class="card">
      <div class="line">
        <input type="search" v-model.trim="query" placeholder="商品、品牌、编号或卖家" /><select
          aria-label="平台"
          v-model="site"
        >
          <option value="">全部平台</option>
          <option v-for="m in [...new Set(items.map((p) => p.market))]" :key="m">{{ m }}</option>
        </select>
        <details>
          <summary>自定义关注品牌</summary>
          <input v-model.trim="terms" maxlength="500" placeholder="品牌词，以逗号分隔" /><button
            @click="saveTerms"
          >
            保存并筛查
          </button>
        </details>
      </div>
      <div class="line">
        <button v-for="s in statuses" :key="s" :class="{ active: filter === s }" @click="filter = s">
          {{ s }} · {{ base.filter((r) => matches(r, s)).length }}
        </button>
      </div>
      <p>
        近 30 日首末有效值相隔至少 7 天，末值距今不超过 7 天。购买提示变化 ≥25% 或价格变化
        ≥10%（按绝对值）列为异动。
      </p>
      <div class="scroll" v-if="visible.length">
        <table>
          <thead>
            <tr>
              <th>商品 · 点击查看</th>
              <th>平台 / 邮编</th>
              <th>售价</th>
              <th>购买变化</th>
              <th>价格变化</th>
              <th>筛查</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="r in visible"
              :key="r.p.id"
              :class="{ picked: r.p.id === selected }"
              @click="selected = r.p.id"
            >
              <td>
                <button class="link title">{{ r.p.title }}</button>
              </td>
              <td>{{ r.p.market }} · {{ r.p.region || "—" }}</td>
              <td>{{ money(r.p.price) }}</td>
              <td>{{ pct(r.growth) }}</td>
              <td>{{ pct(r.priceChange) }}</td>
              <td :class="{ warn: r.a.blocked }">{{ r.a.status }} · {{ r.a.flags.length }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-else-if="!loading">没有匹配记录，请更换筛选条件或先采集商品。</p>
      <div class="line" v-if="pages > 1">
        <button :disabled="page <= 1" @click="page--">上一页</button>{{ page }} / {{ pages
        }}<button :disabled="page >= pages" @click="page++">下一页</button>
      </div>
    </section>
    <template v-if="current">
      <div class="card">
        <h2>{{ current.p.title }}</h2>
        <div class="line">
          <b>{{ current.p.market }} · {{ current.p.asin }} · {{ current.p.region }}</b>
          <button v-if="current.p.original" @click="$emit('monitor', current.p.original)">加入竞品监控</button
          ><button @click="$emit('business', current.p, '同款比价')">比价与利润</button>
        </div>
        <p>
          Amazon 定时监控新增涨价 ≥10%、购买提示变化 ≥25%
          的站内提醒，按相邻有效检查比较。其他平台随采集或导入更新。
        </p>
      </div>
      <section class="card">
        <h2>品牌与合规复核 · {{ current.a.status }}</h2>
        <p>
          美国站初筛，依据公开文字、关注词、已存图片比对及成本。未自动查询权利数据库、授权文件或平台账户权限。未命中不代表安全，命中不代表侵权。
        </p>
        <div class="line">
          <a href="https://tmsearch.uspto.gov/" target="_blank" rel="noreferrer">USPTO 商标检索 ↗</a
          ><a href="https://ppubs.uspto.gov/pubwebapp/" target="_blank" rel="noreferrer">专利检索 ↗</a
          ><a v-if="policy" :href="policy" target="_blank" rel="noreferrer">平台准入与限售 ↗</a>
        </div>
        <article v-for="f in current.a.flags" :key="f.name">
          <b :class="{ warn: f.urgent }">{{ f.name }} · {{ f.evidence }}</b>
          <p>{{ f.advice }} <a v-if="f.url" :href="f.url" target="_blank" rel="noreferrer">核验来源 ↗</a></p>
        </article>
        <p v-if="!current.a.flags.length">暂无规则命中，仍需逐项确认商标、外观、授权与平台准入。</p>
        <p v-if="prior">
          上次记录 {{ prior.at }} · {{ prior.status }}
          {{ prior.signature !== current.a.signature ? " · 证据已变化，请重新核对" : "" }}
        </p>
        <form class="line" @submit.prevent="review">
          <select aria-label="复核状态" v-model="status">
            <option>未核对</option>
            <option>已核对</option>
            <option>高风险</option>
          </select>
          <input
            class="note"
            maxlength="500"
            v-model.trim="note"
            :required="status === '已核对'"
            placeholder="记录授权范围、凭证编号或复核依据（已核对必填）"
          /><button class="primary" :disabled="status === '已核对' && !note">保存复核</button>
        </form>
        <p>高风险阻止新选品任务入选，待核验项只进入核价复核表。记录仅保存在本浏览器。</p>
      </section>
      <section class="card">
        <div class="line">
          <h2>商品趋势</h2>
          <select v-model.number="metric" aria-label="趋势指标">
            <option :value="2">近月购买提示</option>
            <option :value="1">美元售价</option>
          </select>
          <select v-model.number="period" aria-label="时间范围">
            <option v-for="n in [7, 30, 90, 180, 365, 1095]" :key="n" :value="n">近 {{ n }} 天</option>
          </select>
        </div>
        <template v-if="plot.length"
          ><div class="line">
            <b>最新 {{ fmt(stats.last) }}</b
            ><span>区间变化 {{ pct(stats.change) }}</span
            ><span>最低 {{ fmt(stats.min) }}</span
            ><span>最高 {{ fmt(stats.max) }}</span
            ><span>平均 {{ fmt(stats.average) }}</span>
          </div>
          <svg viewBox="0 0 700 172" role="img" aria-label="按观测日期绘制的趋势折线">
            <path d="M20 16H680 M20 82H680 M20 150H680" stroke="#d6e6e1" stroke-dasharray="4 4" />
            <polyline fill="none" :points="graph" stroke="#08785c" stroke-width="2" />
            <circle
              v-for="pt in plot"
              :key="pt.date"
              :cx="pt.x"
              :cy="pt.y"
              :r="plot.length > 120 ? 2 : 4"
              fill="#08785c"
            >
              <title>{{ pt.date }} · {{ fmt(pt.value) }}</title>
            </circle>
          </svg>
          <p>
            {{ plot[0].date }} 至 {{ plot[plot.length - 1].date }} ·
            {{ plot.length }}
            个有效观测日。连线仅连接已有记录，不补估缺失日期。购买提示为滚动近月指标，不能累加为销量。
          </p>
          <details>
            <summary>查看每日数据</summary>
            <div class="scroll logs">
              <p v-for="pt in plot" :key="pt.date">{{ pt.date }}　{{ fmt(pt.value) }}</p>
            </div>
          </details>
        </template>
        <p v-else>该区间没有有效记录。</p>
      </section>
      <section class="card">
        <h2>季节性 · {{ metric === 2 ? "近月购买提示" : "美元售价" }}</h2>
        <p>
          最近最多 1,461
          个观测日，排除当前未结束月份。每月至少两天观测才计入完整年度。按各月均值除以当年十二个月均值，年度基准为
          100。
        </p>
        <div v-if="season.years >= 2" class="line">
          <b>有效年度 {{ season.years }}</b
          ><span>重复高位月 {{ season.high.join("、") || "无" }}</span
          ><span>重复低位月 {{ season.low.join("、") || "无" }}</span>
        </div>
        <p v-else class="notice">
          历史不足 · 已有 {{ season.years }} 个有效年度，需要至少两个完整年度才判断季节性。
        </p>
        <div class="scroll" v-if="season.history.length">
          <table>
            <thead>
              <tr>
                <th>月均值</th>
                <th v-for="m in 12" :key="m">{{ m }}月</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="y in season.history" :key="y.year">
                <td>{{ y.year }}{{ y.indices ? " ✓" : "" }}</td>
                <td v-for="(v, i) in y.values" :key="i">
                  {{ fmt(v) }}<small>{{ y.counts[i] }}天</small>
                </td>
              </tr>
              <tr>
                <td>指数</td>
                <td
                  v-for="(n, i) in season.indices"
                  :key="i"
                  :class="{ picked: season.high.includes(i + 1), warn: season.low.includes(i + 1) }"
                >
                  {{ n == null ? "—" : n.toFixed(1) }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p>
          平均指数至少 120 且各年均高于 100 为重复高位，至多 80 且各年均低于 100
          为重复低位。仅描述历史规律，不预测未来销量。
        </p>
      </section>
      <RankTrend v-if="current.p.original" :items="[current.p.original]" />
    </template>
  </section>
</template>
<style scoped>
.trends {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 16px;
  overflow-wrap: anywhere;
}
.line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin: 10px 0;
}
.note {
  flex: 1;
  min-width: 210px;
}
.scroll {
  overflow: auto;
}
.logs {
  max-height: 260px;
}
table {
  border-collapse: collapse;
  width: 100%;
  min-width: 730px;
  text-align: left;
}
th,
td {
  white-space: nowrap;
  padding: 9px;
  border-bottom: 1px solid var(--border);
}
.title {
  white-space: normal;
  text-align: left;
  max-width: 380px;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.picked {
  background: var(--lite);
  color: var(--ink);
}
.warn {
  color: #a43419;
}
p,
small {
  display: block;
  color: var(--sub);
  font-size: 13px;
  margin: 8px 0;
}
article {
  padding-top: 10px;
  border-top: 1px solid var(--border);
}
summary,
a {
  color: var(--ink);
  cursor: pointer;
}
svg {
  width: 100%;
  max-height: 280px;
}
</style>
