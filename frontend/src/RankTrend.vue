<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { api, dateText, key, type Product } from "./model";
import { colors, brand } from "./market";
type Point = { at: string; rank: number };
type Category = { category: string; points: Point[] };
const props = defineProps<{ items: Product[] }>();
const records = ref<Category[][]>([]);
const category = ref("");
const days = ref(0);
const loading = ref(true);
const issue = ref(false);
const code = (s: string) => s.trim().toLowerCase();
const categories = computed(() => {
  const groups = new Map<string, { label: string; count: number; points: number }>();
  for (const list of records.value)
    for (const c of list) {
      const k = code(c.category);
      const v = groups.get(k) || { label: c.category, count: 0, points: 0 };
      v.count++;
      v.points += c.points.length;
      groups.set(k, v);
    }
  return [...groups.values()].sort((a, b) => b.count - a.count || b.points - a.points);
});
watch(
  () => props.items.map(key).join("|"),
  async (_, __, onCleanup) => {
    let stale = false;
    onCleanup(() => (stale = true));
    loading.value = true;
    issue.value = false;
    records.value = [];
    const rows = await Promise.all(
      props.items.map(async (p) => {
        if (p.demo) return [];
        const params = new URLSearchParams({ market: p.market || "Amazon US", region: p.region || "" });
        try {
          return (await api("ranks/" + encodeURIComponent(p.asin) + "?" + params)) as Category[];
        } catch {
          if (!stale) issue.value = true;
          return [];
        }
      }),
    );
    if (stale) return;
    records.value = rows;
    category.value = categories.value[0]?.label || "";
    loading.value = false;
  },
  { immediate: true },
);
const series = computed(() =>
  props.items.map((item, i) => {
    const points = (
      records.value[i]?.find((r) => code(r.category) === code(category.value))?.points || []
    ).filter((p) => !days.value || Date.parse(p.at) >= Date.now() - days.value * 86400000);
    return {
      item,
      points,
      color: colors[i],
      latest: points.at(-1),
      delta: points.length > 1 ? points[0].rank - points.at(-1)!.rank : null,
    };
  }),
);
const all = computed(() =>
  series.value.flatMap((s) => s.points).sort((a, b) => Date.parse(a.at) - Date.parse(b.at)),
);
const start = computed(() => Date.parse(all.value[0]?.at)),
  end = computed(() => Date.parse(all.value.at(-1)?.at || ""));
const best = computed(() => Math.min(...all.value.map((p) => p.rank))),
  worst = computed(() => Math.max(...all.value.map((p) => p.rank)));
const x = (p: Point) =>
  end.value === start.value ? 340 : 76 + ((Date.parse(p.at) - start.value) / (end.value - start.value)) * 544;
const y = (p: Point) =>
  best.value === worst.value ? 90 : 18 + ((p.rank - best.value) / (worst.value - best.value)) * 144;
const ticks = computed(() => [
  ...new Set([best.value, Math.round((best.value + worst.value) / 2), worst.value]),
]);
const hover = ref<{ at: string; rank: number; asin: string }>();
watch([category, days], () => (hover.value = undefined));
</script>
<template>
  <section class="rank-trend">
    <div class="row wrap">
      <h2>BSR 排名趋势</h2>
      <div class="group" v-if="categories.length">
        <select v-model="category" aria-label="趋势榜单">
          <option v-for="c in categories" :value="c.label">
            {{ c.label }}{{ items.length > 1 ? " · " + c.count + " 件" : "" }}
          </option>
        </select>
        <select v-model="days" aria-label="排名时间范围">
          <option :value="0">全部时间</option>
          <option v-for="n in [7, 30, 90]" :value="n">近 {{ n }} 天</option>
        </select>
      </div>
    </div>
    <p v-if="issue">部分历史数据暂时无法读取，请稍后再试。</p>
    <p v-if="loading">正在读取排名…</p>
    <p v-else-if="!all.length">该范围内没有带时间的 BSR 记录。</p>
    <template v-else>
      <small>同一类目内，数字越小排名越靠前。变化以所选时段首次记录为基准。</small>
      <div class="rank-keys">
        <div v-for="s in series" :key="key(s.item)">
          <i :style="{ background: s.color }"></i
          ><span>{{ brand(s.item) }} {{ s.item.asin }} · {{ s.item.region || "默认地区" }}</span>
          <strong>{{ s.latest ? "#" + s.latest.rank.toLocaleString() : "暂无排名" }}</strong>
          <small v-if="s.latest"
            >{{
              s.delta == null
                ? "仅 1 次"
                : s.delta === 0
                  ? "持平"
                  : s.delta > 0
                    ? "↑ " + s.delta + " 名"
                    : "↓ " + -s.delta + " 名"
            }}
            · {{ s.points.length }} 次记录</small
          >
        </div>
      </div>
      <svg
        v-if="all.length > 1"
        class="rank-svg"
        viewBox="0 0 640 186"
        role="img"
        :aria-label="category + ' 排名趋势'"
        @mouseleave="hover = undefined"
      >
        <g v-for="t in ticks">
          <text x="65" :y="y({ rank: t, at: '' }) + 4" text-anchor="end">#{{ t.toLocaleString() }}</text>
          <line
            x1="76"
            x2="620"
            :y1="y({ rank: t, at: '' })"
            :y2="y({ rank: t, at: '' })"
            stroke="#dce6e1"
            stroke-dasharray="4 4"
          />
        </g>
        <g v-for="(s, i) in series" :key="key(s.item)">
          <polyline
            fill="none"
            :stroke="s.color"
            :stroke-dasharray="i % 2 ? '6 4' : undefined"
            stroke-width="2.5"
            :points="s.points.map((p) => x(p) + ',' + y(p)).join(' ')"
          />
          <circle
            v-for="p in s.points"
            :key="p.at"
            :cx="x(p)"
            :cy="y(p)"
            r="5"
            :fill="s.color"
            stroke="white"
            @mouseenter="hover = { ...p, asin: s.item.asin }"
            @click="hover = { ...p, asin: s.item.asin }"
          >
            <title>{{ s.item.asin }} · {{ dateText(p.at) }} · #{{ p.rank }}</title>
          </circle>
        </g>
      </svg>
      <div class="row wrap">
        <small>{{ dateText(all[0].at) }}</small
        ><strong v-if="hover">{{ hover.asin }} · {{ dateText(hover.at) }} · #{{ hover.rank }}</strong
        ><small v-if="all.length > 1">{{ dateText(all.at(-1)?.at) }}</small>
      </div>
      <details>
        <summary>查看排名记录</summary>
        <div v-for="s in series">
          <div v-for="p in s.points.slice().reverse()" class="row wrap">
            <small>{{ s.item.asin }} · {{ s.item.region || "默认地区" }}</small
            ><span>{{ dateText(p.at) }}</span
            ><strong>#{{ p.rank.toLocaleString() }}</strong>
          </div>
        </div>
      </details>
    </template>
  </section>
</template>
