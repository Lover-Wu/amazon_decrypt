<script setup lang="ts">
import { ref, computed, watch, onMounted } from "vue";
import type { Item } from "./catalogItems";
import { api, dateText } from "./model";
import { signature, similarity, photo } from "./supply.js";
import {
  facts,
  labels,
  evidence,
  logistics,
  charges,
  shocks,
  defaults,
  estimate,
  scenarios,
} from "./comparison.js";
const props = defineProps<{
  base: Item;
  items: Item[];
  costs: Record<string, Record<string, string | number>>;
}>();
const emit = defineEmits<{ supply: []; saved: [] }>();
const id = props.base.id;
const error = ref(""),
  note = ref(""),
  busy = ref("");
function read(key: string, fallback: any) {
  try {
    return JSON.parse(localStorage.getItem("pinyan.compare." + key) || "null") ?? fallback;
  } catch {
    return fallback;
  }
}
function save(key: string, value: any) {
  try {
    localStorage.setItem("pinyan.compare." + key, JSON.stringify(value));
    return true;
  } catch {
    error.value = "浏览器存储空间不足，当前修改未保存";
    return false;
  }
}
const overrides = ref<Record<string, Record<string, string>>>(read("attributes", {}));
const decisions = ref<Record<string, string>>(read("pairs", {}));
const checks = ref<Record<string, any>>(read("checks", {}));
const pair = (p: Item) => JSON.stringify([id, p.id].sort());
const attrs = (p: Item): Record<string, string> => ({ ...facts(p), ...overrides.value[p.id] });
const imageKey = (p: Item) => JSON.stringify([id, p.id, attrs(props.base).image, attrs(p).image]);
const status = (p: Item) => decisions.value[pair(p)] || "待核对";
const term = ref(""),
  regionOnly = ref(false),
  site = ref(""),
  show = ref(8),
  showRejected = ref(false);
const candidates = computed(() => props.items.filter((p) => p.market !== props.base.market));
const platforms = computed(() => [...new Set(candidates.value.map((p) => p.market))]);
const matches = computed(() => {
  const a = attrs(props.base);
  return candidates.value
    .filter(
      (p) =>
        (!site.value || p.market === site.value) &&
        (!regionOnly.value || p.region === props.base.region) &&
        (showRejected.value || status(p) !== "已排除") &&
        [p.asin, p.title, p.brand, p.region].join(" ").toLowerCase().includes(term.value.toLowerCase()),
    )
    .map((p) => {
      const check = checks.value[imageKey(p)] || {};
      return { p, check, ...evidence(props.base, p, a, attrs(p), check) };
    })
    .sort((a, b) => Number(status(b.p) === "已确认") - Number(status(a.p) === "已确认") || b.score - a.score);
});
const group = computed(() => [props.base, ...candidates.value.filter((p) => status(p) === "已确认")]);
const edit = ref<Item>(),
  draft = ref<Record<string, string>>({});
