// Evidence points, never a probability of authenticity.
export function matchEvidence(title, offer, record) {
  const text = [offer.title, record?.detail?.title, record?.detail?.attributes]
    .filter(Boolean)
    .join(" ")
    .toLowerCase();
  const tokens = title.toLowerCase().match(/[a-z0-9]+(?:-[a-z0-9]+)*/g) || [];
  const models = tokens.filter(
    (t) =>
      t.length >= 3 &&
      /[a-z]/.test(t) &&
      /\d/.test(t) &&
      !/^(\d+(hz|khz|mah|mm|gb|h|w|g|pcs|pack|inch)|[245]g)$/.test(t),
  );
  const identity = record?.identity || {};
  const contains = (value, source = text) =>
    value &&
    new RegExp(
      "(^|[^a-z0-9])" + value.toLowerCase().replace(/[.*+?^\x24{}()|[\]\\]/g, "\\$&") + "(?=$|[^a-z0-9])",
      "i",
    ).test(source);
  const name = identity["Model Name"] || models[0];
  const number = identity["Model Number"];
  const model = contains(name);
  const brand = identity.Brand || identity["Brand Name"] || tokens[0];
  const attrs = record?.detail?.attributes || "";
  const actual = attrs.match(/(?:^|\n)[ \t]*型号\s+([^\n]+)/)?.[1]?.trim();
  const declared = attrs.match(/(?:^|\n)[ \t]*品牌\s+([^\n]+)/)?.[1]?.trim();
  const branded = brand?.length >= 2 && contains(brand, declared || text);
  const exact = number && contains(number, actual || "");
  const conflict = number && actual && !exact && !/其他|通用|无型号/.test(actual);
  const verdict = record?.vision?.verdict;
  const accessory = /适用[于]?|兼容|替换|耳套|耳罩配件|保护套|收纳包|耳棉/.test(offer.title);
  const points =
    (model ? 25 : 0) +
    (exact ? 25 : 0) +
    (branded ? 10 : 0) +
    (verdict === "疑似同款" ? 40 : verdict === "相似" ? 20 : 0);
  const blocked = verdict === "不同" || accessory || conflict;
  const reason = [
    model ? "名称 " + name : "名称待核",
    exact ? "型号 " + number : conflict ? "型号不符 " + actual : "型号待核",
    branded ? "品牌词 " + brand : declared ? "详情品牌「" + declared + "」待核" : "品牌待核",

    accessory ? "适配或配件待核" : "",
  ]
    .filter(Boolean)
    .join(" · ");
  return { points: blocked ? 0 : points, reason, model, blocked };
}
export function csv(rows) {
  return (
    "\ufeff" +
    rows
      .map((row) =>
        row
          .map((v) => {
            const s = String(v ?? "");
            return '"' + (/^\s*[=+@-]/.test(s) && !/^-\d+(\.\d+)?$/.test(s) ? "'" : "") + s.replaceAll('"', '""') + '"';
          })
          .join(","),
      )
      .join("\r\n")
  );
}
