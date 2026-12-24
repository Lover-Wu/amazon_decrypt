// Local stdio worker. Only the Python service owns database, browser and model access.
import { createInterface } from "node:readline";
import { run, createJob, allocate } from "./src/workflow.js";
import { context } from "./src/screening.js";
import { priceNumber, productTitle } from "./src/shared.js";
import { recent } from "./src/business.js";
const stream = createInterface({ input: process.stdin, crlfDelay: Infinity });
const lines = stream[Symbol.asyncIterator]();
async function read() {
  const item = await lines.next();
  if (item.done) throw Error("调度服务已停止");
  return JSON.parse(item.value);
}
function send(data) {
  process.stdout.write(JSON.stringify(data) + "\n");
}
const { config, settings, plans } = await read();
const job = createJob(config);
async function api(path, data) {
  send({ path, data });
  const reply = await read();
  if (reply.error) throw Error(reply.error);
  return reply.result;
}
async function inventory() {
  const { products, external, costs, quotes, records, date } = await api("inventory", job.hits);
  const items = products.map((p) => {
    const f = p.product_details?.["商品概览"] || {};
    return {
      id: [p.market, p.region, p.asin].join("/"),
      market: p.market,
      region: p.region,
      asin: p.asin,
      title: productTitle(p),
      brand: String(f["品牌店铺"] || ""),
      seller: String(f["卖家"] || ""),
      price: priceNumber(p),
      rating: p.rating,
      reviews: p.rating_count ?? p.review_count ?? p.feedback_count,
      demand: recent(f["近期购买"]),
      original: p,
    };
  });
  return {
    items: [...items, ...external],
    inputs: {
      costs,
      quotes,
      records,
      today: date,
      plans,
      risk: settings.manual,
      pairs: settings.pairs,
      screening: context(settings, costs),
    },
  };
}
await run(job, { api, inventory, paused: () => false, save: () => send({ path: "checkpoint", job }) });
const summary = allocate(job);
send({ path: "finished", job, count: summary.rows.filter((r) => r.selected).length, total: summary.total });
stream.close();
