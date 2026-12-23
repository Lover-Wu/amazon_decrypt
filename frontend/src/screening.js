const trademark = "https://www.uspto.gov/trademarks/search/likelihood-confusion";
const design = "https://www.uspto.gov/patents/basics/apply/design-patent";
export const platformLinks = {
  "Amazon US": "https://sell.amazon.com/sell-online",
  Walmart:
    "https://marketplacelearn.walmart.com/guides/Policies%20%26%20standards/Prohibited%20products%20%26%20brands/Prohibited-products-policy%3A-overview",
  eBay: "https://www.ebay.com/help/default/default/prohibited-restricted-items?id=4207",
};
const rules = [
  [
    "仿冒表述",
    /高仿|复刻|仿牌|一比一仿|\b(counterfeit|knockoff|replica)\b/i,
    "暂停采购，核实来源、授权范围及商品标识。",
    trademark,
    true,
  ],
  [
    "商标与兼容性",
    /适用于|兼容|替换件|原厂|正品|\b(compatible with|replacement for|officially licensed|genuine)\b/i,
    "检查兼容性描述是否可能误导，核对商标类别、包装和授权。",
    trademark,
  ],
  [
    "图案与版权",
    /动漫|联名|卡通形象|角色周边|\b(anime|cartoon character|licensed character|fan art|disney|marvel|pikachu|pokemon)\b/i,
    "核实图案、角色和商品图片的商业使用许可。",
    "https://www.copyright.gov/engage/docs/visual_art.pdf",
  ],
  [
    "外观与专利",
    /专利|同款|平替|外观设计|\b(patented|patent pending|look[- ]alike|dupe|inspired by)\b/i,
    "检索相关专利及有效状态，对照保护范围、图纸和实物外观。",
    design,
  ],
  [
    "儿童用品",
    /婴儿|婴幼儿|儿童|玩具|幼儿|\b(baby|babies|infants?|kids?|children|toddlers?|toys?)\b/i,
    "核对适用年龄、测试项目、儿童产品证书及标签资料。",
    "https://www.cpsc.gov/FAQ/Children%E2%80%99s-Product-Certificate",
  ],
  [
    "带电与电池",
    /锂电|电池|充电宝|可充电|无线耳机|\b(lithium|li-ion|batter(?:y|ies)|rechargeable|power bank|bluetooth)\b/i,
    "确认是否含电池、电芯类型、容量、测试资料及承运条件。",
    "https://www.phmsa.dot.gov/sites/phmsa.dot.gov/files/2020-02/ctb-lithium-batteries-fact-sheet.pdf",
  ],
  [
    "液体与易燃品",
    /液体|香水|指甲油|酒精|易燃|\b(liquid|perfume|flammable|nail polish|alcohol)\b/i,
    "核对成分、闪点、安全数据表和运输渠道。",
    "https://www.phmsa.dot.gov/sites/phmsa.dot.gov/files/2020-02/ctb-flammable-liquids-fact-sheet_0.pdf",
  ],
  [
    "气雾与压力容器",
    /气雾|喷雾|压缩气体|\b(aerosol|compressed gas|spray)\b/i,
    "确认容器压力、推进剂及危险品运输分类。",
    "https://www.phmsa.dot.gov/sites/phmsa.dot.gov/files/2020-02/ctb-aerosols-fact-sheet.pdf",
  ],
  [
    "化妆与护肤",
    /护肤|化妆品|口红|面霜|\b(cosmetics?|skincare|lipstick|moisturizer|face cream)\b/i,
    "核对配方、成分标识、净含量、警告和宣传用语。",
    "https://www.fda.gov/cosmetics/cosmetics-labeling-regulations/cosmetics-labeling-guide",
  ],
  [
    "医疗用途",
    /医用|医疗|治疗|诊断|\b(medical|diagnos(?:is|tic)|treats?|cures?|therapeutic)\b/i,
    "根据预期用途和宣传核对产品分类及适用上市要求。",
    "https://www.fda.gov/medical-devices/classify-your-medical-device/how-determine-if-your-product-medical-device",
  ],
  [
    "消杀与驱虫",
    /杀菌|驱蚊|除菌|消毒|\b(disinfectant|antibacterial|pesticide|insect repellent)\b/i,
    "核实功效宣称、登记或豁免依据和标签。",
    "https://www.epa.gov/minimum-risk-pesticides/conditions-minimum-risk-pesticides",
  ],
];
export function preferences() {
  const get = (key, fallback) => {
    try {
      return JSON.parse(localStorage.getItem(key) || "null") ?? fallback;
    } catch {
      return fallback;
    }
  };
  return {
    reviews: get("pinyan.v31.reviews", {}),
    watch: get("pinyan.v31.watch", ""),
    manual: get("pinyan.selection.risks", {}),
    pairs: get("pinyan.compare.pairs", {}),
    checks: get("pinyan.compare.checks", {}),
  };
}
const normalize = (s) =>
  String(s || "")
    .normalize("NFKC")
    .toLowerCase()
    .trim();
