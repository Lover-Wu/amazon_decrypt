<script setup lang="ts">
import { computed, ref, onMounted } from "vue";
import { api, dateText, type Product } from "./model";
const props = defineProps<{ item: Product }>();
type Point = { at: string; price: number; source: string };
const history = ref<Point[]>([]);
const issue = ref("");
const hover = ref<number>();
const days = ref(0);
onMounted(async () => {
  try {
    const p = props.item;
    const params = new URLSearchParams({ market: p.market || "Amazon US", region: p.region || "" });
    history.value = await api("prices/" + encodeURIComponent(p.asin) + "?" + params);
  } catch {
    issue.value = "暂时无法读取价格历史";
  }
});
const data = computed(() =>
  history.value.filter((p) => !days.value || Date.parse(p.at) >= Date.now() - days.value * 86400000),
);
const low = computed(() => Math.min(...data.value.map((p) => p.price)));
const high = computed(() => Math.max(...data.value.map((p) => p.price)));
const points = computed(() => {
  const ts = data.value.map((p) => Date.parse(p.at));
  const span = ts[ts.length - 1] - ts[0];
  return data.value.map((p, i) => ({
    ...p,
    x: span ? 18 + (564 * (ts[i] - ts[0])) / span : 300,
    y: high.value === low.value ? 76 : 128 - (104 * (p.price - low.value)) / (high.value - low.value),
  }));
});
const current = computed(() => points.value[hover.value ?? -1] || points.value.at(-1));
function highlight(e: MouseEvent) {
  const svg = e.currentTarget as SVGSVGElement;
  const transform = svg.getScreenCTM();
  if (!transform) return;
  const x = new DOMPoint(e.clientX, e.clientY).matrixTransform(transform.inverse()).x;
  hover.value = points.value.reduce(
    (i, p, j, all) => (Math.abs(p.x - x) < Math.abs(all[i].x - x) ? j : i),
    0,
  );
}
</script>
<template>
  <section class="history-chart">
    <div class="row wrap">
      <h3>历史价格 · 美元</h3>
      <select v-model="days" @change="hover = undefined" aria-label="历史价格时间范围">
        <option :value="0">全部记录</option>
        <option v-for="n in [7, 30, 90]" :value="n">近 {{ n }} 天</option>
      </select>
    </div>
    <small
      >{{ item.market || "Amazon US" }} · {{ item.region || "默认地区" }} ·
      {{ points.length }} 次有效报价</small
    >
    <template v-if="current">
      <div class="row wrap quote">
        <strong>${{ current.price.toFixed(2) }}　{{ dateText(current.at) }}</strong
        ><small>{{ current.source }}</small>
      </div>
      <svg
        class="plot"
        viewBox="0 0 600 150"
        role="img"
        aria-label="按实际采集时间绘制的价格曲线"
        @mousemove="highlight"
        @mouseleave="hover = undefined"
      >
        <path d="M18 24H582 M18 76H582 M18 128H582" stroke="#dce9e5" stroke-dasharray="5 5" />
        <polyline
          :points="points.map((p) => p.x + ',' + p.y).join(' ')"
          fill="none"
          stroke="#128462"
          stroke-width="3"
        />
        <circle
          v-for="(p, i) in points"
          :key="i"
          :cx="p.x"
          :cy="p.y"
          :r="p === current ? 6 : 4"
          fill="#128462"
          stroke="white"
        >
          <title>{{ dateText(p.at) }} · ${{ p.price }}</title>
        </circle>
      </svg>
      <div class="row wrap">
        <small>{{ dateText(points[0].at) }}</small><small>{{ dateText(points[points.length - 1].at) }}</small>
      </div>
      <p v-if="points.length === 1">只有一次报价，再次采集后可比较变化。</p>
      <details>
        <summary>报价记录　最低 ${{ low.toFixed(2) }} · 最高 ${{ high.toFixed(2) }}</summary>
        <div class="row wrap" v-for="point in data.slice().reverse()">
          <span>{{ dateText(point.at) }}</span><small>{{ point.source }}</small
          ><strong>${{ point.price.toFixed(2) }}</strong>
        </div>
      </details>
    </template>
    <p v-else>{{ issue || "所选时段没有带采集时间的有效美元报价。" }}</p>
  </section>
</template>
