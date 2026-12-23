<script setup lang="ts">
import { computed } from "vue";
import { Box, Layers, Star, Wallet, ArrowUpRight, ChevronRight } from "lucide-vue-next";
import { library, prices, dateText, type Product } from "./model";
import { productTitle, imageUrls } from "./shared.js";
defineEmits<{ navigate: [string]; open: [string]; detail: [Product]; range: [number, number] }>();
const stats = computed(() => {
  const ratings = library.value.products.flatMap((p) => (typeof p.rating === "number" ? [p.rating] : []));
  const mean = (values: number[]) => values.reduce((a, b) => a + b, 0) / values.length;
  return [
    { icon: Box, title: "在库商品", value: library.value.products.length, sub: "按站点、邮编与 ASIN 去重" },
    {
      icon: Layers,
      title: "调研批次",
      value: library.value.batches.length,
      sub: library.value.batches.reduce((n, b) => n + b.size, 0) + " 条商品快照",
    },
    {
      icon: Wallet,
      title: "平均报价",
      value: prices.value.length ? "$" + mean(prices.value).toFixed(2) : "—",
      sub: prices.value.length + " 件有报价",
    },
    {
      icon: Star,
      title: "平均评分",
      value: ratings.length ? mean(ratings).toFixed(2) : "—",
      sub: ratings.length + " 件有评分",
    },
  ];
});
const bands = computed(() => {
  const limits = [0, 100, 200, 400, 600, 1000, Infinity];
  return limits.slice(0, -1).map((low, i) => {
    const high = limits[i + 1];
    return {
      low,
      high,
      count: prices.value.filter((v) => v >= low && v < high).length,
      label: high === Infinity ? "≥ 1,000" : low + "–" + high,
    };
  });
});
const locations = computed(() => {
  const total = library.value.products.length;
  const groups = new Map<string, number>();
  for (const p of library.value.products)
    groups.set(p.region || "默认地址", (groups.get(p.region || "默认地址") || 0) + 1);
  return Array.from(groups, ([name, count]) => ({
    name,
    count,
    percent: Math.round((count * 100) / total),
  })).sort((a, b) => b.count - a.count);
});
</script>
<template>
  <div class="headline">
    <div>
      <h1>调研概览</h1>
      <p>基于本机商品库的最新记录 · Amazon 美国站</p>
    </div>
    <button class="primary" @click="$emit('navigate', '全平台搜索')">开始调研 <ArrowUpRight /></button>
  </div>
  <div class="stats">
    <article v-for="item in stats" :key="item.title" class="card stat">
      <span class="icon"><component :is="item.icon" /></span><span>{{ item.title }}</span
      ><b>{{ item.value }}</b
      ><small>{{ item.sub }}</small>
    </article>
  </div>
  <div class="dashboard">
    <section class="card">
      <div class="row">
        <h2>商品价格分布</h2>
        <small>美元 · 点击价格带查看商品</small>
      </div>
      <div class="bars" v-if="prices.length">
        <button v-for="b in bands" :key="b.low" :disabled="!b.count" @click="$emit('range', b.low, b.high)">
          <span
            :style="{ height: Math.max(2, (b.count * 76) / Math.max(...bands.map((x) => x.count))) + '%' }"
            ><b>{{ b.count }}</b></span
          ><small>{{ b.label }}</small>
        </button>
      </div>
      <p v-else>调研商品后可查看价格分布。</p>
    </section>
    <section class="card">
      <div class="row">
        <h2>配送地区</h2>
        <small>按邮编统计</small>
      </div>
      <div class="regions">
        <div v-for="group in locations" :key="group.name">
          <div class="row">
            <strong>{{ group.name }}</strong
            ><small>{{ group.count }} 件 · {{ group.percent }}%</small>
          </div>
          <div class="track"><i :style="{ width: group.percent + '%' }"></i></div>
        </div>
        <p v-if="!locations.length">还没有商品记录。</p>
      </div>
    </section>
    <section class="card">
      <div class="row">
        <h2>最近入库</h2>
        <button class="link" @click="$emit('navigate', '商品库')">全部商品 <ChevronRight /></button>
      </div>
      <button
        class="line"
        v-for="p in library.products.slice(0, 4)"
        :key="p.asin + p.region"
        @click="$emit('detail', p)"
      >
        <img v-if="imageUrls(p).length" :src="imageUrls(p)[0]" referrerpolicy="no-referrer" alt="" /><Box
          v-else
        />
        <div>
          <b>{{ productTitle(p) }}</b
          ><small>{{ p.asin }} · {{ p.region || "默认地址" }}</small>
        </div>
        <strong>{{ p.price || "—" }}</strong>
      </button>
    </section>
    <section class="card">
      <div class="row">
        <h2>最近调研</h2>
        <button class="link" @click="$emit('navigate', '调研历史')">全部记录 <ChevronRight /></button>
      </div>
      <button class="line" v-for="b in library.batches.slice(0, 4)" :key="b.id" @click="$emit('open', b.id)">
        <div>
          <b>{{ b.keyword }} · {{ b.region || "默认地址" }}</b
          ><small>{{ dateText(b.collected) }}</small>
        </div>
        <span class="tag">{{ b.size }} 件</span>
      </button>
    </section>
  </div>
</template>