export function screen(p, settings = {}, supply = null) {
  const flags = [];
  const add = (name, evidence, advice, url, urgent = false) =>
    flags.push({ name, evidence, advice, url, urgent });
  const details = p.original?.product_details || {};
  const attrs = [details, ...Object.values(details)].flatMap((x) =>
    typeof x === "object" && x ? Object.entries(x) : [],
  );
  const brand = String(
    attrs.find(([k, v]) => /^(brand|brand name|品牌)$/i.test(k) && typeof v === "string")?.[1] ||
      p.brand ||
      "",
  ).trim();
  const sellerBrand = String(supply?.attributes || "")
    .match(/(?:^|\n)\s*品牌[ \t:：]+([^\n]+)/)?.[1]
    ?.trim();
  const usable = (b) => b && !/^(generic|unbranded|no brand|无品牌|无牌|中性|其他|未知|n\/a)$/i.test(b);
  const text = [
    brand,
    p.title,
    ...(p.original?.bullet_points || []),
    p.original?.description,
    JSON.stringify(details),
    supply?.title,
    supply?.attributes,
  ]
    .filter(Boolean)
    .join("\n")
    .normalize("NFKC");
  if (usable(brand))
    add("品牌授权", brand, "核实商标权人、销售地区与渠道授权，核对发票及进货链。", trademark);
  if (usable(sellerBrand) && normalize(brand) !== normalize(sellerBrand))
    add("货源品牌差异", sellerBrand, "确认零售商品与货源品牌是否为同一授权体系。", trademark, true);
  const words = [
    "Apple",
    "Nike",
    "Adidas",
    "LEGO",
    "Disney",
    "Sony",
    "Samsung",
    "Dyson",
    "任天堂",
    "耐克",
    "乐高",
    "迪士尼",
    ...(settings.watch || "").split(/[,，\n]/),
  ];
  const lower = normalize(text);
  const hits = [...new Set(words.map(normalize).filter(Boolean))].filter((w) => {
    if (/[\u4e00-\u9fff]/.test(w)) return lower.includes(w);
    let i = lower.indexOf(w);
    while (i >= 0) {
      if (!/[a-z0-9]/.test(lower[i - 1] || "") && !/[a-z0-9]/.test(lower[i + w.length] || "")) return true;
      i = lower.indexOf(w, i + 1);
    }
    return false;
  });
  if (hits.length)
    add("关注商标", hits.join("、"), "检索相同或近似标识及相关商品类别，核查品牌使用许可。", trademark);
  for (const [name, re, advice, url, urgent] of rules) {
    const match = text.match(re);
    if (match) add(name, match[0], advice, url, urgent);
  }
  if (settings.similar?.has(p.id))
    add(
      "相似外观线索",
      "已有跨站图片或同款记录",
      "核对商品外观、装饰设计、图纸和专利状态。相似度不能证明侵权。",
      design,
    );
  if (/刀具|枪支|弹药|烟草|电子烟|\b(knives|knife|firearms?|ammunition|vape|tobacco)\b/i.test(text))
    add(
      "平台限售核验",
      text.match(/刀具|枪支|弹药|烟草|电子烟|\b(knives|knife|firearms?|ammunition|vape|tobacco)\b/i)[0],
      "核实当前平台、站点及类目是否允许销售并检查准入材料。",
      platformLinks[p.market] || "",
      true,
    );
  const returns = settings.plans?.[p.id]?.returns;
  if (returns >= 10)
    add("高退货损耗", returns + "%", "已保存的退货损耗率达到内部 10% 提醒线，核对退货原因和利润。", "");
  const signature = JSON.stringify([
    p.title,
    brand,
    p.seller,
    p.original?.images?.[0] || p.image,
    flags.map((f) => [f.name, f.evidence]),
  ]);
  const prior = settings.reviews?.[p.id];
  const reviewed =
    prior?.signature === signature && prior.status === "已核对" && settings.manual?.[p.id] === "已核对";
  const blocked = settings.manual?.[p.id] === "高风险" || (!reviewed && flags.some((x) => x.urgent));
  return {
    flags,
    signature,
    reviewed,
    blocked,
    pending: !reviewed && !!flags.length,
    status: blocked ? "高风险" : reviewed ? "已核对" : flags.length ? "待核验" : "未命中",
  };
}
export function context(settings, plans = {}) {
  const similar = new Set();
  for (const [k, v] of Object.entries(settings.pairs || {}))
    if (v === "已确认") JSON.parse(k).forEach((id) => similar.add(id));
  for (const [k, v] of Object.entries(settings.checks || {}))
    if (v.sim >= 85 || v.verdict === "疑似同款")
      JSON.parse(k)
        .slice(0, 2)
        .forEach((id) => similar.add(id));
  return { ...settings, plans, similar };
}
