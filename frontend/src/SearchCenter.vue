<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { api, reload, dateText, type Product } from "./model";
import { catalogItems, matchItems, type Item } from "./catalogItems";
import { context, screen, preferences } from "./screening.js";
import { combineResults, runQueue } from "./searchQueue.js";
const props = defineProps<{ zip: string; progress: string; visible: boolean }>();
defineEmits<{ advanced: []; monitor: [Product]; business: [Item, string] }>();
const sites = ["Amazon US", "Walmart", "eBay", "AliExpress", "Temu", "TikTok Shop", "1688"];
const modes = ["实时联网", "本地商品库", "本地 + 联网"];
const mode = ref(modes[0]),
  selected = ref(["Amazon US"]),
  query = ref(""),
  zip = ref(props.zip || "36003"),
  limit = ref(10),
  store = ref(""),
  pageRegion = ref(false);
const online = computed(() => mode.value !== modes[1]);
const retail = computed(() => selected.value.filter((m) => m !== "1688"));
const byStore = computed(
  () =>
    mode.value === modes[0] &&
    selected.value.length === 1 &&
    retail.value.length === 1 &&
    sites.slice(0, 3).includes(selected.value[0]),
);
watch(
  [mode, selected],
  () => {
    store.value = "";
  },
  { flush: "sync" },
);
watch(
  () => props.zip,
  (v) => {
    if (!busy.value && v) zip.value = v;
  },
);
watch(mode, () => {
  if (!online.value) selected.value = retail.value.length ? retail.value : sites.slice(0, -1);
});
const busy = ref(false),
  stop = ref(false),
  error = ref(""),
  page = ref(1);
type Job = { market: string; state: string; note: string; count?: number };
type Offer = {
  id: string;
  title: string;
  vendor: string;
  yuan?: number;
  url: string;
};
const jobs = ref<Job[]>([]),
  offers = ref<Offer[]>([]),
  stamp = ref("");
const local = ref<Item[]>([]),
  fresh = ref<Item[]>([]);
const results = computed<{ item: Item; live: boolean }[]>(() => combineResults(local.value, fresh.value));
const brief = ref<any>(context(preferences()));
const visibleRows = computed(() =>
  results.value.slice((page.value - 1) * 20, page.value * 20).map((row) => {
    const audit = screen(row.item, brief.value);
    return { ...row, audit, labels: audit.flags.map((f) => f.name).join("、") };
  }),
);
watch(
  () => props.visible,
  (v) => {
    if (v) brief.value = context(preferences(), brief.value.plans);
  },
);
import Interest from "./Interest.vue";
const period = ref("today 12-m"),
  trend = ref<any>(),
  trendError = ref(""),
  trendBusy = ref(false);
