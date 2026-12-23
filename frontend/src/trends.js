const mean = (xs) => (xs.length ? xs.reduce((x, y) => x + y, 0) / xs.length : null);
const valid = (n, k) => Number.isFinite(n) && (k === 1 ? n > 0 : n >= 0);
export function series(days, k, window, today) {
  const end = Date.parse(today),
    start = end - (window - 1) * 86400000;
  const points = days
    .filter((d) => Date.parse(d[0]) >= start && Date.parse(d[0]) <= end && valid(d[k], k))
    .map((d) => ({ date: d[0], value: d[k] }));
  const values = points.map((p) => p.value),
    first = values[0],
    last = values.at(-1);
  const change = first > 0 && points.length > 1 ? ((last - first) * 100) / first : null;
  return {
    points,
    change,
    first,
    last,
    min: values.length ? Math.min(...values) : null,
    max: values.length ? Math.max(...values) : null,
    average: mean(values),
  };
}
export function seasonality(days, k, today) {
  // Compare full calendar years, giving each month and year equal weight.
  const months = new Map();
  for (const d of days) {
    if (d[0] >= today.slice(0, 7) || !valid(d[k], k)) continue;
    const key = d[0].slice(0, 7);
    if (!months.has(key)) months.set(key, []);
    months.get(key).push(d[k]);
  }
  const years = [...new Set([...months.keys()].map((s) => s.slice(0, 4)))].sort();
  const history = years.map((year) => {
    const data = Array.from(
      { length: 12 },
      (_, i) => months.get(year + "-" + String(i + 1).padStart(2, "0")) || [],
    );
    const values = data.map(mean);
    const avg = data.every((xs) => xs.length >= 2) ? mean(values) : null;
    return {
      year,
      values,
      counts: data.map((xs) => xs.length),
      indices: avg > 0 ? values.map((v) => (100 * v) / avg) : null,
    };
  });
  const full = history.filter((y) => y.indices);
  const indices = Array.from({ length: 12 }, (_, m) =>
    full.length >= 2 ? mean(full.map((y) => y.indices[m])) : null,
  );
  const high = [],
    low = [];
  indices.forEach((n, i) => {
    if (n != null && n >= 120 && full.every((y) => y.indices[i] > 100)) high.push(i + 1);
    if (n != null && n <= 80 && full.every((y) => y.indices[i] < 100)) low.push(i + 1);
  });
  return { history, years: full.length, indices, high, low };
}
