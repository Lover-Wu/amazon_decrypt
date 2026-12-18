"use strict";

const $ = (id) => document.getElementById(id);
const storageKey = "pinyan-favorites-v1";
const postalCodeKey = "pinyan-postal-code";
const productLimitKey = "pinyan-product-limit";
const money = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const integer = new Intl.NumberFormat("en-US");
const statuses = { collected: "已采集", partial: "部分采集", failed: "采集失败", skipped: "未采集" };
const demoReport = {
    keyword: "computer desk",
    marketplace: "Amazon US",
    demo: true,
    products: [
        ["Arden 47-Inch Computer Desk with Storage Shelf", 89.99, "47 × 24 in", "Oak", "Side storage shelf keeps accessories within reach."],
        ["Kestrel 55-Inch L-Shaped Desk with Monitor Stand", 129.99, "55 × 43 in", "Black", "Reversible corner layout fits left or right wall placement."],
        ["Marlow 40-Inch Compact Writing Desk", 64.99, "40 × 20 in", "Walnut", "A compact work surface for small rooms and apartments."],
        ["Fieldnote 60-Inch Electric Standing Desk", 199.99, "60 × 30 in", "White", "Electric height adjustment with three memory presets."],
        ["Juniper 48-Inch Home Office Desk with Drawers", 109.99, "48 × 23 in", "Natural", "Two drawers hold notebooks and office supplies."],
    ].map(([title, price, size, color, bullet], index) => ({
        title, price: money.format(price), rank: index + 1, asin: `DEMO00000${index + 1}`,
        status: "collected", demo: true, bullet_points: [bullet, "Assembly instructions included."],
        rating: [4.5, 4.7, 4.3, 4.6, 4.4][index], rating_count: [438, 1237, 259, 681, 192][index],
        sales_ranks: [{ rank: [84, 26, 131, 72, 158][index], category: "Home Office Desks" }],
        product_details: { Specifications: { "Desktop size": size, Color: color } },
    })),
};

let report = demoReport;
let source = "示例数据";
let view = "research";
let busy = false;
let analysisBusy = false;
let analysisOpen = false;
let catalogScroll = 0;
let analysisRequest;
let analysisOwner;
let recentAnalysis = null;
let restoreWorkspace = true;
let progressTimer;
let favorites = readFavorites();
let searchAliases = [];
const selected = new Set();

function readFavorites() {
    try {
        const entries = JSON.parse(localStorage.getItem(storageKey) || "[]");
        return new Map(entries.filter((entry) => typeof entry?.asin === "string").map((entry) => [entry.asin, entry]));
    } catch {
        return new Map();
    }
}

function element(tag, value, className) {
    const node = document.createElement(tag);
    if (value != null) node.textContent = value;
    if (className) node.className = className;
    return node;
}

function button(label, action, className) {
    const node = element("button", label, className);
    node.type = "button";
    node.addEventListener("click", action);
    return node;
}

function announce(message = "", error = false) {
    $("message").textContent = message;
    $("message").hidden = !message;
    $("message").classList.toggle("error", error);
}

function displayActivity(value, running = false) {
    const steps = Array.isArray(value.steps) ? value.steps : [];
    const files = Array.isArray(value.screenshots) ? value.screenshots : [];
    const panel = $("activity");
    panel.hidden = !steps.length && !files.length;
    const title = running ? steps.at(-1) : "查看调研记录";
    panel.classList.toggle("verification", Boolean(running && title?.startsWith("等待手动验证")));
    const label = (title || "调研中…") + (files.length ? ` · ${files.length} 张异常截图` : "");
    if ($("activity-title").textContent !== label) $("activity-title").textContent = label;
    const list = $("activity-steps");
    const nearEnd = list.scrollHeight - list.scrollTop - list.clientHeight < 20;
    if (!running || list.childElementCount !== steps.length || list.lastChild?.textContent !== steps.at(-1)) {
        list.replaceChildren(...steps.map(step => element("li", step)));
        if (nearEnd) list.scrollTop = list.scrollHeight;
    }
    $("screenshots").replaceChildren();
    for (const name of files) {
        if (!/^(delivery|search|detail|browser)-[a-f0-9]{32}\.png$/.test(name)) continue;
        const link = element("a", `查看截图 ${$("screenshots").childElementCount + 1}`);
        link.href = "/api/screenshots/" + name;
        link.target = "_blank";
        link.rel = "noopener";
        $("screenshots").append(link);
    }
}

