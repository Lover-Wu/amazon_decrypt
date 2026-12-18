<script setup lang="ts">
import { computed } from "vue";
import { key, type Product } from "./model";
import { imageUrls, productTitle } from "./shared.js";
import { brand, quote, colors, usd } from "./market";
const props = defineProps<{ items: Product[] }>();
const measures = computed(() =>
  [
    { name: "商品价格", values: props.items.map(quote), unit: "美元", max: 0 },
    { name: "商品评分", values: props.items.map((p) => p.rating ?? null), unit: "满分 5", max: 5 },
    { name: "已识别 SKU", values: props.items.map((p) => p.variants?.length || null), unit: "款", max: 0 },
    { name: "评分数", values: props.items.map((p) => p.rating_count ?? null), unit: "条", max: 0 },
    { name: "评论数", values: props.items.map((p) => p.review_count ?? null), unit: "条", max: 0 },
  ]
    .filter((m) => m.values.some((v) => v != null))
    .map((m) => ({ ...m, scale: m.max || Math.max(1, ...m.values.map((v) => v ?? 0)) })),
);
</script>
<template>
  <section class="card visual">
    <div class="row wrap">
      <h2>指标对比</h2>
      <small>每组独立刻度 · 缺失数据以「—」表示</small>
    </div>
    <div class="compare-names">
      <div v-for="(p, i) in items" :key="key(p)" :style="{ '--series': colors[i] }" :title="productTitle(p)">
        <img v-if="imageUrls(p)[0]" :src="imageUrls(p)[0]" alt="" referrerpolicy="no-referrer" />
        <div>
          <b>{{ String.fromCharCode(65 + i) }} · {{ brand(p) || p.asin }}</b
          ><span>{{ productTitle(p) }}</span> <small>{{ p.asin }} · {{ p.region || "默认地区" }}</small>
        </div>
      </div>
    </div>
    <div class="measurements">
      <div v-for="(m, j) in measures">
        <div class="row">
          <b>{{ m.name }}</b
          ><small>{{ m.unit }}</small>
        </div>
        <div v-for="(v, i) in m.values" class="measure">
          <span>{{ String.fromCharCode(65 + i) }}</span>
          <div class="rail">
            <i v-if="v != null" :style="{ width: (100 * v) / m.scale + '%', background: colors[i] }"></i>
          </div>
          <strong>{{ v == null ? "—" : j === 0 ? usd(v) : v.toLocaleString() }}</strong>
        </div>
      </div>
    </div>
  </section>
</template>
