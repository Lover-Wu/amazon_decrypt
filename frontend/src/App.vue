<script setup lang="ts">
import { computed, ref, watch, onMounted, onUnmounted, nextTick } from "vue";
import {
  LayoutDashboard,
  ChartPie,
  Radar,
  Compass,
  MessagesSquare,
  Search,
  Database,
  History,
  ListChecks,
  Star,
  Sparkles,
  Lightbulb,
  Settings,
  PanelLeft,
  Upload,
  ChartNoAxesCombined,
  ArrowRight,
  ChevronDown,
} from "lucide-vue-next";
import { demoReport, productTitle, imageUrls, priceNumber } from "./shared.js";
import {
  api,
  library,
  reload,
  error,
  filter,
  defaults,
  filtered,
  key,
  dateText,
  aliases,
  download,
  type Analysis,
  type Product,
  type Report,
  type Task,
} from "./model";
import SearchCenter from "./SearchCenter.vue";
import type { Item } from "./catalogItems";
const center = ref<InstanceType<typeof SearchCenter>>();
const launch = ref<{ item: Item; tab: string }>();
function openCenter(item?: Item) {
  navigate("全平台搜索");
  if (item) center.value?.shop(item);
}
function openBusiness(item: Item, tab: string) {
  if (tab === "趋势与风险") {
    navigate(tab);
    trendItem.value = item.id;
    return;
  }
  navigate("选品与经营");
  launch.value = { item, tab };
}
async function monitorItem(p: Product) {
  navigate("竞品监控");
  await nextTick();
  monitorPage.value?.addSelection([p]);
}
import Trends from "./Trends.vue";
const trendItem = ref("");
import Scheduler from "./Scheduler.vue";
import Workflow from "./Workflow.vue";
const workflow = ref<InstanceType<typeof Workflow>>();
import Business from "./Business.vue";
import Reviews from "./Reviews.vue";
const reviewTarget = ref<Product>();
function openReviews(p: Product) {
  reviewTarget.value = p;
  navigate("评论洞察");
}
import Monitor from "./Monitor.vue";
const unread = ref(0);
const monitorPage = ref<InstanceType<typeof Monitor>>();
async function followSelection() {
  const items = scope.value;
  if (items.some((p) => p.demo)) {
    error.value = "请先选择真实商品";
    return;
  }
  if (new Set(items.map((p) => p.region || zip.value)).size > 1) {
    error.value = "请按配送邮编分别添加监控";
    return;
  }
  navigate("竞品监控");
  await nextTick();
  monitorPage.value?.addSelection(items);
}
import Market from "./Market.vue";
import Dashboard from "./Dashboard.vue";
import Catalog from "./Catalog.vue";
import Details from "./Details.vue";
const menu = [
  {
    group: "工作空间",
    items: [
      ["调研概览", LayoutDashboard],
      ["市场大盘", ChartPie],
      ["全平台搜索", Search],
      ["商品库", Database],
      ["我的收藏", Star],
    ],
  },
  {
    group: "研究工具",
    items: [
      ["AI 自动选品", Sparkles],
      ["调度与通知", ListChecks],
      ["趋势与风险", ChartPie],
      ["商机发现", Lightbulb],
      ["选品与经营", Compass],
      ["竞品监控", Radar],
      ["评论洞察", MessagesSquare],
      ["AI 分析", Sparkles],
      ["调研历史", History],
      ["任务中心", ListChecks],
    ],
  },
] as const;
const screen = ref("调研概览"),
  collapsed = ref(false),
  folded = ref<string[]>([]);
const main = ref<HTMLElement>(),
  file = ref<HTMLInputElement>();
const favorites = ref<Product[]>([]);
const saved = computed(() => favorites.value.map(key));
const zip = ref(localStorage.getItem("pinyan-postal-code") || "");
const limit = ref(Number(localStorage.getItem("pinyan-product-limit")) || 10);
const query = ref(""),
  auto = ref(false),
  busy = ref(false),
  thinking = ref(false),
  online = ref(false);