function priceNumber(product) {
    const match = String(product.price ?? "").trim().match(/^(?:(?:US)?\$\s*)?(\d[\d,]*(?:\.\d{1,2})?)$/i);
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

function appendReviewCounts(container, product) {
    const counts = [
        [product.rating_count, "条评分"],
        [product.review_count, "条评论"],
    ];
    if (![product.rating_count, product.review_count].includes(product.feedback_count)) {
        counts.push([product.feedback_count, "条评价"]);
    }
    const available = counts.filter(([count]) => Number.isSafeInteger(count) && count >= 0);
    if (!available.length) container.append(element("span", "—", "muted"));
    for (const [count, label] of available) {
        container.append(element("div", `${integer.format(count)} ${label}`));
    }
}

function appendSalesRanks(container, product, compact = false) {
    const ranks = Array.isArray(product.sales_ranks) ? product.sales_ranks.filter(
        (entry) => Number.isSafeInteger(entry?.rank) && entry.rank > 0 && typeof entry.category === "string",
    ) : [];
    if (!ranks.length) container.append(element("span", "—", "muted"));
    for (const entry of (compact ? ranks.slice(0, 1) : ranks)) {
        const row = element("div", null, "sales-rank");
        row.append(element("strong", `#${integer.format(entry.rank)}`), element("span", entry.category, "muted"));
        container.append(row);
    }
    if (compact && ranks.length > 1) container.append(element("span", `另有 ${ranks.length - 1} 个类目`, "asin"));
}

function allProducts() {
    return view === "saved" ? [...favorites.values()] : report.products;
}

function searchText(value) {
    return String(value).normalize("NFKC").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
}

function matchingProducts(products) {
    const query = searchText($("list-query").value);
    const translated = searchText(searchAliases.reduce((text, [term, alias]) => text.replaceAll(term, ` ${alias} `), query));
    const field = $("list-field").value;
    const limit = $("max-price").valueAsNumber;
    const minRating = $("min-rating").value;
    return products.filter((product) => {
        const price = priceNumber(product);
        if (Number.isFinite(limit) && (price === null || price > limit)) return false;
        if (minRating && (!Number.isFinite(product.rating) || product.rating < Number(minRating))) return false;
        if (!query) return true;
        const ranks = Array.isArray(product.sales_ranks) ? product.sales_ranks : [];
        const text = {
            title: [product.title, product.search_title, product.asin],
            details: [product.description, ...(product.bullet_points || []), JSON.stringify(product.product_details || {})],
            rank: ranks.filter(Boolean).map((rank) => `${rank.rank} ${rank.category}`),
        };
        const haystack = searchText((field === "all" ? Object.values(text).flat() : text[field]).join(" "));
        return [query, translated].some((term) => term.split(/\s+/).every((word) => haystack.includes(word)));
    });
}

function visibleProducts() {
    const products = matchingProducts(allProducts());
    const sort = $("sort").value;
    if (sort === "rank") return products;
    if (sort === "rating") {
        return products.sort((left, right) => (right.rating ?? -1) - (left.rating ?? -1));
    }
    return products.sort((left, right) => {
        const a = priceNumber(left);
        const b = priceNumber(right);
        if (a === null) return b === null ? 0 : 1;
        if (b === null) return -1;
        return sort === "asc" ? a - b : b - a;
    });
}

function updateCompare() {
    $("compare").textContent = `对比 (${selected.size})`;
    $("compare").disabled = selected.size < 2;
    $("analyze").disabled = busy && !analysisBusy;
    $("saved-analysis").hidden = view !== "research" || !recentAnalysis;
    $("saved-analysis").disabled = analysisBusy;
    for (const check of $("products").querySelectorAll("input[type=checkbox]")) {
        check.disabled = !check.checked && selected.size >= 4;
    }
}

function toggleFavorite(product, control) {
    const next = new Map(favorites);
    if (next.has(product.asin)) next.delete(product.asin);
    else next.set(product.asin, product);
    try {
        localStorage.setItem(storageKey, JSON.stringify([...next.values()]));
    } catch {
        announce("浏览器无法保存收藏，请检查本地存储设置。", true);
        return;
    }
    favorites = next;
    $("saved-count").textContent = favorites.size;
    if (view === "saved") {
        selected.delete(product.asin);
        render();
        return;
    }
    markFavorite(control, product);
}

function markFavorite(control, product) {
    const saved = favorites.has(product.asin);
    control.textContent = saved ? "★" : "☆";
    control.setAttribute("aria-pressed", saved);
    control.setAttribute("aria-label", `收藏 ${product.asin}`);
}

function productRow(product) {
    const row = element("tr");
    const check = element("input");
    check.type = "checkbox";
    check.checked = selected.has(product.asin);
    check.setAttribute("aria-label", `选择 ${product.asin} 进行对比或分析`);
    check.addEventListener("change", () => {
        if (check.checked) selected.add(product.asin);
        else selected.delete(product.asin);
        updateCompare();
    });
    row.insertCell().append(check);
    const identity = button("", () => showDetails([product]), "identity");
    const label = element("div");
    label.append(
        element("div", productTitle(product), "product-name"),
        element("div", product.asin + (product.demo && view === "saved" ? " · 示例" : ""), "asin"),
    );
    identity.append(...thumbnail(product), label);
    row.insertCell().append(identity);
    const price = row.insertCell();
    price.textContent = product.price || product.price_note || "暂无报价";
    if (!product.price) price.classList.add("muted");
    if (product.price_source) price.append(element("span", product.price_source, "price-source muted"));
    const rating = row.insertCell();
    rating.className = "numeric";
    rating.textContent = ratingText(product);
    appendReviewCounts(row.insertCell(), product);
    const rank = row.insertCell();
    rank.className = "rank-cell";
    appendSalesRanks(rank, product, true);
    const status = element("span", product.demo ? "示例" : productStatus(product), "tag");
    if (!product.demo && ["partial", "failed"].includes(product.status)) status.classList.add(product.status);
    row.insertCell().append(status);
    const favorite = button("", () => toggleFavorite(product, favorite), "row-action favorite");
    markFavorite(favorite, product);
    row.insertCell().append(button("详情", () => showDetails([product]), "row-action"), favorite);
    return row;
}

function render() {
    const products = visibleProducts();
    const visibleAsins = new Set(products.map((product) => product.asin));
    for (const asin of selected) {
        if (!visibleAsins.has(asin)) selected.delete(asin);
    }
    const total = allProducts().length;
    const isResearch = view === "research";
    $("search-panel").hidden = !isResearch;
    $("activity").hidden = !isResearch || !$("activity-steps").childElementCount;
    $("overview").hidden = !isResearch;
    $("breadcrumb").textContent = isResearch ? "商品调研" : "我的收藏";
    $("results-title").textContent = isResearch ? "商品列表" : "我的收藏";
    $("source").textContent = isResearch ? source : "本机浏览器";
    const delivery = report.delivery?.confirmed ? ` · 配送邮编 ${report.delivery.postal_code}` : "";
    const searchKeyword = report.search_keyword ? ` · 实际搜索 ${report.search_keyword}` : "";
    const count = total === products.length ? `${total} 件商品` : `显示 ${products.length} / ${total} 件商品`;
    $("result-description").textContent = isResearch
        ? `${report.keyword}${searchKeyword} · ${count}${delivery}`
        : count;
    $("saved-count").textContent = favorites.size;
    $("export").disabled = !products.length;
    for (const tab of document.querySelectorAll("[data-view]")) {
        if (tab.dataset.view === view) tab.setAttribute("aria-current", "page");
        else tab.removeAttribute("aria-current");
    }
    if (isResearch) {
        const prices = products.map(priceNumber).filter((price) => price !== null);
        const range = prices.length
            ? [Math.min(...prices), Math.max(...prices)].map((price) => money.format(price))
            : [];
        const metrics = [
            ["商品数量", products.length],
            ["价格区间", range[0] === range[1] ? (range[0] || "—") : range.join(" – ")],
            ["有五点描述", products.filter((product) => product.bullet_points?.length).length],
        ];
        $("overview").replaceChildren(...metrics.map(([label, value]) => {
            const card = element("div", null, "metric");
            card.append(element("span", label), element("strong", value));
            return card;
        }));
    }
    const body = $("products");
    body.replaceChildren(...products.map(productRow));
    if (!products.length) {
        const empty = body.insertRow().insertCell();
        empty.colSpan = $("products").closest("table").tHead.rows[0].cells.length;
        empty.className = "empty";
        empty.textContent = total ? "没有符合当前筛选条件的商品" :
            isResearch ? "本次没有返回商品记录" : "收藏的商品会在这里显示";
    }
    updateCompare();
}

function resetFilters() {
    $("list-query").value = "";
    $("list-field").value = "all";
    $("max-price").value = "";
    $("min-rating").value = "";
}

function announceAnalysis(message = "", error = false) {
    if ($("analysis-status").textContent !== message) $("analysis-status").textContent = message;
    $("analysis-status").hidden = !message;
    $("analysis-status").classList.toggle("error", error);
}

function switchAnalysis(open) {
    if (analysisOpen === open) return;
    const main = document.querySelector("main");
    if (open) catalogScroll = main.scrollTop;
    analysisOpen = open;
    $("catalog").hidden = open;
    $("analysis-page").hidden = !open;
    $("breadcrumb").textContent = open ? "AI 商品分析" : view === "saved" ? "我的收藏" : "商品调研";
    for (const tab of document.querySelectorAll("nav button")) {
        if (open ? tab.id === "analyze" : tab.dataset.view === view) tab.setAttribute("aria-current", "page");
        else tab.removeAttribute("aria-current");
    }
    main.scrollTop = open ? 0 : catalogScroll;
}

function showAnalysis() {
    switchAnalysis(true);
    if (analysisBusy) return;
    const products = visibleProducts().filter((product) => !selected.size || selected.has(product.asin));
    const keyword = view === "saved" ? "我的收藏" : report.demo ? "示例数据" : report.keyword;
    $("analysis-scope").textContent = `${keyword} · ${selected.size ? "已勾选" : "当前列表"} · ${products.length} 件商品`;
    const same = analysisRequest?.keyword === keyword && analysisRequest.products.length === products.length &&
        products.every((item, i) => item === analysisRequest.products[i]);
    if (same) return;
    $("analysis-products").replaceChildren(...products.map(product => {
        const chip = button("", () => showDetails([product]), "analysis-chip");
        chip.append(...thumbnail(product), element("span", productTitle(product)), element("strong", product.price || "—"));
        return chip;
    }));
    $("analysis-result").replaceChildren();
    $("analysis-question").value = "";
    $("analysis-form").hidden = false;
    const maximum = Number($("product-limit").max);
    $("analysis-run").disabled = !products.length || products.length > maximum;
    $("analysis-run").textContent = "开始分析";
    analysisOwner = view === "research" ? report : null;
    analysisRequest = {
        keyword,
        workspace_id: ["实时采集", "上次调研"].includes(source) && analysisOwner ? report.workspace_id : undefined,
        products,
    };
    announceAnalysis(!products.length ? "请返回列表选择商品，或调整筛选条件。" : products.length > maximum ? `请先筛选商品，每次最多分析 ${maximum} 件。` : "");
}

function displayAnalysis(value) {
    const result = $("analysis-result");
    const analyzed = value.analyzed_count ?? value.count;
    const coverage = analyzed === value.count ? `${value.count} 件商品` : `已分析 ${analyzed} / ${value.count} 件商品`;
    result.append(element("p", `模型 ${value.model} · ${coverage}`, "muted"));
    for (const note of value.notes || []) result.append(element("p", note, "muted"));
    if (value.summary) result.append(element("p", value.summary, "analysis-summary"));
    for (const item of value.findings) {
        const finding = element("article", null, "analysis-finding");
        finding.append(element("h3", item.title), element("p", item.detail),
            element("p", `参考 ASIN：${item.asins.join("、")}`, "asin"));
        result.append(finding);
    }
}

function showSavedAnalysis() {
    if (!recentAnalysis) return;
    $("analysis-result").replaceChildren();
    announceAnalysis();
    $("analysis-result").append(element("h2", "最近一次分析"));
    displayAnalysis(recentAnalysis);
    $("analysis-result").scrollIntoView({ block: "start" });
}

function imageUrls(product) {
    const urls = Array.isArray(product.images) ? product.images : [];
    return [...new Set(urls.filter(url => typeof url === "string" &&
        /^https:\/\/(m\.media-amazon\.com|images(-na)?\.ssl-images-amazon\.com|images\.amazon\.com)\/images\/[\w.+%/-]+\.(jpe?g|webp|png|avif)(\?[^\s]*)?$/i.test(url)))].slice(0, 12);
}

function photo(url, alt) {
    const img = element("img");
    img.loading = "lazy";
    img.referrerPolicy = "no-referrer";
    img.alt = alt;
    img.addEventListener("error", () => { img.hidden = true; });
    img.addEventListener("load", () => { img.hidden = false; });
    img.src = url;
    return img;
}

function thumbnail(product) {
    const [url] = imageUrls(product);
    return url ? [photo(url, "")] : [];
}

function gallery(product, urls) {
    const box = element("div", null, "gallery");
    const link = element("a");
    link.href = urls[0];
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.title = "打开商品大图";
    const main = photo(urls[0], productTitle(product));
    link.append(main);
    box.append(link);
    if (urls.length > 1) {
        const strip = element("div", null, "previews");
        urls.forEach((url, index) => {
            const pick = button("", () => {
                main.src = link.href = url;
                for (const item of strip.children) item.setAttribute("aria-pressed", String(item === pick));
            });
            pick.setAttribute("aria-label", `第 ${index + 1} 张图片`);
            pick.setAttribute("aria-pressed", String(!index));
            pick.append(photo(url, ""));
            strip.append(pick);
        });
        box.append(strip);
    }
    return box;
}

const specLabels = {
    "Additional details": "其他参数", "Item details": "商品信息", "Measurements": "尺寸与重量",
    "Features & Specs": "功能与规格", "Materials & Care": "材料与保养", "Style": "外观与风格",
    "User guide": "使用说明", "Camera": "相机", "Battery": "电池", "Battery Life": "续航",
    "Navigation": "定位导航", "Display": "显示屏", "Connectivity": "网络与连接", "Video": "视频",
    "Specifications": "规格", "Brand": "品牌", "Model Name": "型号", "Model Year": "年份",
    "Operating System": "操作系统", "Screen Size": "屏幕尺寸", "Memory Storage Capacity": "存储容量",
    "Ram Memory Installed Size": "运行内存", "CPU Model": "处理器", "CPU Speed": "处理器频率",
    "Refresh Rate": "刷新率", "Resolution": "分辨率", "Color": "颜色", "Size": "尺寸",
    "Item Weight": "商品重量", "Item Dimensions": "商品尺寸", "Product Dimensions": "商品尺寸",
    "Material": "材质", "Manufacturer": "制造商", "Warranty Description": "保修说明",
    "Best Sellers Rank": "畅销榜排名", "Customer Reviews": "用户评价", "Date First Available": "首次上架时间",
};
const specLabel = name => Object.hasOwn(specLabels, name) ? specLabels[name] : name;

function appendSpecs(card, product) {
    const groups = Object.entries(product.product_details || {});
    if (!groups.length) return;
    const section = element("div", null, "spec-groups");
    for (const [group, fields] of groups) {
        const entries = Object.entries(fields && typeof fields === "object" ? fields : { [group]: fields })
            .filter(([, value]) => ["string", "number"].includes(typeof value));
        if (!entries.length) continue;
        const block = element("details");
        block.open = group === "商品概览" || groups.length === 1;
        const summary = element("summary", specLabel(group));
        summary.append(element("small", `${entries.length} 项`));
        const list = element("dl");
        for (const [name, value] of entries) {
            list.append(element("dt", specLabel(name)), element("dd", value));
        }
        block.append(summary, list);
        section.append(block);
    }
    card.append(element("h4", "详细参数"), section);
}

function showDetails(products) {
    $("dialog-title").textContent = products.length > 1 ? "商品对比" : "商品详情";
    const cards = element("div", null, "detail-cards");
    for (const product of products) {
        const card = element("article", null, "detail-card");
        const intro = element("div", null, "detail-intro");
        const urls = imageUrls(product);
        if (urls.length) intro.append(gallery(product, urls));
        const info = element("div");
        intro.append(info);
        card.append(intro);
        info.append(element("h3", productTitle(product)));
        const meta = element("div", null, "detail-meta");
        meta.append(element("span", product.asin, "asin"), element("strong", product.price || product.price_note || "暂无报价"),
            element("span", product.demo ? "示例数据" : productStatus(product), "tag"));
        if (product.price_source) meta.append(element("span", product.price_source, "asin"));
        if (!product.demo && /^[A-Z0-9]{10}$/.test(product.asin)) {
            const link = element("a", "打开 Amazon ↗");
            link.href = `https://www.amazon.com/dp/${product.asin}`;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            meta.append(link);
        }
        info.append(meta);
        const indicators = element("dl", null, "detail-indicators");
        const reviews = element("dd");
        const ranks = element("dd");
        appendReviewCounts(reviews, product);
        appendSalesRanks(ranks, product);
        indicators.append(
            element("dt", "评分"), element("dd", ratingText(product)),
            element("dt", "评价 / 评论"), reviews,
            element("dt", "畅销榜排名"), ranks,
        );
        info.append(indicators);
        const facts = product.product_details?.["商品概览"] || {};
        const quick = element("div", null, "quick");
        for (const key of ["Brand", "Model Name", "颜色", "尺寸", "卖家", "库存状态", "近期购买"]) {
            if (facts[key]) quick.append(element("span", `${specLabel(key)} · ${facts[key]}`));
        }
        if (quick.childElementCount) info.append(quick);
        if (product.price_note && product.price) info.append(element("p", product.price_note, "muted"));
        if (product.reason) card.append(element("p", product.reason, "muted"));
        const bullets = product.bullet_points || [];
        if (bullets.length) {
            const list = element("ul");
            list.append(...bullets.map(text => element("li", text)));
            card.append(element("h4", "核心卖点"), list);
        }
        if (product.description) card.append(element("h4", "商品描述"), element("p", product.description));
        appendSpecs(card, product);
        if (!bullets.length && !Object.keys(product.product_details || {}).length && !product.description) {
            card.append(element("p", "此次未获取到卖点和规格，仅展示已采集的信息。", "muted"));
        }
        cards.append(card);
    }
    $("dialog-content").replaceChildren(cards);
    $("dialog").showModal();
    $("dialog").scrollTop = 0;
}

function loadReport(value, label) {
    if (!value || !Array.isArray(value.products) || typeof value.keyword !== "string") {
        throw new Error("请选择本工具导出的竞品 JSON 报告。");
    }
    const seen = new Set();
    const products = [];
    for (const product of value.products) {
        if (!product || typeof product.asin !== "string" || !/^[A-Z0-9]{10}$/i.test(product.asin)) {
            throw new Error("报告中有无效的 ASIN。");
        }
        const asin = product.asin.toUpperCase();
        if (seen.has(asin)) continue;
        seen.add(asin);
        products.push({
            ...product, asin, demo: value.demo === true || product.demo === true,
            bullet_points: Array.isArray(product.bullet_points) ? product.bullet_points.filter((text) => typeof text === "string") : [],
            product_details: product.product_details && typeof product.product_details === "object"
                && !Array.isArray(product.product_details) ? product.product_details : {},
        });
    }
    switchAnalysis(false);
    report = { ...value, products };
    recentAnalysis = null;
    source = value.demo === true ? "示例数据" : label;
    view = "research";
    selected.clear();
    resetFilters();
    $("sort").value = "rank";
    render();
    displayActivity(value);
    const warnings = [...new Set([value.search_error, value.detail_stop].filter(Boolean))];
    if (!warnings.length && products.length && products.every((product) => !product.title)) {
        warnings.push(products.find((product) => product.reason)?.reason || "商品详情采集未成功");
    }
    const countNote = value.requested_count > products.length
        ? `本次获取 ${products.length} / ${value.requested_count} 件商品` : "";
    announce([...warnings, countNote, value.search_note, value.workspace_note].filter(Boolean).join("；"), Boolean(warnings.length));
}

function setResearchBusy(running) {
    busy = running;
    $("analyze").disabled = running && !analysisBusy;
    $("research").disabled = $("auto-analyze").disabled = $("import").disabled = $("demo").disabled = running;
    $("research").textContent = running ? "正在调研…" : "开始调研";
}

async function refreshWorkspace() {
    clearTimeout(progressTimer);
    let backgroundResearch = false;
    let backgroundAnalysis = false;
    try {
        const pollingResearch = busy;
        const response = await fetch(pollingResearch ? "/api/activity" : "/api/workspace");
        if (!response.ok) throw new Error();
        const state = await response.json();
        const progress = state.progress || {};
        if (Number.isSafeInteger(state.product_limit)) $("product-limit").max = state.product_limit;
        backgroundResearch = Boolean(progress.research);
        backgroundAnalysis = Boolean(progress.analysis);
        $("service-status").textContent = progress.analysis || progress.research || "本地服务已连接";
        if ((busy || restoreWorkspace) && progress.research) {
            displayActivity(state, true);
            $("service-status").textContent = "正在调研";
        }
        if (analysisBusy && progress.analysis) announceAnalysis(progress.analysis);
        if (restoreWorkspace && !busy && !backgroundResearch) {
            restoreWorkspace = false;
            if (state.report) {
                loadReport(state.report, "上次调研");
                recentAnalysis = state.analysis || null;
                if (!$("query").value) $("query").value = state.report.keyword;
                if (!$("postal-code").value && state.report.delivery?.confirmed) {
                    $("postal-code").value = state.report.delivery.postal_code;
                }
                updateCompare();
            }
        }
        if (!analysisBusy && state.analysis && report.workspace_id === state.report?.workspace_id && report.workspace_id) {
            recentAnalysis = state.analysis;
            updateCompare();
        }
    } catch {
        $("service-status").textContent = "本地服务暂不可用";
    } finally {
        if (busy || analysisBusy || backgroundAnalysis || (restoreWorkspace && backgroundResearch)) {
            clearTimeout(progressTimer);
            progressTimer = setTimeout(refreshWorkspace, busy || backgroundResearch ? 750 : 2500);
        }
    }
}

$("research-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy) return;
    const query = $("query").value.trim();
    const postalCode = $("postal-code").value.trim();
    const productLimit = $("product-limit").valueAsNumber;
    const autoAnalyze = $("auto-analyze").checked;
    if (!query) return announce("请输入关键词、ASIN 或商品链接。", true);
    if (!Number.isSafeInteger(productLimit) || productLimit < 1 || productLimit > Number($("product-limit").max)) {
        return announce(`请输入 1 到 ${$("product-limit").max} 之间的整数。`, true);
    }
    if (autoAnalyze && analysisBusy) return announce("请等待当前 AI 分析完成。", true);
    restoreWorkspace = false;
    try {
        localStorage.setItem(postalCodeKey, postalCode);
        localStorage.setItem(productLimitKey, String(productLimit));
    } catch {
        // The current entry can still be submitted without browser storage.
    }
    setResearchBusy(true);
    void refreshWorkspace();
    announce();
    $("activity").open = false;
    displayActivity({ steps: ["正在准备调研…"] }, true);
    try {
        const response = await fetch("/api/research", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ query, postal_code: postalCode, product_limit: productLimit }),
        });
        const value = await response.json();
        displayActivity(value);
        if (!response.ok) throw new Error(value.error || "采集失败");
        if (!value.products?.length && value.search_error) throw new Error(value.search_error);
        loadReport(value, "实时采集");
        if (autoAnalyze && visibleProducts().some((product) => product.title || product.search_title)) {
            showAnalysis();
            void runAnalysis();
        }
    } catch (error) {
        if (error instanceof TypeError) displayActivity({});
        announce(error instanceof TypeError ? "连接本地调研服务失败。" : error.message, true);
    } finally {
        setResearchBusy(false);
        void refreshWorkspace();
    }
});

