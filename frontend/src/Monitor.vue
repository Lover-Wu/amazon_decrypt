<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { Plus, RefreshCw, Bell, Newspaper, Radar } from "lucide-vue-next";
import { api, dateText, library, reload, type Product } from "./model";

type Watch = {
  asin: string;
  region: string;
  enabled: number;
  hours: number;
  pct: number;
  delta: number;
  checked?: string;
  due: string;
  error?: string;
  current: { title: string; price?: number; stock?: string; coupon?: string; ranks?: Record<string, number> };
};
type State = {
  items: Watch[];
  checking: boolean;
  writing: boolean;
  unread: number;
  alerts: {
    id: number;
    asin: string;
    region: string;
    at: string;
    seen: number;
    kind: string;
    detail: string;
  }[];
  briefs: { day: string; at: string; source: string; summary: string }[];
  config: { enabled: number; time: string };
};
const props = defineProps<{ zip: string }>();
const emit = defineEmits<{ unread: [number]; detail: [Product[]] }>();
const tabs = [
  ["监控列表", Radar],
  ["站内提醒", Bell],
  ["每日简报", Newspaper],
] as const;
const state = ref<State>(),
  tab = ref("监控列表"),
  busy = ref(""),
  error = ref(""),
  open = ref(false),
  editing = ref(false);
const config = ref({ time: "09:00", enabled: false });
const defaults = () => ({ codes: "", region: props.zip || "36003", hours: 24, pct: 1, delta: 100 });
const form = ref(defaults());
const active = computed(() => state.value?.items.filter((i) => i.enabled).length || 0);
const choices = computed(() =>
  library.value.products.filter((p) => p.region === form.value.region && p.market === "Amazon US"),
);
const product = (i: Watch) =>
  library.value.products.find((p) => p.asin === i.asin && p.region === i.region && p.market === "Amazon US");
let timer = 0,
  version = 0;
