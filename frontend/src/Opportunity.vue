<script setup lang="ts">
import { computed } from "vue";
import { categories } from "./selection.js";
const props = defineProps<{ groups: any[]; rows: any[]; selected: string; day: string; keyword: string }>();
defineEmits<{ filter: [string]; refresh: [] }>();
const pct = (v: number | null) => (v == null ? "—" : v.toFixed(1) + "%");
const total = computed(() => props.rows.filter((x) => x.tags.length).length);
const stats = computed(() =>
  categories.map((name, i) => ({
    name,
    count: props.rows.filter((x) => x.tags.includes(name)).length,
    rule: [
      "近月购买 ≥500，竞争分 <40",
      "采购 ≤$10，利润率 ≥25%",
      "首次入库 ≤30 天，购买提示增长 ≥25% 且当前 ≥100",
      "评价 <100，购买 ≥500",
      "至少 3 条差评，同主题至少 2 条且占比 ≥40%",
      "售价 ≥采购价的 3 倍",
      "同邮编确认同款，Amazon 购买 ≥500，Walmart 竞争分低至少 15 分",
      "参考计费重 ≤1 kg，利润率 ≥25%",
    ][i],
  })),
);
</script>
<template>
  <div class="opportunities">
    <section class="card">
      <div class="row wrap">
        <h2>商机发现 · {{ total }} 件</h2>
        <button @click="$emit('refresh')">重新扫描</button>
      </div>
      <p>
        {{ day }} UTC ·
        按当前平台、邮编和关键词自动扫描，已排除标记高风险和已知无正利润的商品。未测算利润的线索仍需核价。
      </p>
      <div class="chips">
        <button
          v-for="s in stats"
          :key="s.name"
          :aria-pressed="selected === s.name"
          @click="$emit('filter', selected === s.name ? '' : s.name)"
        >
          <b>{{ s.name }} · {{ s.count }}</b
          ><small>{{ s.rule }}</small>
        </button>
      </div>
      <div class="row wrap">
        <button :class="{ active: selected === '全部商机' }" @click="$emit('filter', '全部商机')">
          查看全部商机
        </button>
        <button class="link" @click="$emit('filter', '')">查看全部商品</button>
        <b v-if="selected">已筛选 · {{ selected }}</b>
      </div>
    </section>
    <details class="card" open>
      <summary>市场竞争分析 · {{ keyword || "全部样本" }} · {{ groups.length }} 个市场分组</summary>
      <p>
        同平台、同邮编分别统计，建议先搜索同一品类。趋势为近 30 天内间隔至少 7
        天的首末有效值变化均值，末次距今不超过 7 天。购买提示与商品覆盖率不代表真实销量或搜索量。
      </p>
      <div v-if="groups.length" class="horizontal">
        <table>
          <thead>
            <tr>
              <th>平台 / 邮编</th>
              <th>样本 / 近30天首次入库</th>
              <th>竞争分</th>
              <th>评价中位数</th>
              <th>首位品牌占比</th>
              <th>首位卖家占比</th>
              <th>前三购买占比</th>
              <th>购买趋势</th>
              <th>价格趋势</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="g in groups" :key="JSON.stringify([g.market, g.region])">
              <td>{{ g.market }} · {{ g.region || "未知" }}</td>
              <td>{{ g.total }} / {{ g.newCount }}</td>
              <td>{{ g.pressure.label }} {{ g.pressure.value ?? "" }}</td>
              <td>{{ g.pressure.median ?? "—" }}</td>
              <td v-for="name in ['brand', 'seller']" :key="name">
                {{ pct(g[name].share) }}<small>{{ g[name].unique }} 家 · 已知 {{ g[name].total }} 件</small>
              </td>
              <td>
                {{ pct(g.top) }}<small>已知 {{ g.demandCount }} 件</small>
              </td>
              <td>
                {{ pct(g.growth) }}<small>{{ g.growing }} 件</small>
              </td>
              <td>
                {{ pct(g.priceChange) }}<small>{{ g.prices }} 件</small>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <details v-if="groups.length">
        <summary>价格与评价分布 · 查看各区间件数</summary>
        <div class="dist" v-for="g in groups" :key="JSON.stringify([g.market, g.region])">
          <b>{{ g.market }} · {{ g.region || "未知" }}</b>
          <div v-for="(bands, i) in [g.priceBands, g.reviewBands]" :key="i">
            <p>
              {{ i ? "评价数" : "售价 USD" }} · 未知
              {{ g.total - bands.reduce((a: number, b: number) => a + b, 0) }} 件
            </p>
            <div class="bar" v-for="(n, j) in bands" :key="j">
              <span>{{
                (i ? ["<50", "50–199", "200–999", "≥1000"] : ["<10", "10–<25", "25–<50", "50–<100", "≥100"])[
                  Number(j)
                ]
              }}</span><meter min="0" :max="g.total" :value="n"></meter>{{ n }}
            </div>
          </div>
        </div>
      </details>
      <p>
        竞争分由评价中位数的对数（70%）和最大卖家样本占比（30%）组成，至少 3
        条评价数，评价和卖家覆盖率各需达到 50%。品牌和卖家占比分母为已知样本。前三购买占比需至少 5
        个已知值且覆盖达到 50%。
      </p>
    </details>
  </div>
</template>
<style scoped>
.card {
  margin-bottom: 16px;
}
.chips {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
  gap: 10px;
  margin: 14px 0;
}
.chips button {
  display: block;
  text-align: left;
  white-space: normal;
  height: auto;
  padding: 12px;
}
button[aria-pressed="true"],
.active {
  background: var(--lite);
  color: var(--ink);
  border-color: var(--ink);
}
small,
p {
  display: block;
  font-size: 12px;
  color: var(--sub);
  margin-top: 6px;
}
.horizontal {
  overflow: auto;
  margin: 14px 0;
}
table {
  width: 100%;
  white-space: nowrap;
}
th,
td {
  text-align: left;
  padding: 10px;
  border-bottom: 1px solid var(--border);
}
summary {
  cursor: pointer;
  font-weight: 600;
  color: var(--ink);
}
.dist {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 14px;
  padding: 12px 0;
  border-bottom: 1px solid var(--border);
}
.bar {
  display: grid;
  grid-template-columns: 70px 1fr 40px;
  align-items: center;
  gap: 8px;
}
meter {
  width: 100%;
}
</style>
