<script setup lang="ts">
import { context, preferences } from "./screening.js";
import { computed, ref, watch } from "vue";
import { api, reload, dateText } from "./model";
import { catalogItems } from "./catalogItems";
import { charges, defaults } from "./comparison.js";
import { allocate, createJob, run, exportList, stages } from "./workflow.js";
const props = defineProps<{ zip: string; progress: string }>();
defineEmits<{ business: [any, string] }>();
const sites = ["Amazon US", "Walmart", "eBay", "AliExpress", "Temu", "TikTok Shop"];
const storage = "pinyan.workflow.v3";
function read(key: string, initial: any = {}) {
  try {
    return JSON.parse(localStorage.getItem(key) || "null") ?? initial;
  } catch {
    return initial;
  }
}
import { snapshot } from "./schedule.js";
import Interest from "./Interest.vue";
const repeat = ref(false),
  at = ref("09:00"),
  weekday = ref(-1),
  notice = ref("");
const history = ref<any[]>(read(storage, []));
const job = ref<any>(history.value[0]);
const form = ref<any>({
  category: "",
  sites: ["Amazon US"],
  zip: props.zip || "36003",
  min: 20,
  max: 60,
  margin: 25,
  profit: 0,
  demand: 0,
  rating: 0,
  maxKg: 1,
  exclude: false,
  budget: 5000,
  qty: 10,
  words: 1,
  limit: 5,
  candidates: 3,
  offers: 2,
  maxCalls: 16,
  minutes: 45,
  kg: 0.5,
  length: 20,
  width: 15,
  height: 10,
  divisor: 5000,
  step: 0.5,
  minimum: 0,
  domestic: 0,
  extra: 0,
  perKg: "",
  fx: "",
  cost: { loss: 0, sample: 0, packing: 0, days: 0, capital: 0, cycle: 0 },
  fees: Object.fromEntries(
    sites.map((m) => [
      m,
      {
        ...defaults(charges),
        divisor: 5000,
        step: 0.5,
        base: "",
        fee: "",
        source: "手填",
        date: new Date().toLocaleDateString("sv-SE"),
      },
    ]),
  ),
});
watch(
  () => props.zip,
  (v) => {
    if (v && !job.value) form.value.zip = v;
  },
);
const filterFields: any = {
  min: "最低售价 $",
  max: "最高售价 $",
  margin: "最低利润率 %",
  profit: "最低单件利润 $",
  rating: "最低星级",
  demand: "最低近月购买",
  maxKg: "最大毛重 kg",
  budget: "采购总预算 ¥",
  qty: "每款采购件数",
};
const settings: any = {
  words: "搜索词数",
  limit: "每词每站件数",
  candidates: "深入研究商品数",
  offers: "每款核对货源数",
  maxCalls: "AI 调用上限",
  minutes: "运行时限（分钟）",
};
const maxima: any = { words: 3, limit: 30, candidates: 20, offers: 10, maxCalls: 500, minutes: 720 };
const freight: any = {
  fx: "汇率 ¥/USD",
  perKg: "头程 ¥/kg",
  kg: "预设毛重 kg",
  length: "长 cm",
  width: "宽 cm",
  height: "高 cm",
  divisor: "体积系数 cm³/kg",
  step: "进位 kg",
  minimum: "最低计重 kg",
  domestic: "国内运费 ¥/批",
  extra: "附加费 ¥/批",
};
const extras: any = {
  loss: "损耗 %",
  sample: "样品分摊 ¥",
  packing: "包装 ¥",
  days: "仓储天数",
  capital: "年资金成本 %",
  cycle: "资金占用天数",
};
const templates = ref(read("pinyan.compare.templates"));
function templateKeys(m: string) {
  return Object.keys(templates.value).filter((k) => JSON.parse(k)[0] === m);
}
function importFees(m: string, e: Event) {
  const el = e.target as HTMLSelectElement;
  if (el.value) form.value.fees[m] = { ...templates.value[el.value] };
  el.value = "";
}
const busy = ref(false),
  stop = ref(false),
  error = ref(""),
  confirmData = ref(false),
  configure = ref(!job.value);
