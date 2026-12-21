<script setup lang="ts">
import { computed, ref, onMounted } from "vue";
import { api, dateText } from "./model";
import { supplierRisk, skuIssue } from "./batch.js";
import { estimate, photo } from "./supply.js";
const props = defineProps<{
  product: { id: string; title: string; price: number | null };
  offer: { image: string; id: string; vendor: string; url: string; moq?: number; title: string };
  form: Record<string, string | number>;
  demo: boolean;
  price: number | string;
}>();
const emit = defineEmits<{ reviewed: []; quote: [number] }>();
type Tier = { low: number; high: number | null; yuan: number; unit: string; range: string[] };
type Detail = {
  skus?: { name: string; stock: number | null; yuan: number | null; dimension: string; partial: boolean }[];
  tiers: Tier[];
  vendor: string;
  attributes: string;
  title: string;
  at: string;
  badge: string;
  evidence: Record<string, { value: string; passed: boolean }>;
};
const spec = ref<{ index: number; at: string; model: string }>();
const detail = ref<Detail>(),
  vision = ref<{ reason: string; verdict: string; model: string; at: string }>(),
  targetImage = ref(""),
  busy = ref(""),
  error = ref("");
async function run(action: string) {
  busy.value = action;
  error.value = "";
  try {
    const data = await api("sourcing", { action, product: props.product.id, id: props.offer.id });
    if (action === "inspect") {
      targetImage.value = data.target;
      detail.value = data.detail;
      spec.value = data.spec;
      vision.value = data.vision;
    } else if (action === "detail") {
      detail.value = data;
      spec.value = undefined;
    } else if (action === "spec") spec.value = data;
    else vision.value = data;
    if (action !== "inspect") emit("reviewed");
  } catch (e) {
    error.value = String(e);
  } finally {
    busy.value = "";
  }
}
onMounted(() => run("inspect"));
const tier = computed(() =>
  detail.value?.tiers.find(
    (t) => Number(props.form.qty) >= t.low && (!t.high || Number(props.form.qty) <= t.high),
  ),
);
const metrics = computed(() => Object.entries(detail.value?.evidence || {}));
const grade = computed(() => {
  const n = metrics.value.length,
    good = metrics.value.filter(([, m]) => m.passed).length;
  return n < 2
    ? "公开指标不足"
    : (good === n ? "供应商指标良好" : good * 2 >= n ? "建议复核" : "谨慎评估") +
        " · " +
        good +
        "/" +
        n +
        " 项达标";
});
const routes = ref<
  {
    name: string;
    days: string;
    perKg: number | string;
    extra: number | string;
    minimum: number | string;
    step: number | string;
    divisor: number | string;
  }[]