function editFacts(p: Item) {
  edit.value = p;
  requestAnimationFrame(() => document.querySelector(".compare form")?.scrollIntoView({ block: "center" }));
  draft.value = attrs(p);
}
function apply(reset = false) {
  if (!edit.value) return;
  const p = edit.value;
  if (reset) delete overrides.value[p.id];
  else
    overrides.value[p.id] = Object.fromEntries(
      Object.entries(draft.value).filter(([k, v]) => v !== (facts(p) as Record<string, string>)[k]),
    );
  save("attributes", overrides.value);
  edit.value = undefined;
}
function decide(p: Item, state: string) {
  if (state === "已确认" && !confirm("请核对型号、包装数量、规格和销售地区。确认按相同销售单位比较？"))
    return;
  if (state) decisions.value[pair(p)] = state;
  else delete decisions.value[pair(p)];
  save("pairs", decisions.value);
}
async function compare(p: Item, ai = false) {
  if (ai && !confirm("向已配置的视觉模型发送两张公开商品主图，可能产生费用。继续？")) return;
  busy.value = p.id;
  error.value = "";
  const k = imageKey(p),
    images = [attrs(props.base).image, attrs(p).image];
  try {
    let result;
    if (ai) result = await api("business", { action: "compare_images", images });
    else {
      const [a, b] = await Promise.all(images.map((url) => signature(url)));
      result = { sim: similarity(a, b) };
    }
    checks.value[k] = { ...checks.value[k], ...result };
    save("checks", checks.value);
  } catch (e) {
    error.value = ai ? String(e) : "图片不可用，请检查公开主图或重新采集";
  } finally {
    busy.value = "";
  }
}
const money = (n?: number | null) => (n == null ? "—" : "$" + n.toFixed(2));
const percent = (n?: number | null) => (n == null ? "—" : n.toFixed(1) + "%");
const plan = ref<any>(
  read("plan." + id, {
    input: { ...defaults(logistics), fx: "", yuan: "" },
    shock: { discount: 10, freightUp: 20, adsUp: 5, fxDown: 5 },
    category: "通用",
    route: "标准",
    prices: {},
    source: "",
  }),
);
const p = computed(() => plan.value.input);
const fees = ref<Record<string, any>>(read("templates", {}));
const listKeys = computed(() => Object.keys(fees.value).map((k) => JSON.parse(k)));
const categories = computed(() => [...new Set(listKeys.value.map((k) => String(k[1])))]);
const routes = computed(() => [...new Set(listKeys.value.map((k) => String(k[2])))]);
const templateKey = (m: string) => JSON.stringify([m, plan.value.category.trim(), plan.value.route.trim()]);
const focus = ref(id);
const active = computed(() => group.value.find((x) => x.id === focus.value) || props.base);
const key = computed(() => templateKey(active.value.market));
const today = new Date().toLocaleDateString("sv-SE");
const current = ref<any>({});
const method = (m: string) =>
  m === "Amazon US" ? "FBA" : m === "Walmart" ? "WFS" : m === "eBay" ? "eBay 配送" : "自定义配送";
function load() {
  current.value = {
    ...defaults(charges),
    fee: "",
    base: "",
    divisor: 5000,
    step: 0.5,
    source: "",
    date: today,
    ...fees.value[key.value],
  };
}
const drafts = ref<Record<string, any>>({});
watch(
  key,
  (next, prev) => {
    if (prev) drafts.value[prev] = { ...current.value };
    if (drafts.value[next]) current.value = { ...drafts.value[next] };
    else load();
  },
  { immediate: true },
);
watch(plan, (v) => save("plan." + id, v), { deep: true });
const price = (x: Item) => (plan.value.prices[x.id] === "" ? x.price : (plan.value.prices[x.id] ?? x.price));
const rules = (x: Item) =>
  x.market === active.value.market
    ? current.value
    : (drafts.value[templateKey(x.market)] ?? fees.value[templateKey(x.market)]);