async function refresh() {
  const token = ++version;
  try {
    const data: State = await api("monitor");
    if (token !== version) return;
    if (!state.value) config.value = { time: data.config.time, enabled: !!data.config.enabled };
    const finished = state.value?.checking && !data.checking;
    state.value = data;
    emit("unread", data.unread);
    if (finished) await reload();
  } catch (e) {
    error.value = String(e);
  }
}
onMounted(() => {
  void refresh();
  timer = window.setInterval(refresh, 5000);
});
onUnmounted(() => {
  window.clearInterval(timer);
  version++;
});
function edit(i?: Watch) {
  editing.value = !!i;
  form.value = i
    ? { codes: i.asin, region: i.region, hours: i.hours, pct: i.pct, delta: i.delta }
    : defaults();
  open.value = true;
  tab.value = "监控列表";
  error.value = "";
}
function addSelection(items: Product[]) {
  edit();
  form.value.region = items[0]?.region || form.value.region;
  form.value.codes = items.map((i) => i.asin).join("\n");
}
defineExpose({ addSelection });
function pick(e: Event) {
  const sel = e.target as HTMLSelectElement;
  if (sel.value) form.value.codes = [form.value.codes, sel.value].filter(Boolean).join("\n");
  sel.value = "";
}
async function act(action: string, payload: object = {}) {
  if (busy.value) return;
  busy.value = action;
  error.value = "";
  try {
    await api("monitor", { action, ...payload });
    if (action === "save") open.value = false;
    if (action === "check") await reload();
  } catch (e) {
    error.value = String(e);
  } finally {
    await refresh();
    busy.value = "";
  }
}
function update(i: Watch, action: string) {
  if (action === "remove" && !confirm("停止监控 " + i.asin + "？历史商品和提醒均会保留。")) return;
  void act(action, { asins: [i.asin], region: i.region });
}
function show(i: Watch) {
  const p = product(i);
  if (p) emit("detail", [p]);
}
</script>
<template>
  <section class="monitor">
    <div class="headline">
      <div>
        <h1>竞品监控</h1>
        <p>正在监控 {{ active }} 件 · 本机服务运行时自动采集，关闭网页后仍可继续</p>
      </div>
      <div class="group">
        <button :disabled="!active || !!busy || state?.checking" @click="act('check')">
          <RefreshCw />{{ state?.checking || busy === "check" ? "检查中…" : "立即检查" }}
        </button>
        <button class="primary" @click="edit()"><Plus />添加竞品</button>
      </div>
    </div>
    <div class="group tabs">
      <button v-for="[name, icon] in tabs" :key="name" :class="{ active: tab === name }" @click="tab = name">
        <component :is="icon" />{{ name
        }}<span v-if="name === '站内提醒' && state?.unread" class="tag">{{ state.unread }}</span>
      </button>
    </div>
    <div v-if="error" class="alert" role="alert">{{ error }}</div>
    <template v-if="state">
      <template v-if="tab === '监控列表'">
        <form
          v-if="open"
          class="card"
          @submit.prevent="act('save', { ...form, asins: form.codes.trim().split(/[\s,，]+/) })"
        >
          <h2>{{ editing ? "调整监控规则" : "添加竞品" }}</h2>
          <p>保存后自动检查，同邮编已有监控将更新规则。库存及可见优惠券变化自动提醒。</p>
          <div class="fields">
            <label
              >美国邮编<input required :disabled="editing" pattern="[0-9]{5}" v-model.trim="form.region"
            /></label>
            <label
              >间隔（小时）<input required type="number" min="1" max="168" v-model.number="form.hours"
            /></label>
            <label
              >降价 ≥（%）<input required type="number" min="0" max="100" v-model.number="form.pct"
            /></label>
            <label
              >BSR 变化 ≥（位）<input
                required
                type="number"
                min="1"
                max="1000000"
                v-model.number="form.delta"
            /></label>
          </div>
          <select v-if="!editing" aria-label="从商品库添加" @change="pick">
            <option value="">从当前邮编商品库添加（{{ choices.length }} 件）</option>
            <option v-for="p in choices" :key="p.asin" :value="p.asin">
              {{ p.asin }} · {{ p.title || p.search_title }}
            </option>
          </select>
          <textarea
            required
            :disabled="editing"
            rows="2"
            placeholder="输入 ASIN 或 Amazon 美国站链接，可用换行或逗号分隔"
            v-model="form.codes"
          />
          <div class="group">
            <button class="primary" :disabled="!!busy">保存监控</button
            ><button type="button" @click="open = false">取消</button>
          </div>
        </form>
        <div class="card empty" v-if="!state.items.length && !open">
          还没有监控商品，点击「添加竞品」从商品库选择或批量填写 ASIN。
        </div>
        <article class="card" v-for="i in state.items" :key="i.region + i.asin">
          <div class="row wrap">
            <div class="group">
              <span :class="['tag', { amber: !i.enabled || i.error }]">{{
                !i.enabled ? "已暂停" : i.error ? "检查异常" : "监控中"
              }}</span>
              <button class="link" v-if="product(i)" @click="show(i)">{{ i.asin }}</button><b v-else>{{
                i.asin
              }}</b
              ><small>美国 · {{ i.region }}</small>
            </div>
            <div class="group tools">
              <button @click="edit(i)">规则</button
              ><button @click="update(i, i.enabled ? 'pause' : 'enable')">
                {{ i.enabled ? "暂停" : "恢复" }}</button
              ><button @click="update(i, 'remove')">移除</button>
            </div>
          </div>
          <h2>{{ i.current.title || "等待首次采集" }}</h2>
          <div class="metrics">
            <div>
              <small>当前价格</small
              ><strong>{{ i.current.price ? "$" + i.current.price.toFixed(2) : "—" }}</strong>
            </div>
            <div>
              <small>BSR 排名</small>
              <div v-for="(rank, category) in i.current.ranks" :key="category">
                <b>#{{ rank.toLocaleString() }}</b> · {{ category }}
              </div>
              <span v-if="!i.current.ranks">—</span>
            </div>
            <div><small>库存状态</small>{{ i.current.stock || "未识别" }}</div>
            <div><small>页面优惠券</small>{{ i.current.coupon || "未识别" }}</div>
          </div>
          <p v-if="i.error" class="alert">{{ i.error }}</p>
          <div class="row wrap foot">
            <small
              >每 {{ i.hours }} 小时 · 降价 {{ i.pct ? "≥ " + i.pct + "%" : "即提醒" }} · 排名变化 ≥
              {{ i.delta }} 位</small
            >
            <small
              >上次成功 {{ i.checked ? dateText(i.checked) : "—" }}
              {{ i.enabled ? "　下次 " + dateText(i.due) : "" }}</small
            >
          </div>
        </article>
      </template>
      <div v-else-if="tab === '站内提醒'" class="card">
        <div class="row wrap">
          <h2>最近提醒 · {{ state.unread }} 条未读</h2>
          <button :disabled="!state.unread || !!busy" @click="act('read', { id: state.alerts[0]?.id })">
            全部标为已读
          </button>
        </div>
        <p v-if="!state.alerts.length" class="empty">
          暂无提醒。首次有效记录用于建立基线，后续变化达到阈值时会显示在这里。
        </p>
        <div class="event" v-for="a in state.alerts" :key="a.id">
          <div class="group">
            <span class="tag">{{ a.kind }}</span><b>{{ a.asin }}</b> · {{ a.region
            }}<small>{{ dateText(a.at) }}</small
            ><b v-if="!a.seen">未读</b>
          </div>
          <p>{{ a.detail }}</p>
        </div>
        <small>显示最近 200 条 · 排名仅比较相同类目，缺失数据不会触发提醒。</small>
      </div>
      <template v-else>
        <form class="card" @submit.prevent="act('config', config)">
          <div class="row wrap">
            <h2>每日 AI 简报</h2>
            <button
              type="button"
              class="primary"
              :disabled="!!busy || state.writing || !active"
              @click="act('brief')"
            >
              {{ state.writing || busy === "brief" ? "生成中…" : "生成今日简报" }}
            </button>
          </div>
          <p>使用已配置模型总结近 24 小时提醒与最新监控数据，可能产生模型费用。自动简报每天生成一次。</p>
          <div class="group">
            <label><input type="checkbox" v-model="config.enabled" /> 每日自动生成</label
            ><input type="time" required aria-label="简报时间" v-model="config.time" />北京时间<button
              :disabled="!!busy"
            >
              保存设置</button
            ><span class="tag">{{ state.config.enabled ? "已开启 · " + state.config.time : "未开启" }}</span>
          </div>
        </form>
        <article class="card" v-for="b in state.briefs" :key="b.day">
          <div class="row wrap">
            <h2>{{ dateText(b.at) }}</h2>
            <span class="tag">{{ b.source }}</span>
          </div>
          <div class="summary">{{ b.summary }}</div>
        </article>
      </template>
    </template>
  </section>
