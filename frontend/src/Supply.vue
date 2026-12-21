<script setup lang="ts">
import { matchEvidence } from "./matching.js";
import Batch from "./Batch.vue";
import { nextTick } from "vue";
import Procurement from "./Procurement.vue";
import { computed, ref, onMounted, onUnmounted } from "vue";
import { api, dateText, library, type Product } from "./model";
import { logistics, expenses, estimate, photo, signature, similarity } from "./supply.js";
import { Search, RefreshCw, Upload } from "lucide-vue-next";
type Offer = {
  id: string;
  title: string;
  vendor: string;
  image: string;
  url: string;
  yuan: number;
  moq?: number;
  score?: number;
  origin?: string;
  promo?: string;
};
const props = defineProps<{
  product: { id: string; title: string; price: number | null; original?: Product; keyword?: string };
  saved?: Record<string, string | number>;
}>();
const emit = defineEmits<{ saved: [] }>();
const cache = "pinyan.supply." + props.product.id;
const term = ref(props.product.keyword || ""),
  limit = ref(10),
  items = ref<Offer[]>([]),
  selected = ref(""),
  price = ref<number | string>(""),
  stamp = ref(""),
  last = ref("");
const custom = ref(""),
  active = ref(""),
  error = ref(""),
  note = ref(""),
  rateDate = ref(""),
  demo = ref(false),
  sort = ref("图片相似度");
