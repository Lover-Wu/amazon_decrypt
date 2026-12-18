const omit = new Set(
  "the and this that with have for was are but not you from very had can all one too also just when they out more been would has get will than did there some may still about what like really only use into them your its how which any after even were other could their who then much these put our well does bought product got over now one such first want used because make made being before few every through way both thing without while than don didn bit two time little desk desks item work works great good nice easy love pretty read more together day days first many much long months month".split(
    " ",
  ),
);
const groups = {
  安装: [
    "assemble",
    "assembly",
    "assembling",
    "assembled",
    "setup",
    "installation",
    "install",
    "安装",
    "组装",
  ],
  稳定性: [
    "sturdy",
    "sturdiness",
    "stable",
    "stability",
    "wobble",
    "wobbles",
    "wobbly",
    "shaky",
    "稳定",
    "稳固",
    "晃动",
  ],
  高度: ["height", "heights", "tall", "高度"],
  噪音: ["quiet", "noise", "loud", "noisy", "静音", "噪音"],
  电机: ["motor", "motors", "电机"],
  桌面: ["desktop", "tabletop", "桌面"],
  尺寸: ["size", "width", "length", "尺寸"],
  说明书: ["instructions", "instruction", "manual", "directions", "说明书"],
  质量: ["quality", "质量"],
  价格: ["price", "value", "money", "价格", "性价比"],
  包装: ["packaging", "package", "packed", "包装"],
  螺丝: ["screw", "screws", "螺丝"],
  空间: ["space", "room", "空间"],
  支撑: ["support", "supports", "支撑"],
  耐用性: ["durability", "durable", "耐用"],
  物流: ["shipping", "delivery", "物流"],
  材质: ["material", "materials", "材质"],
  颜色: ["color", "colour", "颜色"],
  舒适度: ["comfortable", "comfort", "舒适"],
  电池: ["battery", "batteries", "电池"],
  站立: ["standing", "站立"],
  显示器: ["monitor", "monitors", "显示器"],
  居家: ["home", "居家"],
  办公: ["office", "办公"],
  调节: ["adjust", "adjustable", "adjustment", "adjustments", "adjusting", "调节"],
  顺滑度: ["smooth", "smoothly", "顺滑"],
  屏幕: ["screen", "display", "屏幕"],
};
const labels = new Map(
  Object.entries(groups).flatMap(([label, words]) => words.map((word) => [word, label])),
);
export function terms(row) {
  const text = (row.title + " " + row.body).toLowerCase();
  const words = new Set();
  if (/\bput(?:ting)? (?:it |this |the desk )?together\b/.test(text)) words.add("安装");
  for (const word of text.match(/[a-z]{3,}|[\u4e00-\u9fff]+/g) || []) {
    if (omit.has(word)) continue;
    if (/^[a-z]/.test(word)) words.add(labels.get(word) || word);
    else for (const [name, label] of labels) if (word.includes(name)) words.add(label);
  }
  return words;
}
export function keywords(rows) {
  const counts = new Map();
  for (const row of rows) for (const word of terms(row)) counts.set(word, (counts.get(word) || 0) + 1);
  return [...counts.entries()]
    .filter(([, n]) => n >= 2)
    .sort((a, b) => b[1] - a[1])
    .slice(0, 12);
}
export function matches(stars, filter) {
  return (
    filter === "全部" ||
    (filter === "未标星" && !stars) ||
    (filter === "好评" && stars >= 4) ||
    (filter === "中评" && stars === 3) ||
    (filter === "差评" && stars > 0 && stars <= 2)
  );
}
