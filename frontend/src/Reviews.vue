<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { MessageSquareText, RefreshCw, Sparkles } from "lucide-vue-next";
import { api, library, reload, dateText, type Product } from "./model";
import { keywords, terms, matches } from "./reviewWords.js";

type Row = {
  id: string;
  date: string;
  stars: number;
  excerpt?: boolean;
  title: string;
  body: string;
  verified: boolean;
  variant: string;
  seen: string;
};
type Insight = {
  created: string;
  model: string;
  summary: string;
  tags: Record<string, { sentiment: string; note: string }>;
  counts: Record<string, number>;
  issues: { pain: string; suggestion: string; refs: string[] }[];
};
const props = defineProps<{ zip: string; target?: Product }>();
const emit = defineEmits<{ change: [Product] }>();
const region = ref(props.target?.region || props.zip || "36003"),
  asin = ref(props.target?.asin || "");
const choices = computed(() =>
  library.value.products.filter((p) => p.market === "Amazon US" && p.region === region.value),
);
const code = computed(() => asin.value.trim().toUpperCase());
const valid = computed(() => /^\d{5}$/.test(region.value) && /^[A-Z0-9]{10}$/.test(code.value));
const rows = ref<Row[]>([]),
  insight = ref<Insight>(),
  busy = ref(""),
  error = ref(""),
  notice = ref("");
const group = ref("全部"),
  word = ref(""),
  search = ref(""),
  focus = ref(""),
  mood = ref(""),
  verified = ref(false),
  expanded = ref<string[]>([]);