function valid(t: any) {
  return !!(
    t?.date &&
    t.date <= today &&
    t.source?.trim() &&
    plan.value.category.trim() &&
    plan.value.route.trim()
  );
}
const rows = computed(() =>
  group.value.map((x) => {
    const t = rules(x);
    return { x, t, calc: valid(t) ? estimate(price(x), p.value, t) : null };
  }),
);
const result = computed(() => rows.value.find((r) => r.x.id === active.value.id)?.calc);
const tests = computed(() => scenarios(price(active.value), p.value, current.value, plan.value.shock));
function saveTemplate() {
  if (!valid(current.value) || !result.value) {
    error.value = "请检查来源、生效日期、费用、采购参数与售价";
    return;
  }
  if (fees.value[key.value] && !confirm("覆盖此平台、类目和运输方式的费用模板？")) return;
  fees.value[key.value] = { ...current.value };
  if (save("templates", fees.value)) {
    note.value = "费用模板已保存至本浏览器";
    error.value = "";
  }
}
function previous() {
  const c = props.costs[active.value.id];
  if (!c || !confirm("导入已存基础费用并重置该模板草稿。采购和头程保持不变，其他费用请避免重复计入。"))
    return;
  current.value = {
    ...defaults(charges),
    ...Object.fromEntries(["fee", "ads", "returns", "target", "other"].map((k) => [k, c[k]])),
    base: c.fulfillment,
    source: "本机已存成本（待核实）",
    date: today,
  };
}
async function sync() {
  const calc = result.value,
    x = active.value;
  if (
    !calc ||
    !confirm("将当前基准成本写入 " + x.market + " " + x.asin + "，覆盖原成本？试算售价不会保存到商品库。")
  )
    return;
  try {
    await api("business", { action: "cost", product: x.id, ...calc.cost });
    emit("saved");
    note.value = "已同步 " + x.asin + " 的基准成本";
  } catch (e) {
    error.value = String(e);
  }
}
const offers = ref<any[]>([]),
  offer = ref(""),
  skus = ref<any[]>([]),
  sku = ref(-1),
  stamp = ref("");
