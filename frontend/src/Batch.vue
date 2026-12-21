<script setup lang="ts">
import { computed, ref, onMounted, onBeforeUnmount } from "vue";
import { csv, matchEvidence } from "./matching.js";
import { api, dateText } from "./model";
import { availableRates, evaluate, shortlist } from "./batch.js";
type Offer = { origin?: string; id: string; title: string; vendor: string; url: string };
type Rate = { name: string; days: string; kg: number; yuan: number };
const props = defineProps<{
  product: { title: string; id: string; price: number | null };
  items: Offer[];
  form: Record<string, number | string>;
  demo: boolean;
}>();
const emit = defineEmits<{ choose: [string]; updated: [string] }>();
const records = ref<Record<string, any>>({}),
  failures = ref<Record<string, string>>({});
const n = ref(Math.min(3, props.items.length)),
  busy = ref("加载中"),
  progress = ref(""),
  force = ref(false),
  stop = ref(false);
let gone = false;
onBeforeUnmount(() => {
  gone = true;
});
function request(id: string, action: string) {
  return api("sourcing", { product: props.product.id, id, action });
}
async function inspect(id: string) {
  try {
    records.value[id] = await request(id, "inspect");
  } catch (e) {
    failures.value[id] = String(e);
  }
}
defineExpose({ inspect });
onMounted(async () => {
  for (const item of props.items) {
    if (gone) return;
    await inspect(item.id);
  }
  busy.value = "";
});
const valid = computed(() => Number.isInteger(n.value) && n.value > 0 && n.value <= props.items.length);
async function batch(actions: string[]) {
  if (!valid.value || busy.value) return;
  const selected = props.items.slice(0, n.value);
  stop.value = false;
  let done = 0,
    skipped = 0,
    failed = 0;
  for (const item of selected) {
    if (gone || stop.value) break;
    const id = item.id;
    delete failures.value[id];
    for (const action of actions) {
      if (gone || stop.value) break;
      busy.value =
        (action === "spec" ? "AI 规格匹配" : action === "vision" ? "视觉识别" : "详情采集") +
        " · " +
        (selected.indexOf(item) + 1) +
        " / " +
        selected.length;
      progress.value = item.vendor || item.title;
      if (action === "spec" && (!records.value[id]?.detail?.skus?.length || failures.value[id])) {
        skipped++;
        continue;
      }
      if (
        !force.value &&
        records.value[id]?.[action] &&
        (action !== "detail" || records.value[id]?.detail?.skus !== undefined)
      ) {
        skipped++;
        continue;
      }
      try {
        const result = await request(id, action);
        records.value[id] = { ...records.value[id], [action]: result };
        if (action === "detail") delete records.value[id].spec;
        done++;
        if (!gone) emit("updated", id);
      } catch (e) {
        failed++;
        failures.value[id] = (failures.value[id] || "") + String(e);
      }
    }
  }
  busy.value = "";
  progress.value =
    (stop.value ? "已停止" : "已完成") +
    " · 新增或更新 " +
    done +
    " 项，复用 " +
    skipped +
    " 项，失败 " +
    failed +
    " 项";
}
const dims = { weight: "毛重 kg", l: "长 cm", w: "宽 cm", h: "高 cm" };
const box = ref({ weight: "", l: "", w: "", h: "" }),
  boxes = ref(1),
  battery = ref(true);
const quote = ref<{ rates: Rate[]; at: string; key: string }>(),
  loading = ref(false),
  error = ref(""),
  confirmed = ref("");