const filters = ["全部", "好评", "中评", "差评", "未标星"];
const base = computed(() =>
  rows.value.filter(
    (r) =>
      matches(r.stars, group.value) &&
      (!mood.value || insight.value?.tags[r.id]?.sentiment === mood.value) &&
      (!verified.value || r.verified),
  ),
);
const frequent = computed(() => keywords(base.value));
const filtered = computed(() =>
  base.value.filter(
    (r) =>
      (!word.value || terms(r).has(word.value)) &&
      [r.title, r.body, r.variant, insight.value?.tags[r.id]?.note]
        .join(" ")
        .toLowerCase()
        .includes(search.value.trim().toLowerCase()),
  ),
);
const visible = computed(() =>
  focus.value ? rows.value.filter((r) => r.id === focus.value) : filtered.value,
);
const rated = computed(() => rows.value.filter((r) => r.stars));
const mean = computed(() =>
  rated.value.length ? (rated.value.reduce((s, r) => s + r.stars, 0) / rated.value.length).toFixed(1) : "—",
);
const picked = computed(() => choices.value.find((p) => p.asin === code.value));
const moods = ["正向", "褒贬并存", "中性", "负向"];
const total = computed(() => Object.keys(insight.value?.tags || {}).length);
let token = 0;
function reset() {
  group.value = "全部";
  search.value = word.value = focus.value = "";
  mood.value = "";
  verified.value = false;
}
function evidence(id: string) {
  focus.value = id;
  if (!expanded.value.includes(id)) expanded.value.push(id);
  document.getElementById("review-list")?.scrollIntoView({ behavior: "smooth", block: "start" });
}
async function run(action: string) {
  if (!valid.value) return;
  const current = ++token;
  const payload = { asins: [code.value], region: region.value };
  busy.value = action;
  error.value = notice.value = "";
  try {
    if (action === "collect") {
      const response = await api("reviews", { ...payload, action });
      if (response.error) throw Error(response.error);
      const count = response.counts[code.value] || 0;
      notice.value = response.paused
        ? "已暂停，请在任务中心续采"
        : count
          ? "本次读取 " + count + " 条公开评论，已按评论编号去重。"
          : "本次没有读取到公开评论，已保留历史数据。请检查任务中心和商品页。";
      await reload();
    }
    const data = await api("reviews", {
      ...payload,
      action: action === "analyze" ? action : "view",
      ids: action === "analyze" ? filtered.value.map((r) => r.id) : undefined,
    });
    if (current !== token) return;
    rows.value = data.rows;
    insight.value = data.insight;
    if (action === "collect") reset();
    emit("change", { asin: code.value, region: region.value });
  } catch (e) {
    if (current === token) error.value = String(e);
  } finally {
    if (current === token) busy.value = "";
  }
}
if (!asin.value) asin.value = choices.value[0]?.asin || "";
watch(
  [region, code],
  () => {
    token++;
    rows.value = [];
    insight.value = undefined;
    busy.value = notice.value = error.value = "";
    reset();
    expanded.value = [];
    if (valid.value) void run("view");
  },
  { immediate: true },
);
watch([group, verified, mood], () => {
  word.value = focus.value = "";
});
</script>
<template>
  <section class="reviews">
    <div class="headline">
      <div>
        <h1>评论洞察</h1>
        <p>从公开评论中了解购买体验，定位产品改进机会</p>
      </div>
      <button class="primary" :disabled="!!busy || !filtered.length || !!focus" @click="run('analyze')">
        <Sparkles />{{ busy === "analyze" ? "正在分析…" : "AI 分析 · " + filtered.length + " 条" }}
      </button>
    </div>
    <section class="card chooser">
      <div class="pick">
        <label
          >美国邮编<input v-model.trim="region" :disabled="!!busy" maxlength="5" inputmode="numeric"
        /></label>
        <label
          >商品库<select
            :value="picked?.asin || ''"
            :disabled="!!busy"
            @change="asin = ($event.target as HTMLSelectElement).value"
          >
            <option value="">选择商品或填写 ASIN</option>
            <option v-for="p in choices" :key="p.asin" :value="p.asin">
              {{ p.title || p.search_title || p.asin }}
            </option>
          </select></label
        >
        <label>ASIN<input v-model.trim="asin" :disabled="!!busy" placeholder="10 位商品编号" /></label>
        <button :disabled="!!busy || !valid" @click="run('collect')">
          <RefreshCw />{{ busy === "collect" ? "采集中…" : "采集评论" }}
        </button>
      </div>
      <small
        >仅统计商品详情页公开样本，可能包含不同规格。邮编用于配送设置，评论来自多个地区。AI 每批分析 20
        条，已完成的批次自动复用。</small
      >
    </section>
    <p v-if="error" class="alert" role="alert">{{ error }}</p>
    <p v-if="notice" class="notice" role="status">{{ notice }}</p>
    <div v-if="!rows.length" class="card blank">
      <MessageSquareText />
      <h2>{{ busy ? "正在读取评论…" : "暂无评论样本" }}</h2>
      <p>
        {{ valid ? "点击「采集评论」获取当前商品的公开评价。" : "请填写 5 位邮编并选择商品或输入 ASIN。" }}
      </p>
    </div>
    <template v-else>
      <p class="notice" v-if="rows.some((r) => r.excerpt)">
        含 {{ rows.filter((r) => r.excerpt).length }} 条公开评论摘录，完整评论可能需要登录
        Amazon。未标星的摘录不计入星级统计，可按 AI 情感筛选。
      </p>
      <div v-if="!rated.length && insight" class="stats">
        <button
          v-for="name in moods"
          :key="name"
          class="card score"
          :class="{ active: mood === name }"
          @click="mood = mood === name ? '' : name"
        >
          <small>AI · {{ name }}</small
          ><strong>{{ insight.counts[name] || 0 }} <span>条</span></strong>
          <i :style="{ width: (100 * (insight.counts[name] || 0)) / total + '%' }"></i>
        </button>
      </div>
      <div class="stats" v-else-if="rated.length">
        <div class="card score">
          <small>样本均分 · {{ rated.length }} 条</small><strong>{{ mean }} <span>/ 5</span></strong>
        </div>
        <button
          v-for="(name, i) in filters.slice(1, 4)"
          class="card score"
          :class="{ active: group === name }"
          :key="name"
          @click="group = group === name ? '全部' : name"
        >
          <small>{{ name }} · {{ ["4–5", "3", "1–2"][i] }} 星</small
          ><strong>{{ rows.filter((r) => matches(r.stars, name)).length }} <span>条</span></strong
          ><i
            :style="{ width: (100 * rows.filter((r) => matches(r.stars, name)).length) / rows.length + '%' }"
          ></i>
        </button>
      </div>
      <div class="card analysis" v-if="insight">
        <div class="row wrap">
          <h2><Sparkles /> AI 情感分析</h2>
          <small>{{ insight.model }} · {{ dateText(insight.created) }} · 已分析 {{ total }} 条</small>
        </div>
        <p>{{ insight.summary }}</p>
        <div class="group" v-if="rated.length">
          <span
            class="tag"
            :class="{ amber: name === '负向' || name === '褒贬并存' }"
            v-for="(count, name) in insight.counts"
            :key="name"
            >{{ name }} · {{ count }}</span
          >
        </div>
        <small v-if="total !== filtered.length || filtered.some((r) => !insight?.tags[r.id])"
          >上方结论对应上次分析的样本。筛选后可重新分析。</small
        >
        <h3>用户痛点与优化建议</h3>
        <small>以下内容由 AI 从样本归纳，原因和建议需进一步验证。点击编号可核对原文。</small>
        <div v-for="(issue, n) in insight.issues" :key="n" class="issue">
          <b>{{ issue.pain }}</b>
          <div>{{ issue.suggestion }}</div>
          <div class="group">
            <button v-for="id in issue.refs" :key="id" class="link" @click="evidence(id)">
              评论 #{{ rows.findIndex((r) => r.id === id) + 1 }}
            </button>
          </div>
        </div>
        <p v-if="!insight.issues.length">本次样本未识别到有明确评论依据的痛点。</p>
      </div>
      <div id="review-list" class="card">
        <div class="row wrap">
          <h2>评论原文 · {{ visible.length }} 条</h2>
          <small>最近采集 {{ dateText(rows[0]?.seen) }}</small>
        </div>
        <div v-if="focus" class="notice row">
          正在查看引用的评论<button @click="focus = ''">返回列表</button>
        </div>
        <template v-else>
          <div class="group controls">
            <button v-for="f in filters" :class="{ active: group === f }" :key="f" @click="group = f">
              {{ f }}</button><select v-if="insight" v-model="mood" aria-label="按 AI 情感筛选">
              <option value="">全部情感</option>
              <option v-for="(count, m) in insight.counts" :key="m" :value="m">
                {{ m }} · {{ count }}
              </option></select
            ><label><input type="checkbox" v-model="verified" /> 已验证购买</label>
            <input v-model="search" type="search" placeholder="搜索原文或中文摘要" />
            <button class="link" @click="reset">重置</button>
          </div>
          <div class="group words">
            <b>高频词</b
            ><button
              v-for="[w, n] in frequent"
              :key="w"
              :class="{ active: word === w }"
              @click="word = word === w ? '' : w"
            >
              {{ w }} · {{ n }}
            </button>
            <small v-if="!frequent.length">暂无重复关键词</small>
          </div>
          <small>按当前星级、情感及购买验证筛选，统计提及该词的评论条数。常见英文词已归并为中文主题。</small>
        </template>
        <article v-for="r in visible" :key="r.id">
          <div class="group">
            <small>#{{ rows.indexOf(r) + 1 }}</small
            ><span v-if="r.excerpt" class="tag">评论摘录</span
            ><b v-if="r.stars" class="stars">{{ "★".repeat(r.stars) }}{{ "☆".repeat(5 - r.stars) }}</b
            ><b>{{ r.title }}</b
            ><a
              v-if="/^R[A-Z0-9]{7,25}$/.test(r.id)"
              :href="'https://www.amazon.com/portal/customer-reviews/srp/-/' + r.id"
              target="_blank"
              rel="noreferrer"
              class="link"
              >来源 ↗</a
            ><span v-if="r.verified" class="tag">已验证购买</span>
          </div>
          <small>{{ r.date }}　{{ r.variant }}</small>
          <div class="note" v-if="insight?.tags[r.id]">
            {{ insight.tags[r.id]?.sentiment }} · {{ insight.tags[r.id]?.note }}
          </div>
          <p :class="{ clamp: r.body.length > 180 && !expanded.includes(r.id) }">{{ r.body }}</p>
          <button
            v-if="r.body.length > 180"
            class="link"
            @click="
              expanded = expanded.includes(r.id) ? expanded.filter((x) => x !== r.id) : [...expanded, r.id]
            "
          >
            {{ expanded.includes(r.id) ? "收起" : "展开全文" }}
          </button>
        </article>
        <p v-if="!visible.length" class="blank">当前筛选没有匹配的评论。</p>
      </div>
    </template>
  </section>
