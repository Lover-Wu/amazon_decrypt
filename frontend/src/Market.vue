<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { ChartPie, Package, Star, Wallet, ArrowRight } from "lucide-vue-next";
import { library, key, dateText, type Product } from "./model";
import { productTitle, imageUrls } from "./shared.js";
import {
  brand,
  brandGroups,
  median,
  quote,
  priceBands,
  competition,
  colors,
  percent,
  usd,
  ranks,
} from "./market";
const emit = defineEmits<{ detail: [Product[]] }>();
const market = ref("Amazon US"),
  region = ref(""),
  category = ref(""),
  width = ref(0),
  threshold = ref(1000);
const markets = computed(() => [...new Set(library.value.products.map((p) => p.market || "Amazon US"))]);
const site = computed(() => library.value.products.filter((p) => (p.market || "Amazon US") === market.value));
const regions = computed(() => [...new Set(site.value.map((p) => p.region || ""))]);
const local = computed(() => site.value.filter((p) => (p.region || "") === region.value));
const groups = computed(() => {
  const sums = new Map<string, number>();
  for (const p of local.value)
    for (const r of ranks(p)) sums.set(r.category, (sums.get(r.category) || 0) + 1);
  return [...sums].sort((a, b) => b[1] - a[1]);
});
watch(markets, (list) => {
  if (list.length && !list.includes(market.value)) market.value = list[0];
});
watch(
  regions,
  (list) => {
    if (!list.includes(region.value)) region.value = list[0] || "";
  },
  { immediate: true },
);
watch(market, () => (region.value = regions.value[0] || ""));
watch(region, () => (category.value = ""));
const items = computed(() =>
  local.value.filter((p) => !category.value || ranks(p).some((r) => r.category === category.value)),
);
const values = computed(() => items.value.flatMap((p) => (quote(p) == null ? [] : [quote(p)!])));
const ratings = computed(() =>
  items.value.flatMap((p) =>
    typeof p.rating === "number" && p.rating >= 0 && p.rating <= 5 ? [p.rating] : [],
  ),
);
const brands = computed(() => brandGroups(items.value));
const bands = computed(() => priceBands(items.value, width.value));
const field = ref<"rating_count" | "review_count">("review_count");
const metric = computed(() => (field.value === "review_count" ? "评论数" : "评分数"));
const competitionInfo = computed(() => competition(items.value, threshold.value, field.value));
const stats = computed(() => [
  { label: "样本商品", value: items.value.length, hint: "同地区每个 ASIN 取最新记录", icon: Package },
  {
    label: "已识别品牌",
    value: brands.value.filter((b) => brand(b.products[0])).length,
    hint: "覆盖 " + competitionInfo.value.total + " 件商品",
    icon: ChartPie,
  },
  {
    label: "价格中位数",
    value: usd(median(values.value)),
    hint: values.value.length
      ? "均价 " + usd(values.value.reduce((a, b) => a + b, 0) / values.value.length)
      : "无有效美元报价",
    icon: Wallet,
  },
  {
    label: "平均评分",
    value: ratings.value.length
      ? (ratings.value.reduce((a, b) => a + b, 0) / ratings.value.length).toFixed(2)
      : "—",
    hint: ratings.value.length + " 件有星级评分",
    icon: Star,
  },
]);
const slices = computed(() => {
  const list = brands.value.slice(0, 6);
  if (brands.value.length > 6)
    list.push({ name: "其余品牌及未识别项", products: brands.value.slice(6).flatMap((b) => b.products) });
  let angle = 0;
  return list.map((b, i) => {
    const begin = angle;
    angle += (360 * b.products.length) / items.value.length;
    return { ...b, color: colors[i], arc: colors[i] + " " + begin + "deg " + angle + "deg" };
  });
});
const bandName = (low: number, high: number) => "$" + low + " – " + high;
const selected = ref<string[]>([]);
const subset = ref<Product[]>([]),
  label = ref("");
