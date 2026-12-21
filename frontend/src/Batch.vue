<script setup lang="ts">
import { computed, ref, onMounted, onBeforeUnmount } from "vue";
import { api, dateText } from "./model";
import { availableRates, evaluate, shortlist } from "./batch.js";
type Offer = { id: string; title: string; vendor: string; url: string };
type Rate = { name: string; days: string; kg: number; yuan: number };
const props = defineProps<{
  product: { id: string; price: number | null };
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
        (action === "vision" ? "视觉识别" : "详情采集") +
        " · " +
        (selected.indexOf(item) + 1) +
        " / " +
        selected.length;
      progress.value = item.vendor || item.title;
      if (!force.value && records.value[id]?.[action]) {
        skipped++;
        continue;
      }
      try {
        const result = await request(id, action);
        records.value[id] = { ...records.value[id], [action]: result };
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
const winner = computed(() =>
  busy.value ? undefined : shortlist(ranking.value.filter((r) => !failures.value[r.offer.id])),
);
const verified = computed(() => selected.value && confirmed.value === token(selected.value));
</script>
<template>
  <section class="card batch24">
    <div class="heading24">
      <h2>批量采购研究</h2>
      <small>V2.4 · {{ items.length }} 个货源</small>
    </div>
    <div class="bar">
      <label
        >按列表顺序取前
        <input class="count" type="number" v-model="n" min="1" :max="items.length" /> 件</label
      >
      <label><input type="checkbox" v-model="force" :disabled="!!busy" /> 重新采集与识别</label>
    </div>
    <div class="bar">
      <button class="primary both24" :disabled="!!busy || !valid" @click="batch(['detail', 'vision'])">
        采集并识别
      </button>
      <button :disabled="!!busy || !valid" @click="batch(['detail'])">批量详情</button>
      <button :disabled="!!busy || !valid" @click="batch(['vision'])">批量 AI 识别</button>
      <button v-if="busy" @click="stop = true">当前项后停止</button>
    </div>
    <small
      >默认复用已保存的结果。AI
      会向已配置模型发送商品主图与货源图，可能产生费用。离开页面将停止后续处理。</small
    >
    <p class="progress24" aria-live="polite">{{ busy }} {{ progress }}</p>
    <h3>供应商综合排名</h3>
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
            <th>视觉判断</th>
            <th>采购筛选</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(r, i) in ranking" :key="r.offer.id" @click="emit('choose', r.offer.id)">
            <td>
              <button>
                {{ r.score == null ? "" : i + 1 + " · "
                }}{{ r.detail?.vendor || r.offer.vendor || r.offer.title }}</button
              ><small>{{ r.offer.id }} · {{ r.detail?.at ? dateText(r.detail.at) : "待采集" }}</small
              ><small class="warn" v-if="failures[r.offer.id]"
                >{{ failures[r.offer.id] }} · 旧数据仅供参考</small
              >
            </td>
            <td>
              {{ r.score ?? "—" }}<small>披露 {{ r.count }}/4</small>
            </td>
            <td>{{ r.yuan ? "¥" + r.yuan : r.range?.length ? "¥" + r.range.join("–") : "—" }}</td>
            <td>{{ r.verdict }}</td>
            <td>{{ failures[r.offer.id] ? "待重试" : r.issue || "可询样" }}</td>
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
      <p v-if="selected">
        参考渠道 {{ selected.name }} · {{ boxes }} 箱运费 ¥{{ total.toFixed(2) }}
        {{ verified ? "已手动确认" : "承运待核实" }}
      </p>
      <template v-if="winner"
        ><p>
          {{ winner.detail.vendor || winner.offer.vendor }} · {{ form.qty }} 件 × ¥{{ winner.yuan }} ·
          货款与物流 ¥{{ winner.result.budget.toFixed(2) }} · 单件利润 ${{
            winner.result.calc.profit.toFixed(2)
          }}
          · 利润率 {{ winner.result.calc.margin.toFixed(1) }}%
        </p>
        <button @click="emit('choose', winner.offer.id)">查看推荐货源</button></template
      >
      <small
        >只比较疑似同款、综合分
        ≥75、档位明确且达到目标利润率的货源。沿用上方汇率、国内运费、附加费与销售费用，用询价替换公斤运价，优先单件利润，同利润选高分。下单前核实样品、计量单位、授权和带电费用。</small
      >
    </div>
  </section>
</template>
<style scoped>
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
