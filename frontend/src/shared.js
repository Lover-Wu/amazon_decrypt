const money = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const statuses = { collected: "已采集", partial: "部分采集", failed: "采集失败", skipped: "未采集" };
const demoReport = {
  keyword: "computer desk",
  marketplace: "Amazon US",
  demo: true,
  products: [
    [
      "Arden 47-Inch Computer Desk with Storage Shelf",
      89.99,
      "47 × 24 in",
      "Oak",
      "Side storage shelf keeps accessories within reach.",
    ],
    [
      "Kestrel 55-Inch L-Shaped Desk with Monitor Stand",
      129.99,
      "55 × 43 in",
      "Black",
      "Reversible corner layout fits left or right wall placement.",
    ],
    [
      "Marlow 40-Inch Compact Writing Desk",
      64.99,
      "40 × 20 in",
      "Walnut",
      "A compact work surface for small rooms and apartments.",
    ],
    [
      "Fieldnote 60-Inch Electric Standing Desk",
      199.99,
      "60 × 30 in",
      "White",
      "Electric height adjustment with three memory presets.",
    ],
    [
      "Juniper 48-Inch Home Office Desk with Drawers",
      109.99,
      "48 × 23 in",
      "Natural",
      "Two drawers hold notebooks and office supplies.",
    ],
  ].map(([title, price, size, color, bullet], index) => ({
    title: String(title),
    price: money.format(price),
    rank: index + 1,
    asin: `DEMO00000${index + 1}`,
    status: "collected",
    demo: true,
    bullet_points: [String(bullet), "Assembly instructions included."],
    rating: [4.5, 4.7, 4.3, 4.6, 4.4][index],
    rating_count: [438, 1237, 259, 681, 192][index],
    sales_ranks: [{ rank: [84, 26, 131, 72, 158][index], category: "Home Office Desks" }],
    product_details: { Specifications: { "Desktop size": size, Color: color } },
  })),
};

function priceNumber(product) {
  const match = String(product.price ?? "")
    .trim()
    .match(/^(?:(?:US)?\$\s*)?(\d[\d,]*(?:\.\d{1,2})?)$/i);
  return match ? Number(match[1].replaceAll(",", "")) : null;
}

function productTitle(product) {
  return product.title || product.search_title || "标题未采集";
}

function productStatus(product) {
  return Object.hasOwn(statuses, product.status) ? statuses[product.status] : "未知";
}

function ratingText(product) {
  return Number.isFinite(product.rating) ? `${product.rating.toFixed(1)} / 5` : "—";
}

function imageUrls(product) {
  const urls = Array.isArray(product.images) ? product.images : [];
  return [
    ...new Set(
      urls.filter(
        (url) =>
          typeof url === "string" &&
          /^https:\/\/(m\.media-amazon\.com|images(-na)?\.ssl-images-amazon\.com|images\.amazon\.com)\/images\/[\w.+%/-]+\.(jpe?g|webp|png|avif)(\?[^\s]*)?$/i.test(
            url,
          ),
      ),
    ),
  ].slice(0, 12);
}

const specLabels = {
  "Additional details": "其他参数",
  "Item details": "商品信息",
  Measurements: "尺寸与重量",
  "Features & Specs": "功能与规格",
  "Materials & Care": "材料与保养",
  Style: "外观与风格",
  "User guide": "使用说明",
  Camera: "相机",
  Battery: "电池",
  "Battery Life": "续航",
  Navigation: "定位导航",
  Display: "显示屏",
  Connectivity: "网络与连接",
  Video: "视频",
  Specifications: "规格",
  Brand: "品牌",
  "Model Name": "型号",
  "Model Year": "年份",
  "Operating System": "操作系统",
  "Screen Size": "屏幕尺寸",
  "Memory Storage Capacity": "存储容量",
  "Ram Memory Installed Size": "运行内存",
  "CPU Model": "处理器",
  "CPU Speed": "处理器频率",
  "Refresh Rate": "刷新率",
  Resolution: "分辨率",
  Color: "颜色",
  Size: "尺寸",
  "Item Weight": "商品重量",
  "Item Dimensions": "商品尺寸",
  "Product Dimensions": "商品尺寸",
  Material: "材质",
  Manufacturer: "制造商",
  "Warranty Description": "保修说明",
  "Best Sellers Rank": "畅销榜排名",
  "Customer Reviews": "用户评价",
  "Date First Available": "首次上架时间",
};
const specLabel = (name) => (Object.hasOwn(specLabels, name) ? specLabels[name] : name);

function searchText(value) {
  return String(value)
    .normalize("NFKC")
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim();
}

export { demoReport, priceNumber, productTitle, productStatus, imageUrls, specLabel, searchText };