const results = computed(() => (label.value ? subset.value : items.value));
const compared = computed(() => results.value.filter((p) => selected.value.includes(key(p))));
const maxCount = computed(() => Math.max(...bands.value.map((b) => b.products.length), 1));
const maxBand = computed(() => bands.value.filter((b) => b.products.length === maxCount.value));
const sample = ref<HTMLElement>();
function narrow(name = "", rows: Product[] = []) {
  label.value = name;
  subset.value = rows;
  selected.value = [];
  if (name) sample.value?.scrollIntoView({ behavior: "smooth", block: "start" });
}
watch([items, width], () => narrow());
const last = computed(() =>
  items.value
    .map((p) => p.observed)
    .filter(Boolean)
    .sort((a, b) => Date.parse(a!) - Date.parse(b!))
    .at(-1),
);
</script>
<template>
  <section class="market-view">
    <div class="headline">
      <div>
        <h1>市场大盘</h1>
        <p>按商品数统计本机样本，不代表平台销量或市场份额。</p>
      </div>
      <small>最近采集　{{ dateText(last) }}</small>
    </div>
    <div class="card group market-filters">
      <label v-if="markets.length > 1"
        >站点<select v-model="market">
          <option v-for="m in markets">{{ m }}</option>
        </select></label
      >
      <label
        >配送邮编<select v-model="region">
          <option v-for="z in regions" :value="z">{{ z || "默认地区" }}</option>
        </select></label
      >
      <label
        >BSR 类目<select v-model="category">
          <option value="">全部类目</option>
          <option v-for="[name, n] in groups" :value="name">{{ name }} · {{ n }} 件</option>
        </select></label
      >
      <small>{{ market }} · 仅统计同一邮编</small>
    </div>
    <p v-if="!items.length" class="empty">暂无匹配的样本，请切换类目或先采集商品。</p>
    <template v-else>
      <div class="stats">
        <article v-for="stat in stats" class="card stat">
          <span class="icon"><component :is="stat.icon" /></span>{{ stat.label }}<b>{{ stat.value }}</b
          ><small>{{ stat.hint }}</small>
        </article>
      </div>
      <div class="market-panels">
        <section class="card">
          <div class="row">
            <h2>品牌占比</h2>
            <small>占全部 {{ items.length }} 件样本</small>
          </div>
          <div class="share-body">
            <div
              class="ring"
              :style="{ background: 'conic-gradient(' + slices.map((b) => b.arc).join(',') + ')' }"
            >
              <div>
                <b>{{ items.length }}</b
                ><small>件商品</small>
              </div>
            </div>
            <div class="legend">
              <button v-for="b in slices" @click="narrow(b.name, b.products)">
                <i :style="{ background: b.color }"></i><span>{{ b.name }}</span
                ><small>{{ b.products.length }} 件</small
                ><b>{{ percent(b.products.length, items.length) }}</b>
              </button>
            </div>
          </div>
          <small>点击品牌查看商品。无明确品牌字段的样本归入未识别。</small>
        </section>
        <section class="card">
          <div class="row">
            <h2>价格带分析</h2>
            <select v-model="width" aria-label="价格分组间隔">
              <option :value="0">自动分组</option>
              <option v-for="w in [10, 25, 50, 100, 200]" :value="w">每 {{ w }} 美元</option>
            </select>
          </div>
          <div class="price-list">
            <button v-for="b in bands" @click="narrow(bandName(b.low, b.high), b.products)">
              <span>{{ bandName(b.low, b.high) }}</span
              ><span class="rail"><i :style="{ width: (b.products.length / maxCount) * 100 + '%' }"></i></span
              ><strong>{{ b.products.length }} 件</strong
              ><small>{{ percent(b.products.length, values.length) }}</small>
            </button>
            <p v-if="!values.length">暂无有效美元报价</p>
          </div>
          <small>{{ values.length }} 件有报价 · 含起价，不含上限，隐藏空区间</small>
        </section>
      </div>
      <section class="card pressure">
        <div class="row wrap">
          <h2>竞争程度分析</h2>
          <label
            ><select v-model="field" aria-label="竞争指标">
              <option value="review_count">评论数</option>
              <option value="rating_count">评分数</option></select
            >门槛<select aria-label="竞争门槛" v-model="threshold">
              <option v-for="n in [100, 500, 1000, 5000, 10000]" :value="n">
                {{ n.toLocaleString() }} 条
              </option>
            </select></label
          >
        </div>
        <div class="signals">
          <article>
            <small>品牌集中度 · HHI</small><b>{{ competitionInfo.hhi?.toLocaleString() ?? "—" }}</b>
            <p v-if="competitionInfo.leader">
              头部品牌占已识别样本 {{ percent(competitionInfo.top, competitionInfo.total) }}，共
              {{ competitionInfo.top }} 件。
            </p>
            <p v-else>缺少明确的品牌信息。</p>
          </article>
          <article>
            <small>达到{{ metric }}门槛的商品占比</small
            ><b>{{ percent(competitionInfo.strong.length, competitionInfo.rated.length) }}</b>
            <p>
              {{ competitionInfo.strong.length }} / {{ competitionInfo.rated.length }} 件达标，{{
                metric
              }}中位数 {{ competitionInfo.ratingMedian?.toLocaleString() ?? "—" }}。
            </p>
          </article>
          <article>
            <small>最密集价格带的商品占比</small><b>{{ percent(maxCount, values.length) }}</b>
            <p v-if="maxBand.length">
              {{ bandName(maxBand[0].low, maxBand[0].high) }} 有 {{ maxCount }} 件{{
                maxBand.length > 1 ? "，共 " + maxBand.length + " 个区间并列" : ""
              }}。
            </p>
            <p v-else>缺少商品报价。</p>
          </article>
        </div>
        <details>
          <summary>如何理解竞争程度？</summary>
          <p>
            HHI 为各已识别品牌商品数百分比的平方和，最高
            10,000。数值越高，样本越集中于少数品牌。达标比例越高，已有商品的{{
              metric
            }}积累越多。价格带占比越高，越多商品在同一价位竞争。缺失{{ metric }}的商品不计入该比例。
          </p>
          <p>样本少、类目混合或品牌缺失会影响判断。这些指标无法单独确定销量、利润或进入难度。</p>
        </details>
      </section>
      <section class="card market-rows" ref="sample">
        <div class="row wrap">
          <h2>{{ label || "样本商品" }} · {{ results.length }} 件</h2>
          <div class="group">
            <button class="link" v-if="label" @click="narrow()">全部样本</button
            ><button class="primary" :disabled="compared.length < 2" @click="emit('detail', compared)">
              可视化对比 ({{ compared.length }}/4)<ArrowRight />
            </button>
          </div>
        </div>
        <div v-for="p in results" :key="key(p)" class="sample-line">
          <input
            type="checkbox"
            v-model="selected"
            :value="key(p)"
            :aria-label="'选择 ' + p.asin"
            :disabled="selected.length >= 4 && !selected.includes(key(p))"
          />
          <button class="line" @click="emit('detail', [p])">
            <img
              v-if="imageUrls(p)[0]"
              :src="imageUrls(p)[0]"
              loading="lazy"
              alt=""
              referrerpolicy="no-referrer"
            />
            <div>
              <b>{{ productTitle(p) }}</b
              ><small>{{ brand(p) || "未识别" }} · {{ p.asin }} · 评分 {{ p.rating ?? "—" }}</small>
            </div>
            <strong>{{ usd(quote(p)) }}</strong>
          </button>
        </div>
      </section>
    </template>
  </section>
</template>