const progress = ref(""),
  aiProgress = ref(""),
  notice = ref(""),
  steps = ref<string[]>([]),
  screenshots = ref<string[]>([]);
const report = ref<Report>({ keyword: "", products: [] });
const quoteRange = computed(() => {
  const values = report.value.products.map(priceNumber).filter((p): p is number => p !== null);
  if (!values.length) return "暂无报价";
  const lo = Math.min(...values),
    hi = Math.max(...values);
  return "报价 $" + lo.toFixed(2) + (lo === hi ? "" : " – $" + hi.toFixed(2));
});
const list = ref("商品调研");
const selected = ref<string[]>([]);
const details = ref<Product[]>([]);
const source = computed(() =>
  list.value === "商品库"
    ? library.value.products
    : list.value === "我的收藏"
      ? favorites.value
      : report.value.products,
);
const visible = computed(() => filtered(source.value));
const scope = computed(() =>
  visible.value.filter((p) => !selected.value.length || selected.value.includes(key(p))),
);
watch(visible, (items) => (selected.value = selected.value.filter((id) => items.some((p) => key(p) === id))));
const question = ref(""),
  analysis = ref<Analysis>(),
  targets = ref<Product[]>([]),
  batch = ref(""),
  aiTitle = ref(""),
  aiError = ref("");
