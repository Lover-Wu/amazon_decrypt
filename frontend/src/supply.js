import { calculate } from "./business.js";

export const logistics = {
  qty: "采购件数",
  rate: "汇率 · ¥ / US$",
  kg: "单件毛重 kg",
  perKg: "运价 ¥ / kg",
  length: "包装长 cm",
  width: "宽 cm",
  height: "高 cm",
  divisor: "体积系数 cm³/kg",
  step: "计费进位 kg",
  minimum: "最低计费 kg",
  domestic: "国内运费 ¥ / 批",
  extra: "其他物流费 ¥ / 批",
};
export const expenses = {
  fulfillment: "尾程配送 $ / 件",
  other: "其他成本 $ / 件",
  fee: "平台费率 %",
  ads: "广告占比 %",
  returns: "退货损耗 %",
  target: "目标利润率 %",
};

export function estimate(sale, yuan, form, moq) {
  if (!Number.isFinite(yuan) || yuan <= 0 || !Number.isInteger(form.qty) || form.qty < Math.max(1, moq || 0))
    return null;
  if (!Object.keys(logistics).every((k) => Number.isFinite(form[k]) && form[k] >= 0)) return null;
  const { qty, rate, kg, perKg, length, width, height, divisor, step, minimum, domestic, extra } = form;
  if (Math.min(rate, kg, length, width, height, divisor, step) <= 0) return null;
  const actual = kg * qty,
    volume = (length * width * height * qty) / divisor;
  const billed = Math.ceil(Math.max(actual, volume, minimum) / step - 1e-9) * step;
  const shipping = domestic + extra + billed * perKg;
  const purchase = yuan / rate,
    freight = shipping / rate / qty;
  const cost = { purchase, freight, ...Object.fromEntries(Object.keys(expenses).map((k) => [k, form[k]])) };
  const calc = calculate(sale, cost);
  return {
    actual,
    volume,
    billed,
    shipping,
    purchase,
    freight,
    landed: purchase + freight,
    budget: qty * yuan + shipping,
    cost,
    calc,
    total: calc?.profit == null ? null : calc.profit * qty,
  };
}

// Compare a centered thumbnail with its mirrored counterpart. No image uploads.
export function fingerprint(data, n = 32) {
  const light = [],
    hist = new Array(64).fill(0),
    edge = [];
  for (let i = 0; i < data.length; i += 4) {
    const [r, g, b] = [data[i], data[i + 1], data[i + 2]];
    light.push((r * 0.299 + g * 0.587 + b * 0.114) / 255);
    hist[(r >> 6) * 16 + (g >> 6) * 4 + (b >> 6)] += 1 / (n * n);
  }
  for (let i = 0; i < light.length; i++) {
    const dx = i % n > 0 && i % n < n - 1 ? light[i + 1] - light[i - 1] : 0;
    const dy = i >= n && i < n * (n - 1) ? light[i + n] - light[i - n] : 0;
    edge.push(Math.hypot(dx, dy));
  }
  const mean = light.reduce((a, b) => a + b, 0) / light.length;
  return { light: light.map((v) => v - mean), hist, edge, n };
}
export function similarity(a, b) {
  const dot = (x, y) => x.reduce((s, v, i) => s + v * y[i], 0);
  const corr = (x, y) => dot(x, y) / (Math.sqrt(dot(x, x) * dot(y, y)) || 1);
  const overlap = a.hist.reduce((s, v, i) => s + Math.min(v, b.hist[i]), 0);
  const mirror = (x) => x.map((_, i) => x[i + a.n - 1 - 2 * (i % a.n)]);
  const visual = (lum, edges) => 0.5 * Math.max(0, corr(a.light, lum)) + 0.3 * corr(a.edge, edges);
  return Math.round(
    100 * (0.2 * overlap + Math.max(visual(b.light, b.edge), visual(mirror(b.light), mirror(b.edge)))),
  );
}
export function photo(url) {
  return "/api/supply-image?url=" + encodeURIComponent(url);
}
export async function signature(url) {
  const img = new Image();
  img.src = url.startsWith("blob:") ? url : photo(url);
  await img.decode();
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 32;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (!ctx) throw Error("浏览器无法读取图片");
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, 32, 32);
  const k = 32 / Math.max(img.width, img.height),
    w = img.width * k,
    h = img.height * k;
  ctx.drawImage(img, (32 - w) / 2, (32 - h) / 2, w, h);
  return fingerprint(ctx.getImageData(0, 0, 32, 32).data);
}