const snapshot = (x: Item) => dateText(x.original?.observed || x.updated);
const chosen = computed(() => offers.value.find((o) => o.id === offer.value));
onMounted(async () => {
  try {
    const res = await api("sourcing", { action: "view", product: id });
    offers.value = res.items;
    stamp.value = res.at;
  } catch (e) {
    error.value = String(e);
  }
});
watch(offer, async (value) => {
  skus.value = [];
  sku.value = -1;
  if (!value) return;
  try {
    const res = await api("sourcing", { action: "inspect", product: id, id: value });
    if (value === offer.value) skus.value = res.detail?.skus || [];
  } catch (e) {
    error.value = String(e);
  }
});
function adopt() {
  const row = sku.value < 0 ? chosen.value : skus.value[sku.value];
  if (!row?.yuan || row.partial || row.stock === 0) return;
  p.value.yuan = row.yuan;
  plan.value.sourcePrice = row.yuan;
  plan.value.source = [
    "1688",
    chosen.value.vendor,
    offer.value,
    row.name || "列表参考价",
    "¥" + row.yuan,
    dateText(stamp.value),
  ]
    .filter(Boolean)
    .join(" · ");
}
</script>
<template>
  <section class="compare">
    <div class="card">
      <div class="line">
        <h2>跨平台同款核对</h2>
        <button @click="$emit('supply')">为基准商品找 1688 货源 ↗</button>
      </div>
      <p>从已入库的其他平台筛选候选。分数仅表示匹配证据，冲突项需复核。人工决定按商品对双向保存。</p>
      <div class="line">
        <img v-if="attrs(base).image" :src="photo(attrs(base).image)" alt="基准主图" />
        <b
          >{{ base.market }} · {{ base.asin }} · {{ base.region }} · {{ base.title }} ·
          {{ money(base.price) }}</b
        >
        <button @click="editFacts(base)">基准规格</button>
      </div>
      <div class="line">
        <input v-model.trim="term" placeholder="候选标题、品牌、编号" />
        <select v-model="site">
          <option value="">所有其他平台</option>
          <option v-for="m in platforms" :key="m">{{ m }}</option>
        </select>
        <label><input type="checkbox" v-model="regionOnly" />同邮编</label>
        <label><input type="checkbox" v-model="showRejected" />含已排除</label>
        <a href="#profits">查看比价表 · {{ group.length }} 件 ↓</a>
      </div>
      <form v-if="edit" @submit.prevent="apply()" class="panel">
        <b>{{ edit.market }} · {{ edit.title }}</b>
        <div class="grid">
          <label v-for="(name, k) in labels" :key="k"
            >{{ name }}<input v-model.trim="draft[k]" maxlength="1500"
          /></label>
        </div>
        <div class="line">
          <button class="primary">保存修订</button
          ><button type="button" @click="apply(true)">恢复采集值</button
          ><button type="button" @click="edit = undefined">取消</button>
        </div>
        <small>仅用于比价。主图支持 Amazon、Walmart 和 eBay 的公开商品图片地址。</small>
      </form>
      <p v-if="!matches.length">暂无候选。可在全平台搜索采集其他零售平台的同款商品，或调整筛选条件。</p>
      <article v-for="{ p: x, score, same, conflicts, check } in matches.slice(0, show)" :key="x.id">
        <img v-if="attrs(x).image" :src="photo(attrs(x).image)" loading="lazy" alt="候选主图" />
        <div>
          <b
            >{{ x.market }} · {{ x.region || "地区未知" }} · {{ x.asin }} · {{ money(x.price) }} ·
            {{ status(x) }} · {{ score }} 分</b
          >
          <p>{{ x.title }}</p>
          <small
            >一致线索 · {{ same.join("、") || "暂缺" }}
            {{ check.sim != null ? " · 图片相似度 " + check.sim + "%" : "" }}</small
          >
          <p v-if="conflicts.length" class="warn">冲突 · {{ conflicts.join("、") }}</p>
          <p v-if="check.verdict">AI {{ check.verdict }} · {{ check.reason }}</p>
          <details>
            <summary>逐项对照</summary>
            <div class="scroll">
              <table>
                <thead>
                  <tr>
                    <th>字段</th>
                    <th>基准</th>
                    <th>候选</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="(name, k) in labels" :key="k">
                    <td>{{ name }}</td>
                    <td>{{ attrs(base)[k] || "—" }}</td>
                    <td>{{ attrs(x)[k] || "—" }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </details>
          <div class="line">
            <button @click="editFacts(x)">修订规格</button>
            <template v-if="attrs(base).image && attrs(x).image"
              ><button :disabled="!!busy" @click="compare(x)">图片比对</button
              ><button :disabled="!!busy" @click="compare(x, true)">AI 视觉核对</button></template
            ><small v-else>缺主图</small>
            <button v-if="status(x) !== '已确认'" class="primary" @click="decide(x, '已确认')">
              确认同款
            </button>
            <button v-if="status(x) === '待核对'" @click="decide(x, '已排除')">排除</button>
            <button v-else @click="decide(x, '')">
              {{ status(x) === "已确认" ? "取消匹配" : "恢复候选" }}
            </button>
          </div>
        </div>
      </article>
      <button v-if="matches.length > show" @click="show += 8">
        加载更多 · 剩余 {{ matches.length - show }}
      </button>
      <p v-if="busy">正在核对图片…</p>
      <p v-if="error" class="alert">{{ error }}</p>
    </div>
    <div id="profits" class="card">
      <h2>同款售价与利润 · USD</h2>
      <div class="panel" v-if="p.yuan > 0">
        <b
          >采购 ¥{{ p.yuan }} / 包装 · {{ p.fx > 0 ? money(p.yuan / p.fx) : "待填汇率" }} · 头程 ¥{{
            p.shipping
          }}</b
        >
        <p>
          {{ plan.source && p.yuan === plan.sourcePrice ? plan.source : "手填采购价" }} ·
          未含损耗、样品和包装费
        </p>
      </div>
      <p>仅比较基准商品和人工确认项。共用每个销售包装的采购和头程，报价按实际地区记录。点击平台编辑费用。</p>
      <div class="scroll">
        <table>
          <thead>
            <tr>
              <th>平台 / 编号</th>
              <th>邮编</th>
              <th>原价</th>
              <th>试算售价</th>
              <th>单件利润</th>
              <th>利润率</th>
              <th>保本价</th>
              <th>目标价</th>
              <th>费用来源</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="{ x, t, calc } in rows" :key="x.id" :class="{ picked: x.id === active.id }">
              <td>
                <button @click="focus = x.id">{{ x.market }} · {{ x.asin }}</button>
              </td>
              <td>
                {{ x.region || "—" }}<br /><small>{{ snapshot(x) }}</small>
              </td>
              <td>{{ money(x.price) }}</td>
              <td>
                <input
                  type="number"
                  min="0"
                  step="any"
                  :aria-label="x.market + ' 试算售价'"
                  :placeholder="String(x.price || '待填')"
                  v-model.number="plan.prices[x.id]"
                />
              </td>
              <td :class="{ warn: (calc?.profit ?? 0) < 0 }">{{ money(calc?.profit) }}</td>
              <td>{{ percent(calc?.margin) }}</td>
              <td>{{ money(calc?.breakEven) }}</td>
              <td>{{ money(calc?.goal) }}</td>
              <td>
                {{ t?.source || "待配置" }} {{ t?.date }}
                {{
                  x.market === active.market ? "· 当前编辑" : drafts[templateKey(x.market)] ? "· 会话值" : ""
                }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <small>切换平台暂存草稿，离开比价前请保存模板。空白试算价沿用采集价，清除输入可恢复。</small>
    </div>
    <div class="card">
      <h2>采购与物流 · 共用参数</h2>
      <div v-if="offers.length" class="line">
        <select v-model="offer">
          <option value="">选择已采集的 1688 货源</option>
          <option v-for="o in offers" :key="o.id" :value="o.id">
            {{ o.vendor }} · {{ o.title }} · ¥{{ o.yuan ?? "待核价" }}
          </option>
        </select>
        <select v-if="chosen" v-model.number="sku">
          <option :value="-1">列表参考价</option>
          <option
            v-for="(s, i) in skus"
            :key="i"
            :value="i"
            :disabled="s.partial || !s.yuan || s.stock === 0"
          >
            {{ s.name }} · ¥{{ s.yuan ?? "待核价" }} · 库存 {{ s.stock ?? "未知" }}
            {{ s.partial ? "未完整展开" : "" }}
          </option>
        </select>
        <button :disabled="!chosen || (sku < 0 && !chosen?.yuan)" @click="adopt">代入报价</button>
        <small>{{ dateText(stamp) }} · 核实起订量、规格与包装换算后再使用。</small>
      </div>
      <small v-else>暂无已保存的 1688 货源，可以先找货或手填采购价。</small>
      <p v-if="plan.source">上次代入 · {{ plan.source }}，以当前输入为准</p>
      <div class="grid">
        <label v-for="(name, k) in logistics" :key="k"
          >{{ name }}<input type="number" min="0" step="any" v-model.number="p[k]"
        /></label>
      </div>
      <p>
        采购损耗按良品率分摊。进口税以采购货值估算，仓储按 30 天折月，资金成本按采购、头程及税费合计计算。
      </p>
    </div>
    <div class="card">
      <h2>{{ active.market }} · {{ method(active.market) }} 费用模板</h2>
      <div class="line">
        <label>商品类目 <input v-model="plan.category" list="categories" /></label>
        <label>运输方式 <input v-model="plan.route" list="routes" /></label>
        <datalist id="categories">
          <option v-for="c in categories" :key="c">{{ c }}</option>
        </datalist>
        <datalist id="routes">
          <option v-for="r in routes" :key="r">{{ r }}</option>
        </datalist>
        <button @click="previous" :disabled="!costs[active.id]">导入已存基础费用</button>
      </div>
      <p>
        请按实际账单或费率表填写，初始零值表示未计入。履约按实重与体积重取大，超过首重后向上取整计费。固定配送费填在首重栏，续重费用填
        0。
      </p>
      <div class="grid">
        <label
          >来源 / 规则版本<input v-model.trim="current.source" placeholder="填写账单或费率表来源"
        /></label>
        <label>生效日期<input type="date" v-model="current.date" :max="today" /></label>
        <label v-for="(name, k) in charges" :key="k"
          >{{ name }}<input type="number" step="any" min="0" v-model.number="current[k]"
        /></label>
      </div>
      <div v-if="result" class="panel">
        <b
          >单件利润 {{ money(result.profit) }} · 利润率 {{ percent(result.margin) }} · 计费重
          {{ result.billed.toFixed(3) }} kg</b
        >
        <p>
          采购与包装 {{ money(result.cost.purchase) }} · 头程 {{ money(result.cost.freight) }} · 履约
          {{ money(result.cost.fulfillment) }} · 进口税 {{ money(result.duty) }} · 仓储
          {{ money(result.storage) }} · 资金 {{ money(result.interest) }} · 其他 {{ money(current.other) }} ·
          佣金、广告与退货 {{ money(result.variable) }}
        </p>
      </div>
      <p v-else class="warn">
        请补齐售价、采购价、汇率、费用来源、有效日期、佣金及首重费。计续重时需提供尺寸、重量、体积系数及步长。费率与目标利润率合计须低于
        100%。
      </p>
      <div class="line">
        <button class="primary" :disabled="!result" @click="saveTemplate">保存费用模板</button
        ><button @click="load">还原模板</button
        ><button :disabled="!result" @click="sync">同步该商品基准成本</button>
      </div>
      <small>配对、规格修订、模板与试算参数保存在本浏览器。同步后该商品的基础成本会写入本机数据库。</small>
      <p v-if="note" class="notice">{{ note }}</p>
      <p v-if="error" class="alert">{{ error }}</p>
    </div>
    <div class="card">
      <h2>{{ active.market }} · 利润敏感性分析</h2>
      <div class="grid">
        <label v-for="(name, k) in shocks" :key="k"
          >{{ name }}<input type="number" step="any" min="0" v-model.number="plan.shock[k]"
        /></label>
      </div>
      <div v-if="result" class="scroll">
        <table>
          <thead>
            <tr>
              <th>情景</th>
              <th>售价</th>
              <th>利润</th>
              <th>利润率</th>
              <th>保本价</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="entry in tests" :key="String(entry.name)">
              <td>{{ entry.name }}</td>
              <td>{{ money(entry.result?.sale) }}</td>
              <td :class="{ warn: (entry.result?.profit ?? 0) < 0 }">{{ money(entry.result?.profit) }}</td>
              <td>{{ percent(entry.result?.margin) }}</td>
              <td>{{ money(entry.result?.breakEven) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p>组合压力同时应用四项变化。无效参数显示为 —，情景不会覆盖基准成本。</p>
    </div>
  </section>
</template>
<style scoped>
.compare {
  display: grid;
  gap: 16px;
  min-width: 0;
  grid-template-columns: minmax(0, 1fr);
  overflow-wrap: anywhere;
}
.line,
article {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin: 12px 0;
}
article {
  border-top: 1px solid var(--border);
  padding-top: 14px;
  align-items: flex-start;
}
article > div,
.line b {
  flex: 1;
  min-width: 180px;
}
img {
  width: 76px;
  height: 76px;
  object-fit: contain;
}
p,
small {
  color: var(--sub);
  font-size: 13px;
  margin: 8px 0;
}
.grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(148px, 1fr));
  gap: 12px;
  margin: 14px 0;
}
.grid input {
  width: 100%;
  margin-top: 4px;
}
.panel,
.picked {
  background: var(--lite);
}
.panel {
  padding: 14px;
  border-radius: 10px;
}
.scroll {
  overflow: auto;
}
table {
  width: 100%;
  border-collapse: collapse;
  text-align: left;
  font-variant-numeric: tabular-nums;
}
td,
th {
  padding: 9px;
  border-bottom: 1px solid var(--border);
  min-width: 76px;
  max-width: 320px;
}
td input {
  width: 94px;
}
.warn {
  color: #aa361d;
}
select {
  max-width: 100%;
}
summary {
  cursor: pointer;
  color: var(--ink);
}
</style>
