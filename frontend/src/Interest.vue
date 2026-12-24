<script setup lang="ts">
import { computed } from "vue";
const props = defineProps<{ data: { label: string; points: [string, number][] } }>();
const peak = computed(() => props.data.points.reduce((a, b) => (a[1] >= b[1] ? a : b)));
const line = computed(() =>
  props.data.points
    .map((p, i) => [10 + (680 * i) / (props.data.points.length - 1), 110 - p[1]].join(","))
    .join(" "),
);
</script>
<template>
  <section v-if="data.points.length > 1">
    <h3>{{ data.label }}</h3>
    <svg viewBox="0 0 700 126" role="img" aria-label="Google Trends 搜索热度">
      <path d="M10 10H690 M10 60H690 M10 110H690" stroke="#dce5e1" />
      <polyline :points="line" fill="none" stroke="#08785c" stroke-width="2" />
      <circle
        v-for="(point, i) in data.points"
        :key="point[0]"
        :cx="10 + (680 * i) / (data.points.length - 1)"
        :cy="110 - point[1]"
        r="2"
        fill="#08785c"
      >
        <title>{{ point[0] }} · {{ point[1] }}</title>
      </circle>
    </svg>
    <p>
      {{ data.points[0][0] }} 至 {{ data.points.at(-1)?.[0] }} · 峰值 {{ peak[1] }}（{{ peak[0] }}） · 末期
      {{ data.points.at(-1)?.[1] }}
    </p>
    <small
      >来源 Google Trends · 相对搜索热度 0–100，不代表搜索量或销量。小于 1 的值绘制为
      0.5，末期可能不完整。</small
    >
  </section>
</template>
<style scoped>
svg {
  width: 100%;
  max-height: 200px;
}
small {
  color: var(--sub);
}
</style>