const signature = computed(() => JSON.stringify([box.value, boxes.value, props.form.qty, props.form.kg]));
const rates = computed<Rate[]>(() =>
  quote.value?.key === signature.value ? availableRates(quote.value.rates, battery.value) : [],
);
const selected = computed(() => rates.value.find((r) => confirmed.value === token(r)) || rates.value[0]);
function token(r: Rate) {
  return JSON.stringify([signature.value, battery.value, r.name, r.yuan, quote.value?.at]);
}
const total = computed(() =>
  selected.value && Number.isInteger(boxes.value) && boxes.value > 0 ? selected.value.yuan * boxes.value : 0,
);
async function fetchRates() {
  const key = signature.value;
  error.value = "";
  loading.value = true;
  confirmed.value = "";
  quote.value = undefined;
  try {
    if (!Number.isInteger(props.form.qty) || Number(props.form.qty) < 1) throw Error("请先填写采购件数");
    if (Number(box.value.weight) * boxes.value + 1e-6 < Number(props.form.kg) * Number(props.form.qty))
      throw Error("整批箱重小于商品总毛重，请核对采购量和箱规");
    if (!Number.isInteger(boxes.value) || boxes.value < 1 || boxes.value > Number(props.form.qty))
      throw Error("箱数须为正整数且不能超过采购数量");
    const res = await api("sourcing", { action: "freight", ...box.value });
    quote.value = { ...res, key };
  } catch (e) {
    error.value = String(e);
  } finally {
    loading.value = false;
  }
}
const ranking = computed(() =>
  props.items
    .map((o) => evaluate(o, records.value[o.id], props.product.price, props.form, total.value))
    .sort(
      (a, b) =>
        (b.score ?? -1) - (a.score ?? -1) || b.count - a.count || (a.yuan ?? Infinity) - (b.yuan ?? Infinity),
    ),
);
const minScore = ref(0),
  confidence = ref(0),
  ceiling = ref<number | string>(""),
  mode = ref("全部"),
  order = ref("同款优先");
const filtered = computed(() => {
  const list = ranking.value
    .map((r) => {
      const proof = matchEvidence(props.product.title, r.offer, records.value[r.offer.id]);
      const issue = failures.value[r.offer.id]
        ? "待重试"
        : proof.blocked
          ? "排除不同款或配件"
          : r.issue || (proof.points < 75 ? "同款依据不足" : "");
      return { ...r, proof, issue };
    })
    .filter(
      (r) =>
        (!minScore.value || (r.score ?? -1) >= minScore.value) &&
        r.proof.points >= confidence.value &&
        (!ceiling.value || (r.yuan && r.yuan <= Number(ceiling.value))) &&
        (mode.value === "全部" ||
          (mode.value === "可询样" && !r.issue) ||
          (mode.value === "疑似同款" && r.verdict === "疑似同款" && !r.proof.blocked)),
    );
  return order.value === "同款优先" ? list.sort((a, b) => b.proof.points - a.proof.points) : list;
});
function skuSummary(d: any) {
  return d?.skus
    ?.map(
      (s: any) =>
        s.name + " ¥" + (s.yuan ?? "待核") + " · " + (s.stock === 0 ? "缺货" : "库存 " + (s.stock ?? "待核")),
    )
    .join(" / ");
}
const comparisons = computed(() => filtered.value.filter((r) => r.sku));
function download() {
  const rows = [
    ["采购研究 V2.6", props.product.title, props.product.id, new Date().toLocaleString("zh-CN")],
    [
      "采购件数",
      props.form.qty,
      "目标售价 USD",
      props.product.price,
      "汇率",
      props.form.rate,
      "示例参数",
      props.demo ? "是" : "否",
    ],
    [
      "物流渠道",
      selected.value?.name || "未询价",
      "整批基础运费 CNY",
      total.value || "待核",
      "承运",
      verified.value ? "已手动确认" : "未核实",
      "报价时间",
      quote.value?.key === signature.value ? quote.value?.at : "",
    ],
    [
      "成本参数",
      JSON.stringify(props.form),
      "箱规",
      JSON.stringify(box.value),
      "箱数",
      boxes.value,
      "渠道确认",
      verified.value ? "已确认" : "未确认",
    ],
    [
      "方案",
      winner.value?.offer.url || "当前筛选无合格候选",
      "结论",
      winner.value ? "优先询样，核实授权、规格、税费与运费" : "暂缓采购，核实未通过项",
    ],
    ["同款分仅反映证据完整度，不能证明真伪或授权。以下为当前筛选结果。"],
    [
      "供应商",
      "货源标题",
      "来源",
      "供应商分",
      "披露指标数",
      "详情属性",
      "同款分",
      "依据",
      "AI 判断",
      "AI 说明",
      "匹配 SKU",
      "可用库存",
      "所有规格与报价",
      "供应商风险",
      "风险依据",
      "运费依据",
      "保本采购上限 CNY",
      "保本售价 USD",
      "整批利润 USD",
      "详情单价 CNY",
      "货款与物流 CNY",
      "单件利润 USD",
      "利润率 %",
      "采购筛选",
      "详情采集时间",
      "商品链接",
    ],
    ...filtered.value.map((r) => [
      r.detail?.vendor || r.offer.vendor,
      r.offer.title,
      r.offer.origin || "关键词",
      r.score,
      r.count,
      r.detail?.attributes,
      r.proof.points,
      r.proof.reason,
      r.verdict,
      records.value[r.offer.id]?.vision?.reason,
      r.sku?.name,
      r.sku?.stock,
      skuSummary(r.detail),
      r.risk.level,
      r.risk.reason,
      total.value ? "公开基础运价" : "表单试算",
      r.ceiling,
      r.result?.calc?.breakEven.toFixed(2),
      r.result?.total?.toFixed(2),
      r.yuan || r.range?.join("–"),
      r.result?.budget.toFixed(2),
      r.result?.calc?.profit?.toFixed(2),
      r.result?.calc?.margin?.toFixed(2),
      r.issue || "可询样",
      r.detail?.at,
      r.offer.url,
    ]),
  ];
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csv(rows)], { type: "text/csv;charset=utf-8" }));
  a.download = "采购方案-" + props.product.id.split("/").pop() + ".csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