const form = ref<Record<string, number | string>>({
  qty: 100,
  divisor: 6000,
  step: 0.5,
  minimum: 0,
  ...props.saved,
});
const base = computed(() => custom.value || props.product.original?.images?.[0] || "");
const matches = ref<{ asin: string; score: number; image: string; title: string }[]>([]);
async function localCompare() {
  active.value = "本地图片匹配中";
  error.value = note.value = "";
  matches.value = [];
  try {
    const source = await signature(base.value);
    const seen = new Set<string>();
    const pool = library.value.products
      .filter((p) => {
        if (!p.images?.[0] || p.demo || p.asin === props.product.original?.asin || seen.has(p.asin))
          return false;
        seen.add(p.asin);
        return true;
      })
      .slice(0, 50);
    await Promise.all(
      Array.from({ length: 4 }, async () => {
        while (pool.length) {
          const p = pool.shift()!;
          const image = p.images![0];
          try {
            const score = similarity(source, await signature(image));
            matches.value.push({ asin: p.asin, score, image, title: p.title || p.asin });
          } catch {
            /* Unavailable photos are omitted. */
          }
        }
      }),
    );
    matches.value.sort((a, b) => b.score - a.score);
    if (!matches.value.length) error.value = "商品库没有其他可读取的图片";
  } catch {
    error.value = "无法加载目标图，请换一张参考图";
  } finally {
    active.value = "";
  }
}
const discovery = ref("");
const best = computed(() => items.value.find((i) => i.id === selected.value));
const result = computed(() => estimate(props.product.price, price.value, form.value, best.value?.moq));
const values = computed(() =>
  items.value
    .map((o) => ({
      ...o,
      stats: estimate(props.product.price, o.id === selected.value ? price.value : o.yuan, form.value, o.moq),
    }))
    .sort((a, b) =>
      sort.value === "同款线索"
        ? matchEvidence(props.product.title, b, null).points -
            matchEvidence(props.product.title, a, null).points ||
          Number(!!b.origin) - Number(!!a.origin) ||
          (b.score ?? -1) - (a.score ?? -1)
        : sort.value === "人民币价格"
          ? a.yuan - b.yuan
          : sort.value === "单件利润"
            ? (b.stats?.calc?.profit ?? -Infinity) - (a.stats?.calc?.profit ?? -Infinity)
            : (b.score ?? -1) - (a.score ?? -1),
    ),
);
const fmt = (n?: number | null, unit = "$") => (n == null ? "—" : unit + n.toFixed(2));
let generation = 0;
const batchPanel = ref<InstanceType<typeof Batch>>();
const revision = ref(0);
async function choose(id: string) {
  const o = items.value.find((v) => v.id === id);
  if (o) {
    pick(o);
    await nextTick();
    showPurchase();
  }
}
function showPurchase() {
  document.getElementById("purchase23")?.scrollIntoView({ behavior: "smooth" });
}
function pick(o: Offer) {
  selected.value = o.id;
  price.value = o.yuan;
  note.value = "";
}
async function compare() {
  const version = ++generation;
  items.value.forEach((i) => delete i.score);
  if (!base.value || !items.value.length) return;
  active.value = "正在本机比图";
  try {
    const refImage = await signature(base.value);
    const queue = items.value.slice();
    await Promise.all(
      Array.from({ length: 4 }, async () => {
        while (queue.length && version === generation) {
          const offer = queue.shift()!;
          if (!offer.image) continue;
          try {
            const sig = await signature(offer.image);
            if (version === generation) offer.score = similarity(refImage, sig);
          } catch {
            /* unavailable images stay unrated */
          }
        }
      }),
    );
    if (!items.value.some((i) => i.score != null)) note.value = "货源图未加载，仍可按价格比较。";
  } catch {
    error.value = "目标主图无法加载，可上传本地参考图。";
  } finally {
    if (version === generation) active.value = "";
  }
}
function upload(e: Event) {
  const input = e.target as HTMLInputElement,
    f = input.files?.[0];
  input.value = "";
  if (!f) return;
  if (f.size > 6000000 || !/^image\/(jpeg|png|webp)$/.test(f.type)) {
    error.value = "请选 6 MB 内的 JPG、PNG 或 WebP";
    return;
  }
  if (custom.value) URL.revokeObjectURL(custom.value);
  matches.value = [];
  custom.value = URL.createObjectURL(f);
  error.value = "";
  void compare();
}
async function load(action: string) {
  active.value =
    action === "picture"
      ? "正在以图搜款"
      : action === "expand"
        ? "AI 正在扩搜"
        : action === "search"
          ? "正在搜索 1688"
          : "正在读取";
  error.value = note.value = "";
  try {
    const res = await api("sourcing", {
      product: props.product.id,
      term: term.value,
      limit: limit.value,
      action,
    });
    items.value = res.items;
    const d = res.discovery;
    discovery.value = d
      ? "上次扩展 · " +
        d.terms.join(" / ") +
        " · 新增 " +
        d.count +
        " 件" +
        (d.failed.length ? " · 未命中 " + d.failed.join(" / ") : "")
      : "";
    if (d) sort.value = "同款线索";
    stamp.value = res.at;
    last.value = res.term;
    if (res.term) term.value = res.term;
    if (action === "search" || !best.value) {
      selected.value = "";
      if (action === "search") price.value = "";
    }
    await compare();
    if (action === "search" && values.value.length) pick(values.value[0]);
  } catch (e) {
    error.value = String(e);
  } finally {
    active.value = "";
  }
}
async function fx() {
  active.value = "正在更新汇率";
  error.value = "";
  try {
    const r = await api("sourcing", { action: "exchange" });
    form.value.rate = r.rate;
    rateDate.value = r.date;
  } catch (e) {
    error.value = String(e);
  } finally {
    active.value = "";
  }
}
function example() {
  Object.assign(form.value, {
    qty: 100,
    kg: 0.4,
    length: 20,
    width: 18,
    height: 10,
    divisor: 6000,
    perKg: 45,
    step: 0.5,
    minimum: 1,
    domestic: 30,
    extra: 100,
    fulfillment: 4,
    other: 1,
    fee: 15,
    ads: 8,
    returns: 3,
    target: 15,
  });
  demo.value = true;
  note.value = "";
  error.value = "";
}
function draft() {
  localStorage.setItem(
    cache,
    JSON.stringify({
      form: form.value,
      price: price.value,
      selected: selected.value,
      rateDate: rateDate.value,
      demo: demo.value,
    }),
  );
  note.value = "已在当前浏览器保存试算参数";
}
async function save() {
  const r = result.value;
  if (!r?.calc || !confirm("将本次美元成本写入该商品的利润测算，覆盖原成本。请确认已核实所有费用。")) return;
  active.value = "正在保存";
  try {
    await api("business", { action: "cost", product: props.product.id, ...r.cost });
    draft();
    emit("saved");
    note.value = "已同步选品排行和利润测算";
  } catch (e) {
    error.value = String(e);
  } finally {
    active.value = "";
  }
}
onMounted(async () => {
  const raw = localStorage.getItem(cache);
  if (raw) {
    try {
      const d = JSON.parse(raw);
      form.value = d.form;
      price.value = d.price;
      selected.value = d.selected;
      rateDate.value = d.rateDate;
      demo.value = d.demo;
    } catch {}
  }
  await load("view");
});
onUnmounted(() => {
  generation++;
  if (custom.value) URL.revokeObjectURL(custom.value);
});
</script>
<template>
  <section class="supply">
    <div class="card">
      <div class="intro22">
        <img v-if="base" :src="custom || photo(base)" alt="目标商品" />
        <div>
          <h2>1688 货源对比</h2>
          <small>目标售价 {{ fmt(product.price) }} · 列表相似度在本机计算</small>
        </div>
        <label class="upload"
          ><Upload />换参考图<input
            hidden
            type="file"
            accept="image/jpeg,image/png,image/webp"
            :disabled="!!active"
            @change="upload"
        /></label>
      </div>
      <button v-if="base" :disabled="!!active" @click="localCompare">对比商品库主图</button>
      <div v-if="matches.length" class="local22">
        <small>本地商品库 · 最多比较最近 50 件，按外观展示前 5 件，非供应商报价</small>
        <div class="group">
          <a
            v-for="m in matches.slice(0, 5)"
            :key="m.asin"
            :title="m.title"
            :href="'https://www.amazon.com/dp/' + m.asin"
            rel="noreferrer"
            target="_blank"
          >
            <img :src="photo(m.image)" alt="相似商品" /><small>{{ m.asin }} · {{ m.score }} 分</small></a
          >
        </div>
      </div>
      <form class="group query" @submit.prevent="load('search')">
        <input
          type="search"
          required
          maxlength="60"
          v-model.trim="term"
          placeholder="中文货源关键词，例如 头戴式蓝牙耳机"
          aria-label="货源关键词"
        />
        <label>件数 <input type="number" required min="1" max="30" v-model.number="limit" /></label>
        <button class="primary" :disabled="!!active"><Search />{{ active || "搜索货源" }}</button>
      </form>
      <div class="tools25">
        <button class="image25" :disabled="!!active" @click="load('picture')">1688 以图搜款</button
        ><button class="expand25" :disabled="!!active" @click="load('expand')">AI 自动扩搜</button>
      </div>
      <small
        >图搜会将入库主图发送至
        1688，临时参考图仅用于本机对比。扩搜会将标题交给模型，分组搜索并去重追加。件数为新增上限。</small
      >
      <p v-if="discovery" class="notice">{{ discovery }}</p>
      <p v-if="error" class="alert">{{ error }}</p>
      <template v-if="items.length">
        <div class="row wrap">
          <small>{{ last }} · {{ items.length }} 件 · {{ dateText(stamp) }}</small
          ><select aria-label="排序" v-model="sort">
            <option>同款线索</option>
            <option>图片相似度</option>
            <option>人民币价格</option>
            <option>单件利润</option>
          </select>
        </div>
        <div class="offers22">
          <div v-for="o in values" :key="o.id" :class="['offer22', { chosen: selected === o.id }]">
            <button @click="pick(o)" :disabled="!!active">
              <img v-if="o.image" :src="photo(o.image)" loading="lazy" alt="货源图" />
              <span
                ><b>{{ o.title }}</b
                ><small>{{ o.vendor || "供应商未识别" }}</small
                ><strong
                  >¥{{ o.yuan }}　<small>{{ o.moq ? o.moq + " 件起" : "起订量待核实" }}</small></strong
                ></span
              >
            </button>
            <div class="row wrap">
              <small>相似度 {{ o.score ?? "—" }} · 利润 {{ fmt(o.stats?.calc?.profit) }}</small
              ><a :href="o.url" target="_blank" rel="noreferrer">查看 ↗</a>
            </div>
          </div>
        </div>
        <small
          >点击货源代入。相似度根据图像明暗、轮廓和颜色计算，不能确认同款。列表标价可能是低配或阶梯价，按实际规格核价。</small
        >
      </template>
      <p v-else>搜索后可按图片相似度和利润排序，也能直接填写人民币报价试算。</p>
    </div>
    <div class="card">
      <div class="row wrap">
        <h2>到仓成本与利润</h2>
        <button @click="example">填入示例费用</button>
      </div>
      <button v-if="best" @click="showPurchase">查看阶梯价、AI 识别与采购方案 ↓</button>
      <p v-if="best">已选 {{ best.vendor }} · {{ best.title }}</p>
      <p v-if="demo" class="alert">当前含示例参数，仅作敏感性试算。请核实重量、运价及全部费用。</p>
      <div class="row wrap">
        <small>{{
          rateDate ? "Frankfurter 参考汇率 · " + rateDate : "请填写实际结算汇率或获取参考值"
        }}</small><button @click="fx" :disabled="!!active"><RefreshCw />获取汇率</button>
      </div>
      <div class="grid22">
        <label
          >采购单价 ¥<input type="number" min="0" step="any" v-model.number="price" placeholder="供应商报价"
        /></label>
        <label v-for="(label, k) in logistics" :key="k"
          >{{ label
          }}<input
            :aria-label="label"
            type="number"
            min="0"
            step="any"
            v-model.number="form[k]"
            @input="k === 'rate' && (rateDate = '')"
            placeholder="待填"
        /></label>
      </div>
      <small
        >按单件包装尺寸乘采购量，以实重、体积重、最低计费重量中的最大值向上进位。其他物流费可含关税及附加费。</small
      >
      <p class="alert" v-if="best?.moq && Number(form.qty) < best.moq">采购量低于该货源起订量，暂不计算。</p>
      <div v-if="result" class="notice">
        实重 {{ result.actual.toFixed(2) }} kg · 体积重 {{ result.volume.toFixed(2) }} kg · 计费
        {{ result.billed.toFixed(2) }} kg · 整批物流 {{ fmt(result.shipping, "¥") }} · 采购及物流
        {{ fmt(result.budget, "¥") }}
      </div>
      <h3>销售费用与目标</h3>
      <div class="grid22">
        <label v-for="(label, k) in expenses" :key="k"
          >{{ label }}<input type="number" min="0" step="any" v-model.number="form[k]" placeholder="待填"
        /></label>
      </div>
      <div class="totals">
        <div
          v-for="(value, k) in {
            '采购 / 件': fmt(result?.purchase),
            '物流 / 件': fmt(result?.freight),
            '到仓 / 件': fmt(result?.landed),
            '利润 / 件': fmt(result?.calc?.profit),
            利润率: result?.calc?.margin == null ? '—' : result.calc.margin.toFixed(1) + '%',
            整批售罄利润: fmt(result?.total),
            保本售价: fmt(result?.calc?.breakEven),
            目标售价: fmt(result?.calc?.goal),
          }"
          :key="k"
        >
          <small>{{ k }}</small><strong :class="{ negative: value.includes('-') }">{{ value }}</strong>
        </div>
      </div>
      <p>美元试算随输入更新，缺失费用请核实，无费用填 0。费率与目标利润率合计须低于 100%。</p>
      <div class="group">
        <button @click="draft">保存本地试算</button
        ><button class="primary" :disabled="!!active || !result?.calc || demo" @click="save">
          同步利润测算</button
        ><label v-if="demo"><input type="checkbox" @change="demo = false" /> 已核实示例费用</label>
      </div>
      <p class="notice" v-if="note">{{ note }}</p>
    </div>
    <Batch
      v-if="items.length"
      ref="batchPanel"
      :key="product.id + stamp"
      :product="product"
      :items="values"
      :form="form"
      :demo="demo"
      @choose="choose"
      @updated="
        (id) => {
          if (id === selected) revision++;
        }
      "
    />
    <Procurement
      v-if="best"
      :key="product.id + best.id + best.image + revision"
      @reviewed="batchPanel?.inspect(best!.id)"
      :product="product"
      :offer="best"
      :form="form"
      :demo="demo"
      :price="price"
      @quote="price = $event"
    />
  </section>
