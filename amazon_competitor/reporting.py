"""Render the collected evidence and analysis as Markdown."""

from collections import Counter
from html import escape
import re

from .analysis.selling_points import analyze_selling_points
from .analysis.titles import TitleAnalyzer


STATUSES = {"collected": "已采集", "partial": "部分采集", "failed": "失败", "skipped": "未采集"}


def markdown_text(value):
    value = escape(" ".join(value.split()), quote=False).replace("`", "&#96;")
    return re.sub(r"([\\*_{}\[\]~|])", r"\\\1", value)


def render_selling_points(products, analysis=None, analysis_note=None):
    sample_size, themes = analyze_selling_points(products) if analysis is None else analysis
    lines = [
        "", "## 卖点分析", "",
        f"分析样本为 {sample_size} 个有五点描述或可用属性的 ASIN。同一 ASIN 在每项卖点中只计一次。",
        "共性卖点须覆盖至少一半样本且至少两个 ASIN，其余归为少数竞品强调的卖点。覆盖数仅反映已采集到的描述和属性。",
    ]
    if analysis_note:
        lines.append(markdown_text(analysis_note))
    common, minority = [], []
    for label, evidence in themes:
        count = len(evidence)
        section = common if count >= 2 and count * 2 >= sample_size else minority
        section.append((label, evidence))

    for heading, section in (("共性卖点", common), ("少数竞品强调的卖点", minority)):
        lines.extend(["", f"### {heading}", ""])
        if not section:
            lines.append("没有符合此分类的卖点。")
        for label, evidence in section:
            lines.append(f"- **{markdown_text(label)}**（{len(evidence)} / {sample_size} 个 ASIN）")
            ranked = sorted(evidence, key=lambda item: (item.source != "五点描述", len(item.quote), item.asin))
            examples = ranked[:1]
            if len(ranked) > 1:
                examples.append(min(ranked[1:], key=lambda item: item.source == ranked[0].source))
            for item in examples:
                lines.append(f"  - [{item.asin}]({item.url}) · {item.source} · {markdown_text(item.quote)}")
    return lines


def render_report(report, analysis=None, analysis_note=None):
    products = report["products"]
    counts = Counter(product["status"] for product in products)
    titles = [product["title"] for product in products if product["title"]]
    lines = [
        f"# 亚马逊美国站竞品报告 · {markdown_text(report['keyword'])}",
        "",
        f"- 生成时间（UTC） · {report['generated_at']}",
        f"- 去重候选 · {len(products)} / {report['requested_count']}",
        "- 详情采集 · " + "，".join(f"{label} {counts[key]}" for key, label in STATUSES.items()),
        f"- 标题分析样本 · {len(titles)} 个 ASIN",
    ]
    for key, label in (
        ("search_error", "搜索问题"), ("detail_stop", "详情采集终止"),
        ("ai_extraction_error", "AI 补采停止，普通采集结果已保留"),
    ):
        if report.get(key):
            lines.append(f"- {label} · {markdown_text(report[key])}")
    lines.extend([
        "", "## 采集结果", "",
        "| 顺位 | ASIN | 商品 | 详情页价格 | 状态 |",
        "| ---: | --- | --- | --- | --- |",
    ])
    for product in products:
        title = product["title"] or product["search_title"] or "—"
        if not product["title"] and product["search_title"]:
            title += "（搜索页）"
        status = STATUSES[product["status"]]
        if product["reason"]:
            status += f"（{product['reason']}）"
        if provenance := product.get("ai_extraction_evidence"):
            fields = {"bullet_points": "五点描述", "product_details": "商品属性"}
            status += " · AI 补采 " + "、".join(label for key, label in fields.items() if provenance.get(key))
        lines.append(
            f"| {product['rank']} | [{product['asin']}]({product['url']}) "
            f"| {markdown_text(title)} | {markdown_text(product['price'] or '—')} | {markdown_text(status)} |"
        )
    if not products:
        lines.extend(["", "没有可列出的竞品。"])

    lines.extend(["", "## 标题词组", "", "覆盖数按 ASIN 计算。同一商品的标题重复出现同一词组时只计一次。", ""])
    if not titles:
        lines.append("没有可分析的详情页标题。")
    for size in range(2, 5):
        phrases = Counter(phrase for title in titles for phrase in set(TitleAnalyzer.extract_ngrams(title, size)))
        if not phrases:
            continue
        lines.extend([f"### {size} 词词组", "", "| 词组 | 覆盖 ASIN |", "| --- | ---: |"])
        for phrase, count in sorted(phrases.items(), key=lambda item: (-item[1], item[0]))[:5]:
            lines.append(f"| {markdown_text(phrase)} | {count} / {len(titles)} |")
        lines.append("")

    lines.extend(render_selling_points(products, analysis, analysis_note))
    lines.extend(["", "## 卖点原文", ""])
    for product in products:
        lines.extend([f"### {product['asin']}", ""])
        lines.extend(f"- {markdown_text(bullet)}" for bullet in product["bullet_points"])
        if not product["bullet_points"]:
            lines.append("未采集到五点描述。")
        lines.append("")
    if not products:
        lines.append("没有可展示的五点描述。")
    return "\n".join(lines).rstrip() + "\n"