const winner = computed(() =>
  busy.value ? undefined : shortlist(filtered.value.filter((r) => !failures.value[r.offer.id])),
);
const verified = computed(() => selected.value && confirmed.value === token(selected.value));
</script>
<template>
  <section class="card batch24">
    <div class="heading24">
      <h2>批量采购研究</h2>
      <small>V2.6 · {{ items.length }} 个货源</small>
    </div>
    <div class="bar">
      <label
        >按列表顺序取前
        <input class="count" type="number" v-model="n" min="1" :max="items.length" /> 件</label
      >
      <label><input type="checkbox" v-model="force" :disabled="!!busy" /> 重新采集与识别</label>
    </div>
    <div class="bar">
      <button
        class="primary both24"
        :disabled="!!busy || !valid"
        @click="batch(['detail', 'vision', 'spec'])"
      >
        采集并识别
      </button>
      <button :disabled="!!busy || !valid" @click="batch(['detail'])">批量详情</button>
      <button :disabled="!!busy || !valid" @click="batch(['vision'])">批量 AI 识别</button>
      <button class="spec26" :disabled="!!busy || !valid" @click="batch(['detail', 'spec'])">
        SKU 采集与匹配
      </button>
      <button v-if="busy" @click="stop = true">当前项后停止</button>
    </div>
    <small
      >默认复用已保存的结果。AI
      会向已配置模型发送比图所需主图或匹配所需的商品和规格信息，可能产生费用。离开页面将停止后续处理。</small
    >
    <p class="progress24" aria-live="polite">{{ busy }} {{ progress }}</p>
    <div class="heading24">
      <h3>供应商综合排名 · {{ filtered.length }} / {{ items.length }}</h3>
      <button class="export25" :disabled="!!busy || !filtered.length" @click="download">
        导出采购方案 CSV
      </button>
    </div>
    <div class="filters25">
      <label
        >排序<select v-model="order">
          <option>同款优先</option>
          <option>供应商优先</option>
        </select></label
      >
      <label
        >智能筛选<select class="mode25" v-model="mode">
          <option>全部</option>
          <option>疑似同款</option>
          <option>可询样</option>
        </select></label
      >
      <label>供应商最低分<input type="number" min="0" max="100" v-model="minScore" /></label>
      <label>同款最低分<input type="number" min="0" max="100" v-model="confidence" /></label>
      <label>单价上限 ¥<input type="number" min="0" v-model="ceiling" placeholder="不限，区间待核" /></label>
    </div>
    <small
      >同款置信度按型号名称 25、详情型号 25、品牌词 10（优先核对详情品牌）、视觉判断最高 40
      分计。分数代表证据匹配程度，不能证明正品或授权。筛选影响推荐与导出，批量任务按上方货源列表执行。</small
    >
    <p v-if="!filtered.length">暂无符合条件的货源，请调整筛选条件。</p>
    <small
      >按货源列示，入驻 ≥3 年、回头率 ≥30%、品质达标率 ≥98%、支揽率 ≥95% 各计 25
      分。缺失不加分，不足两项暂不排名。点击行查看详情。</small
    >
    <div class="scroll24">
      <table>
        <thead>
          <tr>
            <th>供应商</th>
            <th>综合分</th>
            <th>单价</th>
            <th>同款置信度</th>
            <th>采购筛选</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(r, i) in filtered" :key="r.offer.id" @click="emit('choose', r.offer.id)">
            <td>
              <button>{{ i + 1 + " · " }}{{ r.detail?.vendor || r.offer.vendor || r.offer.title }}</button
              ><small>{{ r.offer.id }} · {{ r.detail?.at ? dateText(r.detail.at) : "待采集" }}</small
              ><small class="warn" v-if="failures[r.offer.id]"
                >{{ failures[r.offer.id] }} · 旧数据仅供参考</small
              >
            </td>
            <td>
              {{ r.score ?? "—" }}<small>披露 {{ r.count }}/4</small>
            </td>
            <td>{{ r.yuan ? "¥" + r.yuan : r.range?.length ? "¥" + r.range.join("–") : "—" }}</td>
            <td class="proof25">
              <b>{{ r.proof.points }} 分 · {{ r.verdict }}</b
              ><small>{{ r.proof.reason }}</small>
            </td>
            <td>
              <small v-if="r.sku">{{ r.sku.name }} · {{ r.risk.level }}</small
              >{{ failures[r.offer.id] ? "待重试" : r.issue || "可询样" }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="heading24">
      <h3>中国 → 美国 · 物流询价</h3>
      <a href="https://www.aioexpress.com/calculate" target="_blank" rel="noopener">AIO 官网 ↗</a>
    </div>
    <small
      >填写单箱实际外包装，按同规格分箱独立计费。仅向物流商提交美国目的地、重量与尺寸。公开基础运价未含电池附加费、偏远费与关税。</small
    >
    <div class="dims">
      <label v-for="(title, k) in dims" :key="k"
        >{{ title }}<input type="number" min="0.1" step=".1" v-model="box[k]"
      /></label>
      <label>箱数<input type="number" min="1" v-model="boxes" /></label>
    </div>
    <div class="bar">
      <label><input type="checkbox" v-model="battery" /> 含电池，过滤普货</label
      ><button class="quote24" :disabled="loading" @click="fetchRates">
        {{ loading ? "正在询价…" : "获取实时运价" }}
      </button>
    </div>
    <p v-if="error" class="warn">{{ error }}</p>
    <template v-if="quote">
      <p v-if="quote.key !== signature">数量或箱规已变，请重新询价。</p>
      <template v-else>
        <small
          >{{ dateText(quote.at) }} · 共 {{ quote.rates.length }} 条，已过滤
          {{ quote.rates.length - rates.length }} 条。默认按最低价预估，勾选表示已向物流商确认承运。</small
        >
        <div class="routes24">
          <label v-for="r in rates" :key="token(r)"
            ><input type="radio" v-model="confirmed" :value="token(r)" /> 确认承运 · {{ r.name }} ·
            {{ r.days }} · {{ r.kg }} kg/箱 <b>¥{{ (r.yuan * boxes).toFixed(2) }}</b></label
          >
        </div>
      </template></template
    >
    <div class="heading24">
      <h3>规格利润对比</h3>
      <small
        >{{ props.demo ? "示例成本 · " : "" }}{{ total ? "AIO 公开基础运价" : "表单运费试算" }} ·
        {{ form.qty }} 件</small
      >
    </div>
    <small
      >缺货的匹配规格仅展示补货后的假设利润。风险按四项指标、披露完整度和品牌标注评估，不能代替验厂或授权核实。</small
    >
    <p v-if="!comparisons.length">请先运行「SKU 采集与匹配」，核对目标规格。</p>
    <div class="cards26">
      <article v-for="r in comparisons" :key="r.offer.id">
        <button @click="emit('choose', r.offer.id)">{{ r.detail.vendor || r.offer.vendor }}</button>
        <div>
          <b>AI 匹配 · {{ r.sku.name }}　¥{{ r.yuan ?? "待核" }}</b>
          <span class="warn">{{ r.issue || "可询样" }}</span>
        </div>
        <small>{{ skuSummary(r.detail) }}</small>
        <div
          v-if="r.result?.calc?.profit != null"
          class="profit26"
          :class="{ loss: r.result.calc.profit <= 0 }"
        >
          <small v-if="r.ceiling != null">{{
            r.ceiling > 0 ? "保本采购上限 ¥" + r.ceiling.toFixed(2) : "当前费用下零采购成本也无法盈利"
          }}</small><strong>单件 {{ r.result.calc.profit.toFixed(2) }} 美元</strong>
          <span>{{ r.result.calc.margin?.toFixed(1) }}%</span>
          <small
            >整批售完 {{ r.result.total?.toFixed(2) }} 美元 · 保本售价 ${{
              r.result.calc.breakEven.toFixed(2)
            }}</small
          >
        </div>
        <p v-else>请核对采购量、汇率、包装与各项费用。</p>
        <small>{{ r.risk.level }} · {{ r.risk.reason }}</small>
      </article>
    </div>
    <div class="decision24">
      <strong
        >{{ props.demo ? "示例试算 · " : ""
        }}{{
          busy
            ? "正在更新排名…"
            : winner
              ? verified
                ? "优先询样"
                : "候选方案 · 待确认承运"
              : "暂无符合条件的同款方案"
        }}</strong
      >
      <p v-if="!winner && comparisons.length && comparisons.every((r) => r.sku.stock === 0)">
        匹配规格均缺货，暂缓采购。请确认补货价格和时间。
      </p>
      <p v-if="selected">
        参考渠道 {{ selected.name }} · {{ boxes }} 箱运费 ¥{{ total.toFixed(2) }}
        {{ verified ? "已手动确认" : "承运待核实" }}
      </p>
      <template v-if="winner"
        ><p>
          {{ winner.detail.vendor || winner.offer.vendor }} · {{ winner.sku?.name }} · {{ form.qty }} 件 × ¥{{
            winner.yuan
          }}
          · 货款与物流 ¥{{ winner.result.budget.toFixed(2) }} · 单件利润 ${{
            winner.result.calc.profit.toFixed(2)
          }}
          · 利润率 {{ winner.result.calc.margin?.toFixed(1) }}%
        </p>
        <button @click="emit('choose', winner.offer.id)">查看推荐货源</button></template
      >
      <small
        >只比较疑似同款、综合分 ≥75、已读取的 SKU
        库存充足、档位明确且达到目标利润率的货源。沿用上方汇率、国内运费、附加费与销售费用，有询价时替换公斤运价，优先单件利润，同利润选高分。下单前核实样品、计量单位、授权和带电费用。</small
      >
    </div>
  </section>
</template>
<style scoped>
.cards26 {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(315px, 100%), 1fr));
  gap: 12px;
  margin: 14px 0;
}
.cards26 .warn {
  margin-left: 8px;
}
.cards26 article {
  border: 1px solid #dbe7e1;
  padding: 16px;
  border-radius: 14px;
  overflow-wrap: anywhere;
}
.cards26 button {
  color: #086551;
  background: none;
  border: none;
  text-align: left;
  padding: 0;
  height: auto;
  white-space: normal;
  margin-bottom: 8px;
}
.profit26 {
  background: #eef8f4;
  color: #09674e;
  padding: 12px;
  border-radius: 10px;
  margin: 10px 0;
}
.profit26 span {
  margin-left: 12px;
}
.loss {
  background: #fff4ed;
  color: #a23e20;
}

