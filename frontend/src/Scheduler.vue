<script setup lang="ts">
import { ref, onMounted, onUnmounted } from "vue";
import { api, dateText } from "./model";
import { allocate, exportList } from "./workflow.js";
import { snapshot } from "./schedule.js";
import Interest from "./Interest.vue";
defineEmits<{ create: [] }>();
const data = ref<any>(),
  error = ref(""),
  message = ref(""),
  busy = ref(false),
  routes = ref<string[]>([]),
  result = ref<any>();
const day = (n: number) => (n < 0 ? "每天" : "每周" + "一二三四五六日"[n]);
let timer = 0;
async function load(reset = false) {
  try {
    const state = await api("scheduler");
    data.value = state;
    if (reset) routes.value = state.routes.map((p: any) => JSON.stringify(p));
  } catch (e) {
    error.value = String(e);
  }
}
onMounted(() => {
  load(true);
  timer = window.setInterval(() => {
    if (!busy.value) load();
  }, 15000);
});
onUnmounted(() => clearInterval(timer));
async function action(name: string, id?: number, channel?: string) {
  if (busy.value) return;
  if (name === "remove" && !confirm("删除定时计划并停止后续执行？已生成的结果将保留。")) return;
  if (name === "test" && !confirm("向配置的" + channel + "接收端发送真实测试通知？")) return;
  if (name === "now" && !confirm("启用计划并立即排队，可能产生模型费用。继续？")) return;
  if (name === "routes" && !confirm("保存后，所选事件摘要会自动发送到对应群或邮箱。继续？")) return;
  busy.value = true;
  error.value = message.value = "";
  try {
    const res = await api("scheduler", {
      action: name,
      id,
      channel,
      ...(name === "sync" ? snapshot() : {}),
      routes: routes.value.map((k) => JSON.parse(k)),
    });
    if (name === "result") result.value = res;
    else
      message.value =
        name === "test"
          ? "测试已提交给接收服务"
          : name === "sync"
            ? "已更新包装、匹配与风险信息"
            : "设置已保存";
    await load(name === "routes");
  } catch (e) {
    error.value = String(e);
  } finally {
    busy.value = false;
  }
}
function download(only: boolean) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([exportList(result.value, only)], { type: "text/csv;charset=utf-8" }),
  );
  a.download = result.value.config.category + (only ? "-定时采购候选" : "-定时核价") + ".csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