</template>
<style scoped>
.tabs {
  margin-bottom: 18px;
}
.tabs button:not(.active),
.tools button {
  background: transparent;
  border-color: transparent;
  color: var(--sub);
}
.tools {
  gap: 0;
}
.tools button {
  padding: 5px 9px;
}
.tools button:hover {
  color: var(--ink);
  background: var(--lite);
}
.card {
  margin-bottom: 14px;
}
article h2 {
  font-size: 15px;
  margin: 12px 0;
  overflow-wrap: anywhere;
}
.metrics,
.fields {
  display: grid;
  grid-template-columns: 1fr 2fr 1fr 1.4fr;
  gap: 16px;
  margin: 14px 0;
  overflow-wrap: anywhere;
}
.metrics {
  background: #f6f9f8;
  border-radius: 12px;
  padding: 15px 18px;
}
.metrics small {
  display: block;
  margin-bottom: 5px;
}
strong {
  font-size: 21px;
  color: var(--ink);
}
.fields {
  grid-template-columns: repeat(4, 1fr);
}
.fields input,
select,
textarea {
  display: block;
  width: 100%;
  margin: 5px 0 10px;
}
.empty {
  padding: 48px 20px;
  text-align: center;
  color: var(--sub);
}
.event {
  border-top: 1px solid var(--border);
  margin-top: 16px;
  padding-top: 16px;
}
.summary {
  white-space: pre-wrap;
  line-height: 2;
  margin-top: 16px;
  overflow-wrap: anywhere;
}
@media (max-width: 900px) {
  .metrics,
  .fields {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .tabs button {
    padding: 6px;
  }
  .tabs svg {
    display: none;
  }
}
</style>