const calls = ref(0),
  minutes = ref(0);
function inspect(j: any) {
  job.value = j;
  configure.value = false;
  error.value = "";
  if (j) {
    calls.value = j.config.maxCalls;
    minutes.value = j.config.minutes;
  }
}
if (job.value) inspect(job.value);
const feeDefaults = JSON.parse(JSON.stringify(form.value.fees));
function setup() {
  if (job.value) form.value = JSON.parse(JSON.stringify(job.value.config));
  form.value.fees = { ...JSON.parse(JSON.stringify(feeDefaults)), ...form.value.fees };
  repeat.value = false;
  templates.value = read("pinyan.compare.templates");
  confirmData.value = false;
  configure.value = true;
  error.value = "";
}
const report = computed(() => (job.value ? allocate(job.value) : { rows: [], total: 0 }));
const selected = computed(() => report.value.rows.filter((r: any) => r.selected));
const display = ref("全部");
const shown = computed(() =>
  report.value.rows.filter((r: any) => display.value === "全部" || r.selected === (display.value === "候选")),
);
async function inventory() {
  const [, b, s] = await Promise.all([reload(), api("business"), api("business/selection")]);
  const items = catalogItems(b.external);
  const plans = Object.fromEntries(items.map((p) => [p.id, read("pinyan.compare.plan." + p.id).input]));
  return {
    items,
    inputs: {
      costs: b.costs,
      screening: context(preferences(), b.costs),
      quotes: b.quotes,
      records: s.records,
      today: s.date,
      plans,
      risk: read("pinyan.selection.risks"),
      pairs: read("pinyan.compare.pairs"),
    },
  };
}
function save() {
  const list = [job.value, ...read(storage, []).filter((j: any) => j.created !== job.value.created)].slice(
    0,
    5,
  );
  localStorage.setItem(storage, JSON.stringify(list));
  history.value = list;
}
async function execute(fresh: boolean) {
  if (busy.value) return;
  error.value = "";
  stop.value = false;
  busy.value = true;
  display.value = "全部";
  try {
    await navigator.locks.request(storage, { ifAvailable: true }, async (lock) => {
      if (!lock) throw Error("另一个工作台页面正在执行自动选品");
      if (fresh) {
        const c = form.value;
        if (
          !c.category ||
          !c.sites.length ||
          !confirmData.value ||
          c.min > c.max ||
          c.max <= 0 ||
          c.margin >= 100 ||
          c.rating > 5 ||
          c.maxKg <= 0 ||
          c.qty < 1 ||
          c.budget <= 0 ||
          c.kg > c.maxKg ||
          c.cost.loss >= 100
        )
          throw Error("请检查品类、平台、价格区间、预算、重量和利润条件");
        for (const m of c.sites) {
          const t = c.fees[m];
          if (
            !t.source.trim() ||
            t.date > new Date().toLocaleDateString("sv-SE") ||
            t.ads + t.fee + t.returns + c.margin >= 100 ||
            (t.extra > 0 && (!t.step || !t.divisor))
          )
            throw Error(m + " 费用来源、日期、续重或费率无效");
          t.target = c.margin;
        }
        if (repeat.value) {
          await api("scheduler", {
            action: "create",
            consent: true,
            config: c,
            time: at.value,
            weekday: weekday.value,
            ...snapshot(),
          });
          notice.value = "已创建定时计划，可在「调度与通知」管理。";
          confirmData.value = false;
          return;
        }
        inspect(createJob(c));
      } else {
        const stored = read(storage, []).find((x: any) => x.created === job.value.created);
        if (!stored || stored.calls !== job.value.calls || stored.done !== job.value.done)
          throw Error("进度已在其他窗口更新，请刷新页面");
        if (
          !Number.isInteger(calls.value) ||
          calls.value < job.value.calls ||
          calls.value > 500 ||
          !Number.isInteger(minutes.value) ||
          minutes.value < 1 ||
          minutes.value > 720
        )
          throw Error("请检查 AI 次数与时长上限");
        job.value.config.maxCalls = calls.value;
        job.value.config.minutes = minutes.value;
      }
      await run(job.value, { api, inventory, save, paused: () => stop.value });
      if (!job.value.queue.length)
        await api("scheduler", {
          action: "completed",
          category: job.value.config.category,
          count: selected.value.length,
        }).catch(() => {
          error.value = "任务已完成，通知入队失败";
        });
    });
  } catch (e) {
    error.value =
      e instanceof DOMException && e.name === "QuotaExceededError"
        ? "浏览器存储不足，任务已停止，请导出结果并清理旧任务"
        : String(e);
  } finally {
    busy.value = false;
  }
}
async function exclude(row: any) {
  try {
    await navigator.locks.request(storage, { ifAvailable: true }, (lock) => {
      if (!lock) throw Error("请等待当前自动选品任务完成");
      const latest = read(storage, []).find((h: any) => h.created === job.value.created);
      if (!latest || latest.queue.length || latest.done !== job.value.done)
        throw Error("历史记录已更新，请刷新页面");
      const item = latest.results.find((r: any) => r.p.id === row.p.id && r.offer === row.offer);
      if (!item || item.issues.length) throw Error("此结果不能人工纳入");
      item.excluded = !row.excluded;
      job.value = latest;
      save();
    });
  } catch (e) {
    error.value = String(e);
  }
}
function download(only: boolean) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([exportList(job.value, only)], { type: "text/csv;charset=utf-8" }));
  a.download = "品研-" + job.value.config.category + (only ? "-候选采购" : "-全部核价") + ".csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