</script>
<template>
  <div class="scheduler">
    <div class="tools">
      <h1>调度与通知</h1>
      <button @click="load()">刷新状态</button
      ><button class="primary" @click="$emit('create')">去 AI 自动选品创建计划</button>
    </div>
    <p v-if="error" class="alert">{{ error }}</p>
    <p v-if="message" class="notice">{{ message }}</p>
    <template v-if="data">
      <section class="card">
        <h2>定时选品 · 北京时间</h2>
        <p>
          在 AI
          自动选品表单勾选「定时选品」。本机服务运行时自动执行，关网页不影响。错过的计划恢复后只补一次。登录或验证可能需要人工处理。
        </p>
        <p v-if="!data.node" class="alert">未找到 Node.js，请安装 22.12 或以上版本并重启品研。</p>
        <p v-if="!data.plans.length">还没有定时计划。</p>
        <article v-for="p in data.plans" :key="p.id">
          <b>{{ p.category }} · {{ day(p.weekday) }} {{ p.at }} · {{ p.enabled ? "已启用" : "暂停中" }}</b>
          <p>
            {{ JSON.parse(p.sites).join(" / ") }} · 每次最多 {{ p.calls }} 次 AI 调用 · 下次
            {{ p.enabled ? p.due.slice(0, 16).replace("T", " ") : "—" }}
          </p>
          <div class="tools">
            <button :disabled="busy" @click="action(p.enabled ? 'pause' : 'enable', p.id)">
              {{ p.enabled ? "暂停" : "启用" }}
            </button>
            <button :disabled="busy" @click="action('now', p.id)">立即排队</button>
            <button :disabled="busy" @click="action('sync', p.id)">同步包装与复核记录</button>
            <button :disabled="busy" class="link" @click="action('remove', p.id)">删除计划</button>
          </div>
        </article>
      </section>
      <section class="card">
        <h2>执行记录</h2>
        <p v-if="!data.runs.length">暂无执行记录</p>
        <div class="logs">
          <div class="tools" v-for="r in data.runs" :key="r.id">
            <b>{{ r.category }}</b><span
              >{{ dateText(r.started) }} · {{ r.status }} {{ r.step }} · AI {{ r.calls ?? 0 }} 次 · 候选
              {{ r.count ?? "—" }} 款</span
            ><button @click="action('result', r.id)">查看结果</button>
          </div>
        </div>
        <div v-if="result" class="panel">
          <div class="tools">
            <h3>{{ result.config.category }} · {{ dateText(result.created) }}</h3>
            <button @click="download(true)">导出候选 CSV</button
            ><button @click="download(false)">导出全部核价</button
            ><button @click="result = null">收起</button>
          </div>
          <p>累计预算占用 ¥{{ allocate(result).total }} · 初筛 {{ result.sample ?? 0 }} 件</p>
          <Interest v-if="result.google" :data="result.google" />
          <p v-for="(r, i) in allocate(result).rows" :key="i">
            <b>{{ r.reasonText }}</b> · {{ r.p.market }} · {{ r.p.title }} ·
            <a v-if="r.link" :href="r.link" target="_blank" rel="noreferrer">{{ r.vendor || r.offer }} ↗</a> ·
            {{ r.sku }} · 采购 ¥{{ r.yuan ?? "—" }} · 单件利润 $ {{ r.profit?.toFixed(2) ?? "—" }}
          </p>
          <details>
            <summary>执行日志与初筛原因</summary>
            <div class="logs">
              <p v-for="(l, i) in result.log" :key="i">{{ l }}</p>
              <p v-for="(l, i) in result.filtered" :key="i">{{ l.market }} · {{ l.asin }} · {{ l.reason }}</p>
            </div>
          </details>
        </div>
      </section>
      <section class="card">
        <h2>自动消息通知</h2>
        <p>配置 config/.env 后刷新。勾选事件并保存，后续事件才会发送。取消订阅同时取消尚未发送的对应通知。</p>
        <details>
          <summary>查看配置项</summary>
          <p>
            企业微信 PINYAN_WECOM_URL · 飞书 PINYAN_FEISHU_URL，可选 PINYAN_FEISHU_SECRET。邮件填写
            PINYAN_SMTP_HOST、PINYAN_SMTP_PORT、PINYAN_SMTP_USER、PINYAN_SMTP_PASSWORD、PINYAN_SMTP_TO。465
            使用 SSL，其他端口要求 STARTTLS。
          </p>
        </details>
        <article v-for="(ok, c) in data.ready" :key="c">
          <div class="tools">
            <b>{{ c }} · {{ ok ? "配置已填写" : "未配置" }}</b
            ><button :disabled="!ok || busy" @click="action('test', undefined, String(c))">发送测试</button>
          </div>
          <div class="tools">
            <label v-for="t in data.topics" :key="t"
              ><input
                type="checkbox"
                :disabled="!ok && !routes.includes(JSON.stringify([c, t]))"
                v-model="routes"
                :value="JSON.stringify([c, t])"
              />{{ t }}</label
            >
          </div>
        </article>
        <button class="primary" :disabled="busy" @click="action('routes')">保存通知订阅</button>
        <p>
          竞品变化含价格、库存、排名、优惠券与需求变化。货源变化基于再次采集同一 1688 SKU
          的涨价或缺货。定时选品失败和达到上限会触发任务异常。
        </p>
      </section>
      <section class="card">
        <h2>最近投递 · 最多尝试 3 次</h2>
        <div class="logs">
          <p v-for="m in data.delivery" :key="m.id">
            {{ m.created }} UTC · {{ m.channel }} · {{ m.topic }} · {{ m.state }}（{{ m.attempts }} 次） ·
            {{ m.body }}
          </p>
        </div>
        <p v-if="!data.delivery.length">暂无通知。</p>
      </section>
    </template>
  </div>
</template>
<style scoped>
.scheduler {
  display: grid;
  gap: 16px;
  grid-template-columns: minmax(0, 1fr);
  overflow-wrap: anywhere;
}
.tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin: 10px 0;
}
article {
  padding: 12px 0;
  border-top: 1px solid var(--border);
}
.logs {
  max-height: 305px;
  overflow: auto;
}
.panel {
  padding: 14px;
  background: var(--lite);
  border-radius: 12px;
}
p {
  margin: 10px 0;
  color: var(--sub);
}
summary {
  cursor: pointer;
  color: var(--ink);
}
</style>