try {
    $("postal-code").value = localStorage.getItem(postalCodeKey) || "";
    const previousLimit = Number(localStorage.getItem(productLimitKey));
    if (Number.isSafeInteger(previousLimit) && previousLimit >= 1 && previousLimit <= Number($("product-limit").max)) {
        $("product-limit").value = previousLimit;
    }
} catch {
    // The postal code remains usable when browser storage is unavailable.
}

for (const control of document.querySelectorAll("[data-view]")) {
    control.addEventListener("click", () => {
        switchAnalysis(false);
        if (view === control.dataset.view) return;
        document.querySelector("main").scrollTop = 0;
        restoreWorkspace = false;
        view = control.dataset.view;
        selected.clear();
        render();
    });
}
$("demo").addEventListener("click", () => {
    restoreWorkspace = false;
    loadReport(demoReport, "示例数据");
});
$("sort").addEventListener("change", render);
for (const id of ["list-query", "max-price"]) $(id).addEventListener("input", render);
for (const id of ["list-field", "min-rating"]) $(id).addEventListener("change", render);
$("clear-filters").addEventListener("click", () => {
    resetFilters();
    render();
});
$("compare").addEventListener("click", () => showDetails(visibleProducts().filter((product) => selected.has(product.asin))));
$("analyze").addEventListener("click", showAnalysis);
$("back-list").addEventListener("click", () => switchAnalysis(false));
$("saved-analysis").addEventListener("click", showSavedAnalysis);
$("analysis-form").addEventListener("submit", (event) => {
    event.preventDefault();
    void runAnalysis();
});