const listPages = ["商品调研", "商品库", "我的收藏"];
const previous = ref("调研概览");
const scroll: Record<string, number> = {};
function navigate(dest: string, restore = false) {
  if (main.value) scroll[screen.value] = main.value.scrollTop;
  if (listPages.includes(dest) && dest !== list.value) {
    list.value = dest;
    filter.value = { ...defaults };
    selected.value = [];
  }
  if (dest === "选品与经营" || dest === "商机发现") launch.value = undefined;
  if (dest === "趋势与风险") trendItem.value = "";
  screen.value = dest;
  if (dest === "任务中心") void reload().catch((e) => (error.value = String(e)));
  error.value = "";
  nextTick(() => {
    if (main.value) main.value.scrollTop = restore ? scroll[dest] || 0 : 0;
  });
}
function go(dest: string) {
  if (dest === "AI 分析") {
    if (thinking.value || screen.value === "商品详情" || screen.value === "商品对比") {
      if (!thinking.value) return analyze(details.value);
      return navigate(dest, true);
    }
    return analyze(scope.value);
  }
  navigate(dest);
}
function detail(items: Product[]) {
  previous.value = screen.value;
  details.value = items;
  navigate(items.length === 1 ? "商品详情" : "商品对比");
}
function pick(p: Product) {
  selected.value = selected.value.includes(key(p))
    ? selected.value.filter((id) => id !== key(p))
    : [...selected.value, key(p)];
}
function favorite(p: Product) {
  const entries = saved.value.includes(key(p))
    ? favorites.value.filter((x) => key(x) !== key(p))
    : [...favorites.value, p];
  try {
    localStorage.setItem("pinyan-favorites-v1", JSON.stringify(entries));
    favorites.value = entries;
  } catch {
    error.value = "浏览器存储空间不足，收藏未保存";
  }
}
function show(r: Report) {
  report.value = {
    ...r,
    products: r.products.map((p) => ({
      ...p,
      region: p.region || r.delivery?.postal_code || "",
      batch: r.workspace_id,
      observed: p.observed || r.details_at || r.generated_at,
    })),
  };
  filter.value = { ...defaults };
  selected.value = [];
  notice.value = [
    r.search_note,
    r.search_error,
    r.detail_stop,
    r.requested_count && r.requested_count > r.products.length
      ? "实际获得 " + r.products.length + " / " + r.requested_count + " 件"
      : "",
  ]
    .filter(Boolean)
    .join(" · ");
  steps.value = r.steps || [];
  screenshots.value = r.screenshots || [];
}
async function open(id: string) {
  try {
    const r = await api("reports/" + id);
    show(r);
    batchMode.value = !!r.asins?.length;
    batchText.value = r.asins?.join("\n") || "";
    query.value = r.keyword;
    zip.value = r.delivery?.postal_code || "";
    navigate("商品调研");
  } catch (e) {
    error.value = String(e);
  }
}
function range(low: number, high: number) {
  navigate("商品库");
  filter.value = {
    ...defaults,
    min: String(low),
    max: isFinite(high) ? (high - 0.01).toFixed(2) : "",
  };
}
function saveSettings() {
  if (
    (zip.value && !/^\d{5}$/.test(zip.value)) ||
    !Number.isInteger(limit.value) ||
    limit.value < 1 ||
    limit.value > 100
  )
    throw Error("请检查邮编和采集数量");
  localStorage.setItem("pinyan-postal-code", zip.value);
  localStorage.setItem("pinyan-product-limit", String(limit.value));
}
const settingsSaved = ref(false);
const batchMode = ref(false);
const batchText = ref("");
const entries = computed(() =>
  batchText.value
    .trim()
    .split(/[\s,，;；]+/)
    .filter(Boolean),
);
const fileInput = ref<HTMLInputElement>();
async function readBatch() {
  const input = fileInput.value!;
  const file = input.files?.[0];
  if (!file) return;
  input.value = "";
  try {
    const res = await fetch("/api/batch-file", {
      method: "POST",
      headers: { "Content-Type": "application/octet-stream" },
      body: file,
    });
    const data = await res.json();
    if (!res.ok) throw Error(data.error);
    batchText.value = data.join("\n");
    error.value = "";
  } catch (e) {
    error.value = String(e);
  }
}
async function pause(t: Task) {
  try {
    await api("pause", { job: t.id });
    await reload();
  } catch (e) {
    error.value = String(e);
  }
}
async function research(task?: Task) {
  if (
    busy.value ||
    progress.value ||
    (!task && !(batchMode.value ? entries.value.length : query.value.trim()))
  )
    return;
  busy.value = true;
  error.value = "";
  notice.value = "";
  steps.value = [];
  screenshots.value = [];
  try {
    if (!task) saveSettings();
    clearTimeout(timer);
    timer = window.setTimeout(tick, 450);
    const r = task
      ? await api("resume", { job: task.id })
      : await api("research", {
          auto_analyze: auto.value,
          asins: batchMode.value ? entries.value : undefined,
          query: query.value,
          postal_code: zip.value,
          product_limit: limit.value,
        });
    if (r.paused) {
      navigate("任务中心");
      return;
    }
    if (!r.products?.length && r.search_error) {
      screenshots.value = r.screenshots || [];
      steps.value = r.steps || [];
      throw Error(r.search_error);
    }
    show(r);
    if (task) {
      batchMode.value = !!r.asins?.length;
      batchText.value = r.asins?.join("\n") || "";
      zip.value = task.region || "";
      query.value = task.keyword;
      navigate("商品调研");
    }
    if (r.auto_analyze && !r.detail_stop && r.products.some((p: Product) => p.title || p.search_title)) {
      if (thinking.value || aiProgress.value) throw Error("当前 AI 分析尚未完成，请稍后在列表中开始分析");
      analyze(report.value.products);
      await run();
    }
  } catch (e) {
    error.value = String(e);
  } finally {
    busy.value = false;
    progress.value = "";
    await reload().catch((e) => (error.value = String(e)));
  }
}
async function importFile() {
  const input = file.value!,
    entry = input.files?.[0];
  if (!entry) return;
  input.value = "";
  try {
    const r = await api("import", JSON.parse(await entry.text()));
    show(r);
    navigate("商品调研");
    await reload();
  } catch (e) {
    error.value = String(e);
  }
}
async function output(type: string) {
  const base = list.value === "商品调研" ? report.value : { keyword: list.value, marketplace: "Amazon US" };
  const data = { ...base, products: visible.value };
  try {
    if (type === "excel") download(await api("excel", data), "品研-商品明细.xlsx");
    else
      download(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }), "品研-商品明细.json");
  } catch (e) {
    error.value = String(e);
  }
}
function analyze(items: Product[]) {
  if (!thinking.value) {
    const next = items.map(key).join("|");
    if (next !== targets.value.map(key).join("|") || items.some((p, i) => p !== targets.value[i])) {
      analysis.value = undefined;
      aiError.value = "";
      question.value = "";
    }
    targets.value = items;
    batch.value = items[0]?.batch && items.every((p) => p.batch === items[0].batch) ? items[0].batch : "";
    aiTitle.value = library.value.batches.find((b) => b.id === batch.value)?.keyword || list.value;
  }
  navigate("AI 分析");
}
async function run() {
  if (thinking.value || !targets.value.length) return;
  thinking.value = true;
  aiError.value = "";
  try {
    if (new Set(targets.value.map((p) => p.asin)).size !== targets.value.length)
      throw Error("同一 ASIN 存在多个配送地区，请先按邮编筛选");
    analysis.value = await api("analyze", {
      workspace_id: batch.value,
      keyword: aiTitle.value,
      question: question.value,
      products: targets.value.map(({ images, description, variants, ...item }) => item),
    });
    await reload();
  } catch (e) {
    aiError.value = String(e);
  } finally {
    thinking.value = false;
    aiProgress.value = "";
  }
}
let timer: number;
async function tick() {
  try {
    const activity = await api("activity");
    unread.value = activity.unread || 0;
    const done = progress.value && !activity.progress.research;
    online.value = true;
    progress.value = activity.progress.research || "";
    aiProgress.value = activity.progress.analysis || "";
    if (progress.value) steps.value = activity.steps;
    if (done && !busy.value && !thinking.value && screen.value === "商品调研") {
      const current = await api("workspace");
      if (current.report && current.report.workspace_id !== report.value.workspace_id) show(current.report);
    }
    if (done || (screen.value === "任务中心" && (progress.value || busy.value))) await reload();
  } catch {
    online.value = false;
  }
  timer = window.setTimeout(
    tick,
    busy.value ||
      thinking.value ||
      progress.value ||
      aiProgress.value ||
      workflow.value?.busy ||
      (screen.value === "全平台搜索" && center.value?.busy)
      ? 850
      : 5000,
  );
}
onMounted(async () => {
  try {
    const existing = JSON.parse(localStorage.getItem("pinyan-favorites-v1") || "[]");
    if (Array.isArray(existing)) favorites.value = existing.filter((p) => p && typeof p.asin === "string");
  } catch {}
  try {
    const [current, terms] = await Promise.all([
      api("workspace"),
      fetch("/search-terms.json").then((r) => r.json()),
      reload(),
    ]);
    aliases.value = terms;
    favorites.value = favorites.value.map((p) =>
      p.region
        ? p
        : {
            ...p,
            region: library.value.products.find((x) => x.asin === p.asin)?.region || "",
          },
    );
    if (current.report) {
      show(current.report);
      query.value = current.report.keyword;
      if (current.report.asins?.length) {
        batchMode.value = true;
        batchText.value = current.report.asins.join("\n");
      }
      if (localStorage.getItem("pinyan-postal-code") === null)
        zip.value = current.report.delivery?.postal_code || "";
    }
  } catch (e) {
    error.value = String(e);
  }
  void tick();
});
onUnmounted(() => clearTimeout(timer));
</script>
<template>
  <div class="shell" :class="{ collapsed }">
    <aside>
      <div class="brand">
        <ChartNoAxesCombined /><strong>品研 <em>PRO</em></strong>
      </div>
      <nav>
        <section v-for="g in menu" :key="g.group">
          <button
            class="section"
            @click="
              folded = folded.includes(g.group) ? folded.filter((x) => x !== g.group) : [...folded, g.group]
            "
          >
            {{ g.group }}<ChevronDown />
          </button>
          <template v-if="collapsed || !folded.includes(g.group)">
            <button
              v-for="[name, icon] in g.items"
              :key="name"
              :title="name"
              :aria-current="screen === name ? 'page' : undefined"
              @click="go(name)"
            >
              <component :is="icon" /><span>{{ name }}</span
              ><small v-if="name === '我的收藏'">{{ saved.length }}</small
              ><small v-if="name === '竞品监控' && unread">{{ unread }}</small>
            </button>
          </template>
        </section>
      </nav>
      <button
        title="系统设置"
        :aria-current="screen === '系统设置' ? 'page' : undefined"
        @click="go('系统设置')"
      >
        <Settings /><span>系统设置</span>
      </button>
    </aside>
    <main ref="main">
      <header>
        <div class="group">
          <button class="link" aria-label="收起或展开导航" @click="collapsed = !collapsed">
            <PanelLeft /></button
          ><span class="desktop">工作台　/</span><b>{{ screen }}</b>
        </div>
        <div class="group">
          <small :class="['status', { online }]">{{ online ? "本机已连接" : "正在连接" }}</small>
          <button @click="file?.click()"><Upload />导入报告</button
          ><input hidden type="file" ref="file" accept=".json" @change="importFile" />
        </div>
      </header>
      <div class="container">
        <p class="alert" v-if="error" role="alert">{{ error }}</p>
        <div v-if="progress || busy || thinking || aiProgress" role="status" class="notice row wrap">
          {{ progress || aiProgress || (thinking ? "AI 正在分析…" : "正在准备调研…") }}
          <button
            class="link"
            @click="
              navigate(
                workflow?.busy
                  ? 'AI 自动选品'
                  : progress || (busy && !thinking)
                    ? center?.busy
                      ? '全平台搜索'
                      : '任务中心'
                    : aiProgress?.includes('选品建议')
                      ? '选品与经营'
                      : aiProgress?.includes('评论情感')
                        ? '评论洞察'
                        : 'AI 分析',
              )
            "
          >
            查看进度 <ArrowRight />
          </button>
        </div>
        <Trends
          v-if="screen === '趋势与风险'"
          :initial="trendItem"
          @monitor="monitorItem"
          @business="openBusiness"
        />
        <Scheduler v-if="screen === '调度与通知'" @create="navigate('AI 自动选品')" />
        <Workflow
          ref="workflow"
          v-show="screen === 'AI 自动选品'"
          :zip="zip"
          :progress="progress || aiProgress"
          @business="openBusiness"
        />
        <SearchCenter
          ref="center"
          :visible="screen === '全平台搜索'"
          v-show="screen === '全平台搜索'"
          :zip="zip"
          :progress="progress"
          @business="openBusiness"
          @monitor="monitorItem"
          @advanced="navigate('商品调研')"
        />
        <Business
          :initial="launch"
          @center="openCenter"
          v-if="screen === '选品与经营' || screen === '商机发现'"
          :key="screen"
          @business="openBusiness"
          :discovery="screen === '商机发现'"
          :zip="zip"
          @detail="detail"
        />
        <Reviews
          v-if="screen === '评论洞察'"
          :target="reviewTarget"
          :zip="zip"
          @change="reviewTarget = $event"
        />
        <Monitor
          ref="monitorPage"
          v-if="screen === '竞品监控'"
          :zip="zip"
          @unread="unread = $event"
          @detail="detail"
        />
        <Market v-show="screen === '市场大盘'" @detail="detail" />
        <Dashboard
          v-if="screen === '调研概览'"
          @navigate="go"
          @open="open"
          @detail="detail([$event])"
          @range="range"
        />
        <div v-show="listPages.includes(screen)">
          <section v-show="screen === '商品调研'" class="hero">
            <h1>Amazon US 专项调研</h1>
            <button @click="openCenter()">返回全平台搜索</button>
            <div class="modes">
              <button :aria-pressed="!batchMode" @click="batchMode = false">关键词 / 单品</button
              ><button :aria-pressed="batchMode" @click="batchMode = true">批量采集</button>
            </div>
            <form @submit.prevent="research()">
              <div v-if="batchMode" class="batch-box">
                <textarea
                  v-model="batchText"
                  required
                  rows="4"
                  placeholder="粘贴 ASIN 或 Amazon 美国站商品链接，每行一条，自动去重"
                ></textarea>
                <div class="row wrap">
                  <button type="button" @click="fileInput?.click()">导入 CSV / Excel</button>
                  <input hidden ref="fileInput" type="file" accept=".csv,.xlsx,.txt" @change="readBatch" />
                  <small>首列填 ASIN 或链接 · 已输入 {{ entries.length }} 条，去重后最多 100 件</small>
                  <button
                    class="primary"
                    :disabled="!entries.length || busy || !!progress || (auto && (thinking || !!aiProgress))"
                  >
                    {{ busy || progress ? "采集中…" : "开始批量采集" }}
                  </button>
                </div>
              </div>
              <div v-else class="search">
                <Search /><input
                  aria-label="商品关键词"
                  required
                  v-model.trim="query"
                  placeholder="中文关键词、ASIN 或 Amazon 链接"
                /><button
                  class="primary"
                  :disabled="busy || !!progress || (auto && (thinking || !!aiProgress))"
                >
                  {{ busy || progress ? "正在调研…" : "开始调研" }}
                </button>
              </div>
              <div class="options">
                <label
                  >美国邮编<input
                    v-model.trim="zip"
                    maxlength="5"
                    pattern="[0-9]{5}"
                    inputmode="numeric"
                    placeholder="默认"
                /></label>
                <label v-if="!batchMode"
                  >采集数量<input required type="number" min="1" max="100" v-model.number="limit"
                /></label>
                <label><input v-model="auto" type="checkbox" />自动 AI 分析</label>
              </div>
            </form>
          </section>
          <div v-if="screen === '商品调研'">
            <p class="notice" v-if="report.products.length">
              {{ report.products.length }} 件商品　·　{{
                report.products.filter((p) => p.bullet_points?.length).length
              }}
              件有卖点　·　{{ quoteRange }}
            </p>
            <p class="notice" v-if="notice">{{ notice }}</p>
            <details v-if="steps.length || screenshots.length" class="record">
              <summary>调研记录 · {{ steps.length }} 个步骤</summary>
              <ol>
                <li v-for="step in steps">{{ step }}</li>
              </ol>
              <a
                v-for="(s, i) in screenshots"
                target="_blank"
                :href="'/api/screenshots/' + encodeURIComponent(s)"
                >查看截图 {{ i + 1 }}　</a
              >
            </details>
            <div v-if="report.keyword" class="row wrap sub">
              <span
                >{{ report.demo ? "示例数据" : report.keyword }}
                {{ report.search_keyword ? " / " + report.search_keyword : "" }}
                · {{ report.delivery?.postal_code || "默认地址" }} ·
                {{ dateText(report.details_at || report.generated_at) }}</span
              >
              <button class="link" @click="go('调研历史')">调研历史 <ArrowRight /></button>
            </div>
          </div>
          <div v-else class="headline">
            <div>
              <h1>{{ list }}</h1>
              <p>
                {{
                  list === "商品库" ? "按站点、邮编和 ASIN 展示最近一次商品记录" : "保存在此浏览器中的商品"
                }}
              </p>
            </div>
          </div>
          <Catalog
            :items="visible"
            :saved="saved"
            :selected="selected"
            :title="list === '商品调研' ? '调研结果' : '商品列表'"
            @favorite="favorite"
            @select="pick"
            @details="detail"
            @monitor="followSelection"
            @analyze="analyze(scope)"
            @export="output"
          />
        </div>
        <Details
          v-if="['商品详情', '商品对比'].includes(screen)"
          :items="details"
          :saved="saved"
          @back="navigate(previous, true)"
          @favorite="favorite"
          @reviews="openReviews"
          @analyze="analyze(details)"
        />
        <template v-if="screen === '调研历史'">
          <div class="headline">
            <div>
              <h1>调研历史</h1>
              <p>每次调研单独保留，可以回看当时的商品、报价与配送地区。</p>
            </div>
          </div>
          <section class="card">
            <button class="line" v-for="b in library.batches" :key="b.id" @click="open(b.id)">
              <History />
              <div>
                <b>{{ b.keyword }} · {{ b.region || "默认地址" }}</b
                ><small>{{ dateText(b.collected) }} · {{ b.origin }}</small>
              </div>
              <span class="tag">{{ b.size }} 件商品</span><ArrowRight />
            </button>
            <p v-if="!library.batches.length">还没有历史调研。</p>
          </section>
        </template>
        <template v-if="screen === '任务中心'">
          <div class="headline">
            <div>
              <h1>任务中心</h1>
              <p>最近 100 次采集 · 点击任务展开步骤和异常截图</p>
            </div>
            <button @click="reload()">刷新</button>
          </div>
          <section class="card">
            <p v-if="!library.tasks.length" class="empty">暂时没有新任务。升级前的报告可在调研历史中查看。</p>
            <details
              v-for="t in library.tasks"
              :key="t.id"
              :open="['运行中', '已暂停', '服务中断', '采集中断'].includes(t.state)"
            >
              <summary>
                {{ t.keyword }} · {{ t.region || "默认地址" }} · 目标 {{ t.target }} 件　<span class="tag">{{
                  t.state
                }}</span
                >　<small>{{ dateText(t.started) }}</small>
              </summary>
              <div v-if="t.processed != null" class="row wrap task-controls">
                <span>已处理 {{ t.processed }} / {{ t.target }} 件</span>
                <progress :value="t.processed" :max="t.target"></progress>
                <button v-if="t.state === '运行中'" :disabled="!!t.pause" @click="pause(t)">
                  {{ t.pause ? "当前商品完成后暂停" : "暂停采集" }}
                </button>
                <button
                  v-if="['已暂停', '服务中断', '采集中断', '失败'].includes(t.state)"
                  class="primary"
                  :disabled="busy || !!progress"
                  @click="research(t)"
                >
                  继续采集
                </button>
              </div>
              <ol>
                <li v-for="step in t.steps">{{ step }}</li>
              </ol>
              <a
                v-for="(s, i) in t.screenshots"
                target="_blank"
                :href="'/api/screenshots/' + encodeURIComponent(s)"
                >异常截图 {{ i + 1 }}　</a
              >
              <button v-if="t.batch" @click="open(t.batch)">查看结果</button>
              <button
                v-if="t.state !== '运行中'"
                @click="
                  batchMode = !!t.asins?.length;
                  batchText = t.asins?.join('\n') || '';
                  query = t.keyword;
                  zip = t.region || '';
                  limit = t.target;
                  go('商品调研');
                "
              >
                再次调研
              </button>
            </details>
          </section>
        </template>
        <template v-if="screen === 'AI 分析'">
          <div class="headline">
            <div>
              <h1>AI 商品分析</h1>
              <p>{{ aiTitle }} · {{ targets.length }} 件商品</p>
            </div>
            <button @click="navigate(list, true)">返回列表</button>
          </div>
          <section class="card">
            <div class="chips">
              <button class="line" v-for="p in targets" :key="key(p)" @click="detail([p])">
                <img v-if="imageUrls(p).length" :src="imageUrls(p)[0]" referrerpolicy="no-referrer" alt="" />
                <div>
                  <b>{{ productTitle(p) }}</b><small>{{ p.price }} · {{ p.region }}</small>
                </div>
              </button>
            </div>
            <p v-if="!targets.length || targets.length > 100">请在商品列表筛选或选择 1 到 100 件商品。</p>
            <label
              >你想分析什么？<textarea
                v-model="question"
                rows="3"
                maxlength="500"
                placeholder="例如：比较价格、评价和核心卖点，找出差异化机会。留空生成中文概览。"
              />
            </label>
            <div class="row wrap">
              <small>提交后会将商品公开资料和问题发送至已配置的模型。</small
              ><button
                class="primary"
                :disabled="thinking || !!aiProgress || !targets.length || targets.length > 100"
                @click="run"
              >
                <Sparkles />{{
                  thinking ? "正在分析…" : aiError ? "重试分析" : analysis ? "重新分析" : "开始分析"
                }}
              </button>
            </div>
            <p v-if="aiError" class="alert">{{ aiError }}</p>
            <article v-if="analysis" class="prose">
              <h3>
                {{ analysis.model }} · 已分析 {{ analysis.analyzed_count ?? analysis.count }} /
                {{ analysis.count }} 件
              </h3>
              <p v-for="n in analysis.notes" class="notice">{{ n }}</p>
              <p>{{ analysis.summary }}</p>
              <section v-for="a in analysis.findings">
                <h3>{{ a.title }}</h3>
                <p>{{ a.detail }}</p>
                <small>参考商品　{{ a.asins.join("、") }}</small>
              </section>
            </article>
          </section>
          <section class="card gap">
            <h2>历史分析</h2>
            <p v-if="!library.analyses.length">还没有保存的分析。</p>
            <details v-for="a in library.analyses" :key="a.id">
              <summary>
                {{ a.question || library.batches.find((b) => b.id === a.batch)?.keyword || "商品概览" }}
                · {{ a.payload.count }} 件　<small>{{ dateText(a.created) }}</small>
              </summary>
              <p v-for="n in a.payload.notes" class="notice">{{ n }}</p>
              <p>{{ a.payload.summary }}</p>
              <section v-for="x in a.payload.findings">
                <h3>{{ x.title }}</h3>
                <p>{{ x.detail }}</p>
                <small>{{ x.asins?.join("、") }}</small>
              </section>
            </details>
          </section>
        </template>
        <template v-if="screen === '系统设置'"
          ><div class="headline"><h1>系统设置</h1></div>
          <section class="card settings">
            <h2>调研偏好</h2>
            <p>保存到本机浏览器。调研时也可以临时修改。</p>
            <form
              @submit.prevent="
                saveSettings();
                settingsSaved = true;
              "
            >
              <label
                >美国配送邮编<input
                  placeholder="留空使用默认位置"
                  maxlength="5"
                  pattern="[0-9]{5}"
                  v-model="zip"
                  @input="settingsSaved = false"
              /></label>
              <label
                >默认采集数量<input
                  type="number"
                  min="1"
                  max="100"
                  required
                  v-model.number="limit"
                  @input="settingsSaved = false"
              /></label>
              <button class="primary">
                {{ settingsSaved ? "已保存" : "保存设置" }}
              </button>
            </form>
          </section>
          <section class="card gap">
            <h2>本机数据</h2>
            <p>
              调研与 AI 报告保存在 SQLite 数据库，收藏保存在当前浏览器。专用 Chrome 窗口遇到验证时会暂停等待 5
              分钟。
            </p>
            <div class="group">
              <button
                @click="
                  show(demoReport);
                  go('商品调研');
                "
              >
                查看示例</button
              ><a href="/classic">打开经典版</a>
            </div>
          </section></template
        >
      </div>
    </main>
  </div>
</template>
