export function combineResults(local, fresh) {
  const entries = new Map();
  for (const [items, live] of [
    [fresh, true],
    [local, false],
  ]) {
    for (const item of items) {
      const key = JSON.stringify([item.market, item.asin, item.region]);
      if (!entries.has(key)) entries.set(key, { item, live });
    }
  }
  return [...entries.values()];
}

export async function runQueue(jobs, collect, stopped) {
  for (const job of jobs) {
    if (stopped()) {
      job.state = "已取消";
      continue;
    }
    job.state = "采集中";
    job.note = "";
    try {
      const result = await collect(job.market);
      job.state = result.paused ? "已暂停" : "已完成";
      job.note = result.note;
      job.count = result.count;
    } catch (error) {
      job.state = "失败";
      job.note = error instanceof Error ? error.message : String(error);
    }
  }
}