</template>
<style scoped>
.tools25 {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 12px 0;
}
.tools25 button {
  color: #07664e;
  background: #ebf7f2;
}
.local22 {
  margin-top: 12px;
}
.local22 a {
  flex-direction: column;
  gap: 4px;
  padding: 8px;
}
.intro22 {
  margin-bottom: 12px;
}
.card {
  margin-bottom: 16px;
}
.intro22,
.upload {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.upload {
  cursor: pointer;
  color: var(--ink);
  margin-left: auto;
}
img {
  width: 74px;
  height: 74px;
  object-fit: contain;
  border-radius: 9px;
}
.query,
.grid22,
.totals,
.notice {
  margin: 16px 0;
}
.query input[type="search"] {
  flex: 1;
  min-width: 180px;
}
.query input[type="number"] {
  width: 84px;
}
.offers22 {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 300px), 1fr));
  gap: 10px;
  max-height: 360px;
  overflow: auto;
  margin: 12px 0;
}
.offer22 {
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 10px;
  min-width: 0;
}
.chosen {
  border-color: var(--ink);
  background: #f0faf6;
}
.offer22 button {
  padding: 0;
  text-align: left;
  white-space: normal;
  justify-content: start;
  border: 0;
  background: transparent;
  width: 100%;
}
.offer22 b,
.offer22 button small {
  display: -webkit-box;
  -webkit-line-clamp: 1;
  -webkit-box-orient: vertical;
  overflow: hidden;
  overflow-wrap: anywhere;
}
.offer22 strong small {
  display: inline;
}
.offer22 a {
  color: var(--ink);
  font-size: 12px;
}
.offer22 .row {
  margin-top: 6px;
}
.grid22,
.totals {
  display: grid;
  gap: 12px;
  grid-template-columns: repeat(4, minmax(0, 1fr));
}
.grid22 label {
  color: var(--sub);
  font-size: 13px;
}
.grid22 input {
  margin-top: 5px;
  width: 100%;
}
.totals {
  padding: 16px;
  background: #f2f8f5;
  border-radius: 12px;
}
.totals strong {
  display: block;
  font-size: 19px;
  color: var(--ink);
  overflow-wrap: anywhere;
}
.totals .negative {
  color: #ac422a;
}
@media (max-width: 800px) {
  .grid22,
  .totals {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