>([]);
function add() {
  routes.value.push({
    name: "渠道 " + (routes.value.length + 1),
    days: "",
    perKg: "",
    extra: props.form.extra ?? "",
    minimum: props.form.minimum,
    step: props.form.step,
    divisor: props.form.divisor,
  });
}
const sku = computed(() => detail.value?.skus?.[spec.value?.index ?? -1]);
const risk = computed(() => supplierRisk(detail.value));
const warning = computed(() => (detail.value?.skus?.length ? skuIssue(sku.value, props.form.qty) : ""));
const price = computed(() =>
  detail.value?.skus?.length
    ? sku.value && !sku.value.partial
      ? detail.value.tiers.length > 1 && tier.value && !tier.value.range.length
        ? tier.value.yuan
        : sku.value.yuan
      : null
    : tier.value && !tier.value.range.length
      ? tier.value.yuan
      : props.price,
);
const ranking = computed(() => {
  if (detail.value && !tier.value) return [];
  const rows = [{ name: "当前渠道", days: "" }, ...routes.value];
  return rows
    .map((route) => ({
      ...route,
      r: estimate(
        props.product.price,
        price.value,
        { ...props.form, ...route },
        detail.value?.tiers[0]?.low ?? props.offer.moq,
      ),
    }))
    .filter((a) => a.r)
    .sort((a, b) => a.r!.shipping - b.r!.shipping);
});
const plan = computed(() => {
  const top = ranking.value[0],
    r = top?.r,
    c = r?.calc;
  const stop = vision.value?.verdict === "不同";
  return [
    props.demo ? "示例试算 · 不用于下单" : "采购预案 · 以供应商和物流商确认报价为准",
    "供应商" + risk.value.level + " · " + risk.value.reason,
    sku.value ? "匹配规格 · " + sku.value.name : "",
    stop
      ? "排除同款采购，建议更换货源。"
      : warning.value ||
        (!detail.value
          ? "先核对详情与起订量。"
          : !tier.value
            ? "采购数量未匹配报价档位。"
            : !sku.value && tier.value.range.length
              ? "请先按具体规格确认单价。"
              : c?.margin == null
                ? "请补全售价、汇率、包装和费用。"
                : c.margin < Number(props.form.target)
                  ? "未达目标利润率，建议议价或调整物流。"
                  : "测算达到目标，先索样核对型号、授权与质检报告。"),
    props.product.title + " · " + props.product.id,
    (detail.value?.vendor || props.offer.vendor) + " · " + grade.value,
    (detail.value?.title || props.offer.title) + " · " + props.offer.url,
    "视觉判断 · " + (vision.value?.verdict || "待比对") + "  " + (vision.value?.reason || ""),
    detail.value
      ? "报价采集于 " +
        dateText(detail.value.at) +
        " · " +
        metrics.value.map(([k, m]) => k + m.value).join("  ")
      : "尚未采集详情",
    r
      ? "采购 " +
        props.form.qty +
        " 件 × ¥" +
        price.value +
        "（" +
        (sku.value ? "SKU 报价" : tier.value && !tier.value.range.length ? "详情档位" : "表单参考价") +
        "） · 汇率 " +
        props.form.rate +
        " 元/美元"
      : "",
    r
      ? "最低运费 · " +
        top.name +
        " " +
        top.days +
        "  计费 " +
        r.billed.toFixed(2) +
        " kg · 物流 ¥" +
        r.shipping.toFixed(2) +
        " · 货款与物流合计 ¥" +
        r.budget.toFixed(2)
      : "暂无有效物流报价，请补充费用或调整数量。",
    c?.profit != null
      ? "按售价 $" +
        props.product.price +
        " 估算，单件利润 $" +
        c.profit.toFixed(2) +
        " · 利润率 " +
        c.margin!.toFixed(1) +
        "% · 整批售完利润 $" +
        r!.total!.toFixed(2)
      : "",
    "下单前确认计量单位、税费、带电运输限制及交期。",
  ]
    .filter(Boolean)
    .join("\n");
});
function download() {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob(["\ufeff", plan.value], { type: "text/plain;charset=utf-8" }));
  a.download = "采购方案-" + props.offer.id + ".txt";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