</template>
<style scoped>
.card {
  margin-bottom: 16px;
}
.pick {
  display: grid;
  grid-template-columns: 100px minmax(0, 1fr) 155px auto;
  align-items: end;
  gap: 14px;
  margin-bottom: 10px;
}
.pick label {
  min-width: 0;
  font-size: 12px;
  color: var(--sub);
}
.pick input,
.pick select {
  width: 100%;
  margin-top: 5px;
  color: #152e2a;
  font-size: 14px;
}
.blank {
  text-align: center;
  padding: 50px 15px;
  color: var(--sub);
}
.blank svg {
  width: 32px;
  height: 32px;
  margin-bottom: 12px;
}
.score {
  display: block;
  text-align: left;
  position: relative;
  overflow: hidden;
  padding: 16px 20px;
}
.score strong {
  display: block;
  font-size: 26px;
  color: var(--ink);
}
.score span {
  font-size: 13px;
  font-weight: 400;
  color: var(--sub);
}
.score i {
  position: absolute;
  background: #47aa86;
  height: 4px;
  bottom: 0;
  left: 0;
}
.score:last-child i {
  background: #dc9458;
}
.analysis h2 {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--ink);
}
.analysis p {
  white-space: pre-line;
  line-height: 1.85;
  color: inherit;
}
.issue {
  display: grid;
  grid-template-columns: 1fr 1.6fr minmax(120px, 0.65fr);
  gap: 18px;
  padding: 13px 0;
  border-top: 1px solid var(--border);
  overflow-wrap: anywhere;
}
.controls,
.words,
.notice {
  margin: 14px 0;
}
.controls input[type="search"] {
  flex: 1;
  min-width: 160px;
  max-width: 390px;
}
.words button {
  padding: 4px 10px;
  border-radius: 15px;
  font-size: 13px;
}
article {
  border-top: 1px solid var(--border);
  margin-top: 16px;
  padding-top: 16px;
  overflow-wrap: anywhere;
}
article p {
  line-height: 1.75;
}
.stars {
  color: #bc751a;
  letter-spacing: 2px;
}
.note {
  color: var(--ink);
  margin-top: 9px;
}
.clamp {
  display: -webkit-box;
  -webkit-line-clamp: 4;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
@media (max-width: 900px) {
  .pick {
    grid-template-columns: 1fr 1fr;
  }
  .issue {
    grid-template-columns: 1fr;
    gap: 5px;
  }
  .stats {
    grid-template-columns: 1fr 1fr;
    gap: 8px;
  }
  .score {
    margin-bottom: 8px;
  }
  .analysis {
    margin-top: 10px;
  }
}
</style>
