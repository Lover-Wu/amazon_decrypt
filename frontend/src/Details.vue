<script setup lang="ts">
import VisualCompare from "./VisualCompare.vue";
import RankTrend from "./RankTrend.vue";
import PriceHistory from "./PriceHistory.vue";
import { ref } from "vue";
import { ExternalLink, ArrowLeft, Star } from "lucide-vue-next";
import { type Product, counts, dateText, key } from "./model";
import { imageUrls, productTitle, specLabel, productStatus } from "./shared.js";
defineProps<{ items: Product[]; saved: string[] }>();
defineEmits<{ back: []; favorite: [Product]; reviews: [Product]; analyze: [] }>();
const skuSearch = ref<Record<string, string>>({});
function variants(p: Product) {
  const terms = (skuSearch.value[key(p)] || "").trim().toLowerCase().split(/\s+/);
  return p.variants?.filter((v) =>
    terms.every((t) => (v.asin + " " + Object.values(v.options || {}).join(" ")).toLowerCase().includes(t)),
  );
}
function label(name: string, value: string) {
  if (name === "尺寸" && /^[0-9]+\s*(GB|TB)$/i.test(value)) return "容量";
  return ({ service_provider: "运营商", product_grade: "成色" } as Record<string, string>)[name] || name;
}
const active = ref<Record<string, number>>({});
</script>
<template>
  <div class="row wrap">
    <button @click="$emit('back')"><ArrowLeft />返回</button
    ><button class="primary" @click="$emit('analyze')">AI 分析{{ items.length }}件商品</button>
  </div>
  <VisualCompare v-if="items.length > 1" :items="items" />
  <RankTrend v-if="items.length > 1" class="card gap" :items="items" />
  <div class="details" :class="{ multi: items.length > 1 }">
    <article class="card" v-for="p in items" :key="key(p)">
      <div class="intro">
        <div class="gallery" v-if="imageUrls(p).length">
          <a target="_blank" rel="noreferrer" :href="imageUrls(p)[active[key(p)] || 0]"
            ><img :src="imageUrls(p)[active[key(p)] || 0]" referrerpolicy="no-referrer" alt="商品大图"
          /></a>
          <div v-if="imageUrls(p).length > 1" class="strip">
            <button v-for="(img, i) in imageUrls(p)" :key="img" @click="active[key(p)] = i">
              <img :src="img" alt="切换图片" referrerpolicy="no-referrer" />
            </button>
          </div>
        </div>
        <div class="info">
          <div class="row">
            <span class="tag">{{ p.demo ? "示例" : productStatus(p) }} · {{ p.asin }}</span
            ><button class="link" @click="$emit('favorite', p)">
              <Star :fill="saved.includes(key(p)) ? 'currentColor' : 'none'" />收藏
            </button>
          </div>
          <h2>{{ productTitle(p) }}</h2>
          <button v-if="!p.demo" class="link" @click="$emit('reviews', p)">查看评论洞察 →</button>
          <div class="cost">{{ p.price || p.price_note || "暂无报价" }}</div>
          <small
            >{{ p.price_source ? p.price_source + " · " : "" }}{{ p.region || "默认地址" }} ·
            {{ dateText(p.observed) }}</small
          >
          <dl>
            <dt>商品评分</dt>
            <dd>{{ p.rating ?? "—" }} / 5</dd>
            <dt>评价与评论</dt>
            <dd>{{ counts(p).join(" · ") || "—" }}</dd>
            <dt>畅销榜排名</dt>
            <dd>
              <div v-for="rank in p.sales_ranks" :key="rank.category">
                #{{ rank.rank }} · {{ rank.category }}
              </div>
              {{ p.sales_ranks?.length ? "" : "暂无数据" }}
            </dd>
          </dl>
          <a
            v-if="!p.demo"
            class="link"
            target="_blank"
            rel="noreferrer"
            :href="'https://www.amazon.com/dp/' + p.asin"
            >查看 Amazon 原页 <ExternalLink
          /></a>
        </div>
      </div>
      <p v-if="p.reason" class="notice">{{ p.reason }}</p>
      <RankTrend v-if="items.length === 1 && !p.demo" :items="items" />
      <PriceHistory v-if="!p.demo" :item="p" />
      <section v-if="p.variants?.length" class="sku">
        <div class="row wrap">
          <h3>SKU 与规格 · {{ p.variants.length }} 款</h3>
          <small v-if="p.parent_asin">父 ASIN　{{ p.parent_asin }}</small>
        </div>
        <small>仅展示当前页面明确列出的选项和报价。未标价的规格显示「—」。</small>
        <input type="search" v-model="skuSearch[key(p)]" placeholder="搜索颜色、容量、尺寸或子 ASIN" />
        <p v-if="!variants(p)?.length">未找到匹配的规格</p>
        <div class="scroll">
          <table>
            <thead>
              <tr>
                <th>子 ASIN</th>
                <th>规格组合</th>
                <th>公开报价</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="sku in variants(p)" :key="sku.asin">
                <td>
                  <a :href="'https://www.amazon.com/dp/' + sku.asin" target="_blank" rel="noreferrer">{{
                    sku.asin
                  }}</a>
                  <span class="tag" v-if="sku.asin === p.asin">当前</span>
                </td>
                <td>
                  {{
                    Object.entries(sku.options || {})
                      .map(([name, v]) => label(name, v) + " · " + v)
                      .join(" / ") || "未标注规格"
                  }}
                </td>
                <td>{{ sku.price || "—" }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
      <p v-else-if="!p.demo">暂无 SKU 记录，可使用此 ASIN 重新采集公开规格。</p>
      <h3 v-if="p.bullet_points?.length">核心卖点</h3>
      <ul>
        <li v-for="point in p.bullet_points" :key="point">{{ point }}</li>
      </ul>
      <template v-if="p.description"
        ><h3>商品描述</h3>
        <p>{{ p.description }}</p></template
      >
      <details v-for="(fields, name, i) in p.product_details" :key="name" :open="i === 0">
        <summary>{{ specLabel(name) }}</summary>
        <dl v-if="fields && typeof fields === 'object'">
          <template v-for="(v, k) in fields" :key="k"
            ><dt>{{ specLabel(k) }}</dt>
            <dd>{{ v }}</dd></template
          >
        </dl>
        <p v-else>{{ fields }}</p>
      </details>
    </article>
  </div>
</template>