.filters25 {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(130px, 1fr));
  gap: 12px;
  margin: 12px 0;
}
.filters25 input,
.filters25 select {
  width: 100%;
  min-width: 0;
  display: block;
  margin-top: 4px;
}
.proof25 {
  max-width: 250px;
  white-space: normal;
  color: #07654f;
}
.export25 {
  color: #075d4b;
  background: #e7f6ef;
}

.batch24 {
  grid-column: 1/-1;
  min-width: 0;
  line-height: 1.6;
}
.heading24,
.bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin: 12px 0;
}
.heading24 {
  justify-content: space-between;
}
h2,
h3,
p {
  margin: 6px 0;
}
small {
  display: block;
  color: #526b66;
}
.count {
  width: 78px;
}
.scroll24,
.routes24 {
  overflow: auto;
  max-height: 360px;
  margin: 12px 0 22px;
}
table {
  width: 100%;
  min-width: 640px;
  text-align: left;
  border-collapse: collapse;
}
th,
td {
  padding: 10px;
  border-bottom: 1px solid #e3ece8;
}
th {
  position: sticky;
  top: 0;
  background: #f2f7f5;
}
tbody tr {
  cursor: pointer;
}
tbody tr:hover,
.decision24 {
  background: #eef8f4;
}
td button {
  padding: 0;
  border: 0;
  text-align: left;
  background: none;
  color: #086551;
  white-space: normal;
  height: auto;
}
.dims {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(98px, 1fr));
  gap: 10px;
  margin-top: 14px;
}
.dims input {
  width: 100%;
  min-width: 0;
  display: block;
}
.routes24 label {
  display: block;
  border-bottom: 1px solid #e3ece8;
  padding: 8px;
}
.routes24 b {
  float: right;
}
.decision24 {
  padding: 16px;
  border-radius: 12px;
  color: #095f49;
}
.warn {
  color: #a5301a;
}
</style>