const amount = (v: any) => (Number.isFinite(v) ? v.toFixed(2) : "—");
defineExpose({ busy });
</script>
<template>
  <section class="workflow">
    <div class="tools">
      <h1>AI 自动选品</h1>
      <button v-if="!configure" :disabled="busy" @click="setup">新建任务</button>
      <select
        v-if="history.length"
        aria-label="历史任务"
        :disabled="busy"
        :value="job?.created"
        @change="inspect(history.find((j) => j.created === ($event.target as HTMLSelectElement).value))"
      >
        <option v-for="h in history" :key="h.created" :value="h.created">
          {{ h.config.category }} · {{ dateText(h.created) }} · {{ h.queue.length ? "未完成" : "已完成" }}
        </option>
      </select>
      <button v-if="configure && job" @click="inspect(job)">返回任务</button>
    </div>
    <p class="alert" v-if="error">{{ error }}</p>
    <form v-if="configure" @submit.prevent="execute(true)">
      <section class="card">
        <h2>1　选品条件 · 美国市场</h2>
        <div class="tools">
          <input
            required
            maxlength="120"
            aria-label="商品品类"
            v-model.trim="form.category"
            placeholder="例如 宠物梳毛器"
          />
          <label
            >美国邮编 <input required pattern="[0-9]{5}" maxlength="5" size="6" v-model.trim="form.zip"
          /></label>
          <label v-for="m in sites" :key="m"
            ><input type="checkbox" v-model="form.sites" :value="m" />{{ m }}</label
          >
        </div>
        <div class="grid">
          <label v-for="(label, k) in filterFields" :key="k"
            >{{ label
            }}<input
              type="number"
              required
              min="0"
              :step="k === 'qty' || k === 'demand' ? 1 : 'any'"
              v-model.number="form[k]"
          /></label>
        </div>
        <label><input type="checkbox" v-model="form.exclude" /> 排除品牌商品，品牌未知转待核</label>
        <p>
          AliExpress、Temu、TikTok Shop 以无地区公开报价试算，须核实币种和配送。最低星级和购买量填 0
          可保留数据缺失的商品。预算按整份清单累计采购、损耗包装、头程和进口税。
        </p>
      </section>
      <section class="card">
        <h2>2　采购与跨境物流</h2>
        <div class="grid">
          <label v-for="(label, k) in freight" :key="k"
            >{{ label
            }}<input
              type="number"
              required
              :min="['minimum', 'domestic', 'extra', 'perKg'].includes(String(k)) ? 0 : 0.0001"
              step="any"
              v-model.number="form[k]"
          /></label>
        </div>
        <p>
          优先读取同商品比价记录中的重量和尺寸，其次读取公开包装重量。缺失项使用上方预设，重量未知只试算。按整批实重、体积重和最低计重中最大值进位。
        </p>
        <details>
          <summary>损耗、包装、仓储和资金</summary>
          <div class="grid">
            <label v-for="(label, k) in extras" :key="k"
              >{{ label }}<input type="number" required min="0" step="any" v-model.number="form.cost[k]"
            /></label>
          </div>
        </details>
      </section>
      <section class="card">
        <h2>3　销售费用 · 按平台填写或导入 V2.8 模板</h2>
        <div v-for="m in form.sites" :key="m">
          <div class="tools">
            <b>{{ m }}</b><select v-if="templateKeys(m).length" @change="importFees(m, $event)">
              <option value="">载入费用模板</option>
              <option v-for="k in templateKeys(m)" :key="k" :value="k">
                {{ JSON.parse(k).slice(1).join(" / ") }}
              </option>
            </select>
          </div>
          <div class="grid">
            <template v-for="(label, k) in charges" :key="k"
              ><label v-if="k !== 'target'"
                >{{ label
                }}<input required type="number" min="0" step="any" v-model.number="form.fees[m][k]" /></label
            ></template>
            <label>费用来源<input required v-model.trim="form.fees[m].source" /></label>
            <label>生效日期<input required type="date" v-model="form.fees[m].date" /></label>
          </div>
        </div>
        <p>初始 0 表示未计入。固定履约费填首重栏，续重费用填 0。所有利润均为预估。</p>
      </section>
      <section class="card">
        <h2>4　任务与 AI 预算</h2>
        <div class="tools">
          <label
            ><input type="checkbox" v-model="form.google" /> 查询首个英文词的 Google Trends 美国近 12
            个月热度</label
          >
          <label><input type="checkbox" v-model="repeat" /> 定时选品</label>
          <template v-if="repeat"
            ><select aria-label="频率" v-model.number="weekday">
              <option :value="-1">每天</option>
              <option v-for="(d, i) in '一二三四五六日'.split('')" :key="d" :value="i">
                每周{{ d }}
              </option></select
            ><label>北京时间 <input required type="time" v-model="at" /></label
          ></template>
        </div>
        <p v-if="repeat">
          按次限制模型调用，计划将重复运行并可能产生费用。保存当前条件、包装与风险复核快照到本机服务。网页可关闭，电脑和服务需保持运行。
        </p>
        <div class="grid">
          <label v-for="(label, k) in settings" :key="k"
            >{{ label }}<input type="number" min="1" required :max="maxima[k]" v-model.number="form[k]"
          /></label>
        </div>
        <p>
          正常流程最多约
          {{ 1 + form.candidates * (1 + 2 * form.offers) }}
          次模型调用，按次数控制，实际费用取决于模型。达到上限将在下一步前暂停。
        </p>
        <label
          ><input type="checkbox" required v-model="confirmData" />
          我已核对费用，同意将品类、价格条件、商品标题、公开主图和规格发送至已配置模型。</label
        >
        <p>
          任务依次使用本机浏览器，遇验证需手动处理。手动任务需保持页面打开，可切换侧栏。本浏览器保留最近 5
          个任务，创建新任务可能淘汰最旧记录。只生成建议清单，不下单。
        </p>
        <button class="primary" :disabled="busy || !form.sites.length || !confirmData">
          {{ repeat ? "保存并启用定时计划" : "启动自动选品" }}
        </button>
        <p v-if="notice" class="notice">{{ notice }}</p>
      </section>
    </form>
    <template v-else-if="job">
      <section class="card">
        <div class="tools">
          <h2>
            {{ job.config.category }} ·
            {{ busy ? "运行中" : job.status === "运行中" ? "待恢复" : job.status }}
          </h2>
          <button v-if="busy" :disabled="stop" @click="stop = true">
            {{ stop ? "暂停中…" : "本步结束后暂停" }}
          </button>
        </div>
        <p>
          {{ job.config.sites.join(" / ") }} · {{ job.config.zip }} · 每款 {{ job.config.qty }} 件 ·
          最低利润率 {{ job.config.margin }}% · 关键词 {{ job.terms?.join(" / ") || "待生成" }}
        </p>
        <div class="tools">
          <b>已完成 {{ job.done }} 步</b><span>待处理 {{ job.queue.length }}</span
          ><span>AI {{ job.calls }} / {{ job.config.maxCalls }} 次</span
          ><span>已用 {{ amount(job.elapsed / 60000) }} 分钟</span>
        </div>
        <p role="status" v-if="job.queue.length">
          {{ job.current || stages[job.queue[0].kind as keyof typeof stages] }} {{ busy ? progress : "" }}
        </p>
        <div v-if="!busy && job.queue.length" class="tools">
          <label>累计 AI 上限 <input type="number" v-model.number="calls" min="1" max="500" /></label>
          <label>总分钟数 <input type="number" v-model.number="minutes" min="1" max="720" /></label>
          <button class="primary" @click="execute(false)">继续 / 重试当前步骤</button>
        </div>
        <p>
          清单按本次任务快照计算，手动修改其他页面的费用或报价后需新建任务重算。恢复未完成任务可能重试中断的请求。
        </p>
        <p v-if="job.log.length">{{ job.log[0] }}</p>
        <details>
          <summary>
            任务日志 · 失败 {{ job.log.filter((s: string) => s.startsWith("失败")).length }} 步
          </summary>
          <div class="logs">
            <p v-for="(l, i) in job.log" :key="i">{{ l }}</p>
          </div>
        </details>
        <details>
          <summary>输入条件与费用快照</summary>
          <pre>{{ JSON.stringify(job.config, null, 2) }}</pre>
        </details>
      </section>
      <section class="card">
        <h2>市场初筛</h2>
        <Interest v-if="job.google" :data="job.google" />
        <p>
          采集 {{ job.hits.length }} 条 · 去重入库 {{ job.sample ?? "—" }} 件 · 深入研究
          {{ job.products.length }} 件
        </p>
        <p v-for="g in job.groups" :key="g.market + g.region">
          {{ g.market }} · {{ g.region }} · {{ g.total }} 件 · 竞争 {{ g.pressure.label }}
          {{ g.pressure.value ?? "" }} · 评价中位数 {{ g.pressure.median ?? "—" }}
        </p>
        <details>
          <summary>入选商品和过滤原因</summary>
          <p v-for="p in job.products" :key="p.id">
            {{ p.market }} · {{ p.title }} · V2.9 评分 {{ p.score ?? "—" }} · 覆盖 {{ p.coverage }}% ·
            {{ p.terms?.join(" / ") }}
          </p>
          <p v-for="(x, i) in job.filtered" :key="i">{{ x.market }} · {{ x.asin }} · {{ x.reason }}</p>
        </details>
      </section>
      <section class="card">
        <div class="tools">
          <h2>{{ job.queue.length ? "阶段结果" : "候选采购清单" }} · {{ selected.length }} 款</h2>
          <button class="primary" :disabled="!selected.length" @click="download(true)">导出候选 CSV</button>
          <button :disabled="!report.rows.length" @click="download(false)">导出全部核价</button>
        </div>
        <b
          >预计占用 ¥{{ amount(report.total) }} / ¥{{ job.config.budget }} · 剩余 ¥{{
            amount(job.config.budget - report.total)
          }}</b
        >
        <p>
          按单件利润降序分配预算，每个商品和货源最多选一次。需同款分
          ≥75、视觉疑似同款、固定规格价与库存满足采购量、供应商较低风险及利润达标。下单前复核销售包装、授权、报价和物流。
        </p>
        <div class="tools">
          <button
            v-for="d in ['全部', '候选', '待核与排除']"
            :key="d"
            :class="{ active: display === d }"
            @click="display = d"
          >
            {{ d }}
          </button>
        </div>
        <p v-if="!shown.length">
          {{ job.queue.length ? "等待核价结果" : "此分组无结果，请检查筛选条件、数据缺口及失败日志。" }}
        </p>
        <article v-for="r in shown" :key="JSON.stringify([r.p.id, r.offer])">
          <div class="tools">
            <b :class="{ ok: r.selected }">{{ r.reasonText }}</b><span
              >{{ r.p.market }} · {{ r.p.asin }} · {{ r.p.region }}</span
            >
            <button v-if="!busy && !job.queue.length && !r.issues.length" @click="exclude(r)">
              {{ r.excluded ? "恢复候选资格" : "人工排除" }}
            </button>
            <button class="link" @click="$emit('business', r.p, '1688 找货')">人工复核</button>
            <button class="link" @click="$emit('business', r.p, '同款比价')">精细测算</button
            ><button @click="$emit('business', r.p, '趋势与风险')">趋势与风险</button>
          </div>
          <a :href="r.p.url" target="_blank" rel="noreferrer">{{ r.p.title }} ↗</a>
          <template v-if="r.offer">
            <p>
              <a :href="r.link" target="_blank" rel="noreferrer">{{ r.vendor || r.offer }} ↗</a> ·
              {{ r.sku || "SKU 待核" }} · 库存 {{ r.stock ?? "未知" }} · 报价 ¥{{ r.yuan ?? "—" }} /
              {{ r.unit || "单位待核" }}
            </p>
            <div class="tools">
              <b>售价 ${{ amount(r.p.price) }}</b
              ><b>利润 ${{ amount(r.profit) }} / {{ amount(r.margin) }}%</b
              ><span>保本 ${{ amount(r.breakEven) }}</span
              ><span>头程 ¥{{ amount(r.shipping) }} · 整批 ¥{{ amount(r.budget) }}</span>
            </div>
            <details>
              <summary>
                同款 {{ r.score }} 分 · {{ r.verdict || "未完成视觉核对" }} · {{ r.risk }} ·
                {{ r.p.pack.assumed ? "包装含预设值" : "使用商品包装记录" }}
              </summary>
              <p>{{ r.reason }} · {{ r.visual }} · {{ r.specReason }}</p>
              <p>{{ r.riskNote }} · {{ dateText(r.at) }}</p>
              <p>毛重 {{ r.p.pack.kg }} kg · 整批计费 {{ r.billed }} kg</p>
            </details>
          </template>
        </article>
      </section>
    </template>
  </section>
</template>
<style scoped>
.workflow,
form {
  display: grid;
  gap: 16px;
  grid-template-columns: minmax(0, 1fr);
  overflow-wrap: anywhere;
}
.tools {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  margin: 12px 0;
}
.grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(155px, 1fr));
  gap: 12px;
  margin: 16px 0;
}
.grid input {
  display: block;
  width: 100%;
  margin-top: 5px;
}
.tools input[type="number"] {
  width: 90px;
}
select {
  max-width: 100%;
}
summary,
.ok {
  color: var(--ink);
  font-weight: 600;
}
summary {
  cursor: pointer;
}
p,
details {
  margin: 10px 0;
  color: var(--sub);
  font-size: 13px;
}
.logs,
pre {
  max-height: 280px;
  overflow: auto;
}
article {
  border-top: 1px solid var(--border);
  padding: 12px 0;
}
</style>