</script>
<template>
  <section id="purchase23" class="card procurement">
    <div class="row wrap">
      <h3>采购研究</h3>
      <small>单品核验</small><a :href="offer.url" target="_blank" rel="noopener">1688 原页 ↗</a>
    </div>
    <div class="pair23">
      <figure v-for="(url, index) in [targetImage, offer.image]" :key="index">
        <img v-if="url" :src="photo(url)" alt="" />
        <figcaption>{{ index ? "货源图" : "入库主图" }}</figcaption>
      </figure>
      <div>
        <strong>{{ detail?.title || offer.title }}</strong><small>{{ product.title }}</small>
      </div>
    </div>
    <div class="row wrap">
      <button class="primary detail23" :disabled="!!busy" @click="run('detail')">
        {{ busy === "detail" ? "正在读取…" : detail ? "更新详情与报价" : "采集详情与阶梯价" }}
      </button>
      <button class="vision23" :disabled="!!busy" @click="run('vision')">
        {{ busy === "vision" ? "正在比对…" : "AI 视觉识别" }}
      </button>
    </div>
    <small>点击视觉识别会将入库商品主图和货源图发送给已配置的模型。图片无法证明品牌授权。</small>
    <p class="warn" v-if="error">{{ error }}</p>
    <div v-if="vision" class="panel">
      <b>{{ vision.verdict }}</b> · {{ vision.model }} · {{ dateText(vision.at) }}
      <p>{{ vision.reason }}</p>
    </div>
    <template v-if="detail">
      <h4>{{ detail.vendor || offer.vendor }}　{{ detail.badge }}</h4>
      <strong>{{ grade }}</strong>
      <div class="row wrap">
        <span v-for="[k, m] in metrics" :key="k" :class="{ warn: !m.passed }">{{ k }} {{ m.value }}</span>
      </div>
      <small>内部筛选参考线为入驻 3 年、回头率 30%、品质达标率 98%、支揽率 95%。缺失项不计。</small>
      <details v-if="detail.attributes">
        <summary>查看商品属性</summary>
        <pre>{{ detail.attributes }}</pre>
      </details>
      <p>
        <b>供应商{{ risk.level }}</b> · {{ risk.reason }}
      </p>
      <h4>规格与库存</h4>
      <template v-if="detail.skus?.length">
        <div class="tiers">
          <div v-for="(s, i) in detail.skus" :key="i" :class="{ chosen: s === sku }">
            {{ s.dimension }} · {{ s.name }} {{ s === sku ? " · AI 匹配" : "" }}
            <strong>{{ s.yuan ? "¥" + s.yuan : "价格待核" }}</strong><small>{{
              s.partial ? "仅当前维度 · 待核" : s.stock === 0 ? "缺货" : "库存 " + (s.stock ?? "待核")
            }}</small>
          </div>
        </div>
        <button class="match26" :disabled="!!busy" @click="run('spec')">
          {{ busy === "spec" ? "正在核对…" : "AI 匹配目标规格" }}
        </button>
        <small>发送商品名称、目标属性和货源规格给已配置的模型。仅识别对应选项，版本与授权需另行确认。</small>
        <p v-if="spec" class="warn">
          {{ spec.index < 0 ? "未找到可靠匹配项" : warning }} · {{ spec.model }} · {{ dateText(spec.at) }}
        </p> </template
      ><small v-else>未读取到独立规格，请更新详情或核对原页。</small>
      <h4>阶梯报价 · {{ dateText(detail.at) }}</h4>
      <div class="tiers">
        <div v-for="t in detail.tiers" :key="t.low" :class="{ chosen: t === tier }">
          {{ t.high ? t.low + "–" + t.high : "≥ " + t.low }}{{ t.unit
          }}<strong>¥{{ t.range.length ? t.range.join("–") : t.yuan }}</strong>
        </div>
      </div>
      <small v-if="detail.skus?.length">下方方案采用匹配规格价，缺货时仅供试算。上方手动测算独立保留。</small>
      <button v-else-if="tier && !tier.range.length" @click="emit('quote', tier.yuan)">
        将当前档单价填入上方测算
      </button>
      <small v-else>{{ tier ? "规格价格不一，方案暂用表单价" : "请调整上方采购数量" }}</small>
    </template>
    <div class="row wrap">
      <h4>物流比价</h4>
      <button class="add23" @click="add">＋ 添加报价</button>
    </div>
    <small>沿用上方包装和国内运费，按整批物流费排序。其他渠道需手填报价，仅本次有效。</small>
    <div class="route" v-for="(s, i) in routes" :key="i">
      <label>渠道<input v-model="s.name" /></label
      ><label>时效<input v-model="s.days" placeholder="如 7 天" /></label>
      <label>元 / kg<input type="number" v-model="s.perKg" /></label>
      <label>附加费 ¥<input type="number" v-model="s.extra" /></label>
      <label>最低 kg<input type="number" v-model="s.minimum" /></label>
      <label>进位 kg<input type="number" v-model="s.step" /></label>
      <label>体积系数<input type="number" v-model="s.divisor" /></label>
      <button @click="routes.splice(i, 1)">移除</button>
    </div>
    <div class="line" v-for="(s, i) in ranking" :key="i">
      <b>{{ s.name }} {{ s.days }}</b
      ><span>{{ s.r!.billed.toFixed(2) }} kg</span><strong>¥{{ s.r!.shipping.toFixed(2) }}</strong>
    </div>
    <div class="panel">
      <div class="row wrap">
        <h4>选品采购方案</h4>
        <button @click="download">下载 TXT</button>
      </div>
      <pre>{{ plan }}</pre>
    </div>
  </section>
</template>
<style scoped>
#purchase23 {
  scroll-margin-top: 80px;
}
.pair23 {
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
  margin: 12px 0;
}
.pair23 div {
  flex: 1 1 210px;
}
figure {
  margin: 0;
  text-align: center;
  font-size: 12px;
}
figure img {
  width: 88px;
  height: 88px;
  object-fit: contain;
  border-radius: 10px;
  border: 1px solid #dee6e9;
}
.procurement .row {
  justify-content: flex-start;
  gap: 16px;
}

.procurement {
  grid-column: 1/-1;
  min-width: 0;
  overflow-wrap: anywhere;
  line-height: 1.7;
}
h4,
h3,
p {
  margin: 8px 0;
}
small {
  display: block;
  color: #58697b;
  margin: 6px 0;
}
.panel,
.route {
  background: #f4f7fa;
  border-radius: 14px;
  padding: 16px;
  margin-top: 12px;
}
pre {
  font: inherit;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  margin: 6px 0;
}
.tiers,
.route {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(132px, 100%), 1fr));
  gap: 10px;
  margin-bottom: 12px;
  align-items: end;
}
.tiers div {
  border: 1px solid #dde5ed;
  border-radius: 10px;
  padding: 12px;
}
.tiers strong {
  display: block;
  font-size: 18px;
}
.tiers .chosen {
  background: #e5f6f0;
  border-color: #59ad96;
  color: #09654f;
}
.line {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  padding: 9px 0;
  border-bottom: 1px solid #e2e9ef;
}
.line b {
  margin-right: auto;
}
input {
  width: 100%;
  min-width: 0;
}
.warn {
  color: #a43e20;
}
summary {
  cursor: pointer;
}
</style>