const url = computed(
  () =>
    "https://trends.google.com/trends/explore?" +
    new URLSearchParams({ geo: "US", date: period.value, q: query.value }),
);
async function interest(event?: Event) {
  trendError.value = "";
  trendBusy.value = true;
  try {
    const el = event?.target as HTMLInputElement | undefined;
    const file = el?.files?.[0];
    if (el) el.value = "";
    if (file && file.size > 1000000) throw Error("文件超过 1 MB");
    trend.value = await api(
      "google-trends",
      file ? { csv: await file.text() } : { query: query.value, window: period.value },
    );
  } catch (e) {
    trendError.value = String(e);
  } finally {
    trendBusy.value = false;
  }
}
const summary = ref("");
function shop(p: Item) {
  if (busy.value) return;
  mode.value = modes[0];
  selected.value = [p.market];
  zip.value = p.region || zip.value;
  query.value = "";
  store.value = p.original?.seller_id || p.store || p.seller;
}
defineExpose({ shop, busy });
function link(p: Item) {
  if (p.original) return "https://www.amazon.com/dp/" + encodeURIComponent(p.asin);
  return p.url?.startsWith("https://") ? p.url : undefined;
}
async function readItems() {
  const [, data] = await Promise.all([reload(), api("business")]);
  brief.value = context(preferences(), data.costs);
  return catalogItems(data.external);
}
function options() {
  return {
    query: query.value,
    region: zip.value,
    limit: limit.value,
    store: byStore.value ? store.value : "",
    page_region: pageRegion.value,
  };
}
let request = options();
async function collect(market: string) {
  const r = request;
  if (market === "1688") {
    const res = await api("sourcing", {
      action: "preview",
      term: r.query,
      limit: r.limit,
    });
    offers.value = res.items;
    stamp.value = res.at;
    return { count: res.items.length, note: "采购报价 · 人民币" };
  }
  const res = await api("channels", {
    ...r,
    market,
    page_region: market === "Walmart" && r.page_region,
  });
  if (res.paused) return { paused: true, note: "请在任务中心续采 Amazon" };
  const items = (await readItems()).filter(
    (p) => p.market === market && p.region === res.region && res.codes.includes(p.asin),
  );
  if (!items.length) throw Error("已采集，但商品库未返回该批商品，请刷新核对");
  fresh.value.push(...items);
  return {
    count: items.length,
    note: [res.note, items.length < res.total ? "部分记录未入库" : ""].filter(Boolean).join(" · "),
  };
}
async function run(retry?: Job) {
  if (busy.value) return;
  busy.value = true;
  stop.value = false;
  try {
    if (!retry) {
      error.value = "";
      request = options();
      page.value = 1;
      local.value = [];
      fresh.value = [];
      offers.value = [];
      jobs.value = online.value
        ? selected.value.map((market) => ({
            market,
            state: "等待中",
            note: "",
          }))
        : [];
      summary.value = [
        request.query || request.store || "全部商品",
        mode.value,
        selected.value.join(" / "),
        retail.value.length ? request.region || "全部邮编" : "",
      ]
        .filter(Boolean)
        .join(" · ");
      if (mode.value !== modes[0]) {
        try {
          const items = matchItems(await readItems(), request.query);
          local.value = items.filter(
            (p) =>
              retail.value.includes(p.market) &&
              (!request.region ||
                p.region === request.region ||
                (!p.region && sites.slice(3, -1).includes(p.market))),
          );
        } catch (e) {
          error.value = "本地读取失败 · " + String(e);
        }
      }
    }
    await runQueue(retry ? [retry] : jobs.value, collect, () => stop.value);
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <section class="center">
    <div class="row wrap">
      <h1>全平台搜索</h1>
      <button @click="$emit('advanced')">Amazon 专项调研 · ASIN / 批量导入 ↗</button>
    </div>
    <form class="card" @submit.prevent="run()">
      <fieldset :disabled="busy">
        <div class="group">
          <button type="button" v-for="m in modes" :key="m" :aria-pressed="mode === m" @click="mode = m">
            {{ m }}
          </button>
        </div>
        <div class="group">
          <label v-for="m in sites" :key="m" class="pick" :class="{ chosen: selected.includes(m) }"
            ><input type="checkbox" v-model="selected" :value="m" :disabled="!online && m === '1688'" />{{ m
            }}{{ m === "1688" ? " · 采购" : "" }}</label
          >
          <button type="button" class="link" @click="selected = online ? [...sites] : sites.slice(0, -1)">
            全选
          </button>
        </div>
        <div class="group">
          <input
            class="term"
            aria-label="商品关键词"
            v-model.trim="query"
            :required="online && !store"
            :maxlength="selected.includes('1688') ? 60 : 120"
            :placeholder="
              online ? '输入商品关键词，例如 蓝牙耳机' : '输入标题、品牌、卖家或编号，留空查看全部'
            "
          />
          <button class="primary" :disabled="!selected.length || busy || (online && !query && !store)">
            {{ busy ? "搜索中…" : online ? "开始搜索" : "查询本地" }}
          </button>
        </div>
        <div class="group">
          <label v-if="retail.length"
            >美国邮编
            <input
              v-model.trim="zip"
              size="6"
              :required="online"
              pattern="[0-9]{5}"
              maxlength="5"
              placeholder="全部"
          /></label>
          <label v-if="online"
            >每站上限
            <input type="number" required min="1" max="30" v-model.number="limit" />
            件</label
          >
          <label v-if="byStore"
            >限定店铺 <input v-model.trim="store" placeholder="卖家编号或主页（可选）"
          /></label>
          <label v-if="online && selected.includes('Walmart')"
            ><input type="checkbox" v-model="pageRegion" /> Walmart 使用页面实际地区</label
          >
        </div>
        <small v-if="online"
          >共用采集浏览器，各站依次执行。仅 Amazon、Walmart、eBay 支持店铺限定。AliExpress、Temu、TikTok Shop
          按无邮编样本保存，查询本地时同时展示这些无地区样本。Walmart 按附近门店核对地区。1688
          仅预览货源，不覆盖已保存的采购记录。</small
        >
        <small v-else
          >仅查本机已入库商品，不访问电商网站。新平台无邮编样本会一并展示，清空邮编可查看全部地区。</small
        >
      </fieldset>
    </form>
    <details class="card">
      <summary>Google Trends · 搜索热度</summary>
      <div class="group">
        <input
          v-model.trim="query"
          aria-label="热度关键词"
          maxlength="120"
          placeholder="与商品搜索共用关键词"
        />
        <select v-model="period" aria-label="热度范围">
          <option value="today 3-m">美国近 90 天</option>
          <option value="today 12-m">美国近 12 个月</option>
          <option value="today 5-y">美国近 5 年</option>
        </select>
        <button :disabled="!query || busy || trendBusy" @click="interest()">
          {{ trendBusy ? "正在读取…" : "查询热度" }}
        </button>
        <a :href="url" target="_blank" rel="noreferrer">打开 Google Trends ↗</a>
        <label
          >导入单词热度 CSV <input :disabled="trendBusy" type="file" accept=".csv" @change="interest"
        /></label>
      </div>
      <p v-if="trendError" class="alert">{{ trendError }}</p>
      <Interest v-if="trend" :data="trend" />
    </details>
    <div v-if="summary" class="row wrap">
      <b>{{ summary }}</b><button
        v-if="busy && jobs.some((j) => j.state === '等待中')"
        :disabled="stop"
        @click="stop = true"
      >
        {{ stop ? "已安排停止" : "当前站完成后停止" }}
      </button>
    </div>
    <p class="alert" v-if="error">{{ error }}</p>
    <div class="jobs" aria-live="polite">
      <div class="card" v-for="j in jobs" :key="j.market">
        <b>{{ j.market }}</b> · {{ j.state }}
        {{ j.count != null ? j.count + " 件" : "" }}
        <progress v-if="j.state === '采集中'"></progress>
        <p :class="{ bad: j.state === '失败' }">
          {{ j.state === "采集中" ? progress : j.note }}
        </p>
        <button v-if="['失败', '已取消'].includes(j.state)" :disabled="busy" @click="run(j)">重试该站</button>
      </div>
    </div>
    <template
      v-if="summary && (results.length || jobs.length === 0 || jobs.some((j) => j.market !== '1688'))"
    >
      <h2>零售商品 · {{ results.length }} 件</h2>
      <p v-if="!results.length && !busy">没有匹配的零售商品。</p>
      <article class="card" v-for="{ item: p, live, audit, labels } in visibleRows" :key="p.id">
        <div class="group">
          <strong :class="['siteMark', 'site' + sites.indexOf(p.market)]">
            <svg v-if="p.market === sites[0]" viewBox="0 0 20 20" aria-hidden="true">
              <text x="5" y="13" font-size="17" font-weight="bold">a</text>
              <path d="M2 14Q10 21 18 14L15 14M18 14L17 17" stroke="#e98700" fill="none" stroke-width="1.5" />
            </svg>
            <svg v-else-if="p.market === sites[1]" viewBox="0 0 20 20" aria-hidden="true">
              <path
                v-for="i in 6"
                :key="i"
                :transform="'rotate(' + i * 60 + ' 10 10)'"
                d="M10 2V6"
                stroke="#f4ad00"
                stroke-width="2.8"
                stroke-linecap="round"
              />
            </svg>
            <template v-if="p.market === sites[2]"
              ><span
                v-for="(c, i) in p.market"
                :key="i"
                :style="{ color: ['#b32521', '#1457a9', '#996800', '#477501'][i] }"
                >{{ c }}</span
              ></template
            ><template v-else>{{ p.market }}</template></strong
          >
          <span
            >{{
              live ? "实时采集" : p.original || p.source === "网页采集" || p.url ? "本地快照" : "本地导入"
            }}
            · {{ dateText(p.original?.observed || p.updated) }}</span
          >
          <small v-if="p.location_note">{{ p.location_note }}</small><small
            >{{ p.region || "地区未记录" }} · {{ p.asin }}</small
          >
          <small v-if="audit.blocked || labels" :class="{ bad: audit.blocked || audit.pending }"
            >{{ audit.status }} · {{ labels || "人工标记" }}</small
          >
        </div>
        <div class="row wrap">
          <b>{{ p.title }}</b><strong>{{
            p.price == null ? p.listed || "暂无报价" : "$" + p.price.toFixed(2)
          }}</strong>
        </div>
        <div class="group">
          <a v-if="link(p)" :href="link(p)" target="_blank" rel="noreferrer">商品原页 ↗</a>
          <button @click="$emit('business', p, '1688 找货')">1688 找货</button>
          <button @click="$emit('business', p, '同款比价')">同款比价</button
          ><button @click="$emit('business', p, '趋势与风险')">趋势与风险</button>
          <button @click="$emit('business', p, '利润测算')">利润测算</button>
          <button v-if="p.original && p.market === sites[0]" @click="$emit('monitor', p.original)">
            加入竞品监控</button
          ><small v-else>监控仅支持 Amazon US</small>
        </div>
      </article>
      <div class="group" v-if="results.length > 20">
        <button :disabled="page === 1" @click="page--">上一页</button>{{ page }} /
        {{ Math.ceil(results.length / 20)
        }}<button :disabled="page * 20 >= results.length" @click="page++">下一页</button>
      </div>
    </template>
    <template v-if="offers.length">
      <h2>1688 采购货源 · {{ offers.length }} 件</h2>
      <article class="card" v-for="o in offers" :key="o.id">
        <strong class="siteMark site3">1688</strong> 实时采集 · {{ dateText(stamp) }} · {{ o.vendor }} ·
        {{ o.id }}
        <div class="row wrap">
          <a :href="o.url" target="_blank" rel="noreferrer">{{ o.title }} ↗</a
          ><b>{{ o.yuan ? "¥" + o.yuan : "待询价" }}</b>
        </div>
      </article>
    </template>
  </section>
</template>
<style scoped>
.center {
  display: grid;
  gap: 16px;
  overflow-wrap: anywhere;
}
fieldset {
  border: none;
  margin: 0;
  padding: 0;
  min-width: 0;
  display: grid;
  gap: 16px;
}
.group,
.row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}
.row {
  justify-content: space-between;
}
.pick,
.siteMark {
  border-radius: 8px;
  padding: 6px 10px;
}
.pick {
  border: 1px solid var(--border);
  cursor: pointer;
}
.chosen,
button[aria-pressed="true"] {
  background: var(--lite);
  border-color: var(--ink);
  color: var(--ink);
}
.term {
  flex: 1;
  min-width: 180px;
}
input[type="number"] {
  width: 72px;
}
.jobs {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(220px, 100%), 1fr));
  gap: 12px;
}
.jobs:empty {
  display: none;
}
.jobs p,
article span {
  font-size: 13px;
  color: var(--sub);
}
.bad {
  color: #a83323;
}
progress {
  width: 100%;
  accent-color: var(--ink);
}
article {
  display: grid;
  gap: 12px;
}
.siteMark {
  font-size: 13px;
  background: #edf2f4;
}
.siteMark svg {
  width: 20px;
  height: 20px;
  vertical-align: middle;
  margin-right: 4px;
}
.site0 {
  color: #874508;
  background: #fff0d6;
}
.site1 {
  color: #134ba3;
  background: #e4efff;
}
.site2 {
  color: #15623e;
  background: #e0f4e5;
}
.site3 {
  color: #b33c0f;
  background: #ffe8db;
}
</style>