async function runAnalysis() {
    const request = analysisRequest;
    const owner = analysisOwner;
    if (analysisBusy || !request?.products.length || request.products.length > Number($("product-limit").max)) return;
    analysisBusy = true;
    $("analysis-run").disabled = true;
    $("analysis-run").textContent = "正在分析…";
    updateCompare();
    void refreshWorkspace();
    $("analysis-result").replaceChildren();
    announceAnalysis("模型正在分析这批商品，请稍候…");
    try {
        const response = await fetch("/api/analyze", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ ...request, products: request.products.map(({images, description, ...facts}) => facts), question: $("analysis-question").value }),
        });
        const value = await response.json();
        if (!response.ok) throw new Error(value.error || "分析失败");
        displayAnalysis(value);
        if (owner && owner === report) recentAnalysis = value;
        announceAnalysis(value.workspace_note);
        $("analysis-run").textContent = "重新分析";
    } catch (error) {
        const message = error instanceof TypeError ? "连接本地分析服务失败" : error.message;
        announceAnalysis(`${message}。商品数据已保留，可以直接重试分析。`, true);
        $("analysis-run").textContent = "重试分析";
    } finally {
        analysisBusy = false;
        $("analysis-run").disabled = false;
        updateCompare();
        void refreshWorkspace();
    }
}
$("import").addEventListener("click", () => $("report-file").click());
$("report-file").addEventListener("change", async () => {
    const [file] = $("report-file").files;
    $("report-file").value = "";
    if (!file) return;
    restoreWorkspace = false;
    try {
        loadReport(JSON.parse(await file.text()), "已导入报告");
    } catch (error) {
        announce(error instanceof SyntaxError ? "文件内容不是有效的 JSON。" : error.message, true);
    }
});
$("export").addEventListener("click", () => {
    const data = view === "saved"
        ? { keyword: "我的收藏", marketplace: "Amazon US", products: visibleProducts() }
        : { ...report, products: visibleProducts() };
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    const link = element("a");
    link.href = url;
    link.download = view === "saved" ? "amazon-favorites.json" : "amazon-research.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
});
loadReport(demoReport, "示例数据");
void refreshWorkspace();
fetch("/search-terms.json")
    .then((response) => response.ok ? response.json() : {})
    .then((aliases) => {
        searchAliases = Object.entries(aliases).sort(([left], [right]) => right.length - left.length);
        if ($("list-query").value) render();
    })
    .catch(() => {});
