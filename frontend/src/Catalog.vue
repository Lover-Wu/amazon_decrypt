<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Star, SlidersHorizontal, Download, Sparkles, Box } from "lucide-vue-next";
import { imageUrls, productTitle, productStatus } from "./shared.js";
import { key, filter as f, counts, defaults, type Product } from "./model";
const props = defineProps<{ items: Product[]; saved: string[]; selected: string[]; title: string }>();
defineEmits<{
  favorite: [Product];
  select: [Product];
  details: [Product[]];
  analyze: [];
  monitor: [];
  export: [string];
}>();
const advanced = ref(false);
const page = ref(1);
const pages = computed(() => Math.max(1, Math.ceil(props.items.length / 20)));
watch(
  () => props.items,
  () => (page.value = 1),
);
watch(
  () => f.value,
  () => {
    if (Object.values(f.value).some((v) => v !== "" && v !== "all")) advanced.value = true;
  },
);
defineExpose({ page });
</script>
<template>
  <section class="card tablecard">
    <div class="row wrap">
      <h2>
        {{ title }} <small>{{ items.length }} 件</small>
      </h2>
      <div class="group">
        <button
          :disabled="selected.length < 2"
          @click="
            $emit(
              'details',
              items.filter((p) => selected.includes(key(p))),
            )
          "
        >
          对比 ({{ selected.length }})
        </button>
        <button v-if="selected.length" @click="$emit('monitor')">加入监控</button>
        <button :disabled="!items.length" @click="$emit('analyze')"><Sparkles />AI 分析</button>
        <button :disabled="!items.length" @click="$emit('export', 'excel')"><Download />Excel</button>
        <button :disabled="!items.length" @click="$emit('export', 'json')">JSON</button>
      </div>
    </div>
    <div class="filters">
      <input type="search" v-model="f.text" placeholder="搜索商品、ASIN 或中文关键词" aria-label="筛选商品" />
      <select v-model="f.field" aria-label="搜索字段">
        <option value="all">全部字段</option>
        <option value="title">标题与编号</option>
        <option value="details">描述与参数</option>
        <option value="rank">排名类目</option>
      </select>
      <select v-model="f.sort" aria-label="排序">
        <option value="">默认排序</option>
        <option value="asc">价格从低到高</option>
        <option value="desc">价格从高到低</option>
        <option value="rating">评分从高到低</option>
      </select>
      <button @click="advanced = !advanced" :class="{ active: advanced }">
        <SlidersHorizontal />高级筛选</button
      ><button class="link" @click="f = { ...defaults }">清空</button>
    </div>
    <div v-if="advanced" class="extra">
      <label>最低价（美元）<input type="number" min="0" v-model="f.min" /></label>
      <label>最高价（美元）<input type="number" min="0" v-model="f.max" /></label>
      <label>最低评分<input type="number" min="0" max="5" step=".1" v-model="f.rating" /></label>
      <label>评分数上限<input type="number" min="0" v-model="f.reviews" /></label>
      <label>主榜排名上限<input type="number" min="1" v-model="f.rank" /></label>
      <label>配送邮编<input v-model="f.region" maxlength="5" /></label>
      <label>品牌<input v-model="f.brand" /></label>
      <label
        >详情状态<select v-model="f.status">
          <option value="">全部</option>
          <option value="collected">已采集</option>
          <option value="partial">部分采集</option>
          <option value="failed">采集失败</option>
          <option value="skipped">未采集</option>
        </select></label
      >
    </div>
    <div class="scroll">
      <table>
        <thead>
          <tr>
            <th>选择</th>
            <th>商品信息</th>
            <th>报价</th>
            <th>评分</th>
            <th>评价 / 评论</th>
            <th>畅销榜排名</th>
            <th>状态</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="p in items.slice((page - 1) * 20, page * 20)" :key="key(p)">
            <td>
              <input
                type="checkbox"
                :aria-label="'选择 ' + p.asin"
                :checked="selected.includes(key(p))"
                :disabled="selected.length >= 4 && !selected.includes(key(p))"
                @change="$emit('select', p)"
              />
            </td>
            <td>
              <button class="line" @click="$emit('details', [p])">
                <img
                  v-if="imageUrls(p).length"
                  :src="imageUrls(p)[0]"
                  loading="lazy"
                  referrerpolicy="no-referrer"
                  alt=""
                /><Box v-else />
                <div>
                  <b :title="productTitle(p)">{{ productTitle(p) }}</b><small
                    >{{ p.asin }} · {{ p.region || "默认地区" }}</small
                  >
                </div>
              </button>
            </td>
            <td>
              <strong>{{ p.price || "—" }}</strong><small>{{ p.price_source || p.price_note }}</small>
            </td>
            <td>{{ p.rating ?? "—" }}</td>
            <td>
              <small v-for="count in counts(p)" :key="String(count)">{{ count }}</small>{{
                counts(p).length ? "" : "—"
              }}
            </td>
            <td>
              <template v-if="p.sales_ranks?.length"
                >#{{ p.sales_ranks[0].rank }}<small>{{ p.sales_ranks[0].category }}</small></template
              ><template v-else>—</template>
            </td>
            <td>
              <span :class="['tag', { amber: p.status !== 'collected' }]">{{
                p.demo ? "示例" : productStatus(p)
              }}</span>
            </td>
            <td>
              <div class="group">
                <button class="link" @click="$emit('details', [p])">详情</button
                ><button
                  class="link"
                  :aria-label="saved.includes(key(p)) ? '取消收藏' : '收藏'"
                  @click="$emit('favorite', p)"
                >
                  <Star :fill="saved.includes(key(p)) ? 'currentColor' : 'none'" />
                </button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-if="!items.length" class="empty">暂无符合条件的商品，请调整筛选或开始调研。</p>
    <div class="pager" v-if="pages > 1">
      <button :disabled="page === 1" @click="page--">上一页</button>{{ page }} / {{ pages
      }}<button :disabled="page === pages" @click="page++">下一页</button>
    </div>
  </section>
</template>
