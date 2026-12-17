"""Command-line entry point for the Amazon competitor report."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

from .model.client import ModelClient, ModelError
from .model.grouping import model_selling_points
from .reporting import render_report
from .scraping.collection import collect_with_browser


def main(argv=None):
    parser = argparse.ArgumentParser(description="生成亚马逊美国站竞品分析报告")
    parser.add_argument("keyword", nargs="?", help="亚马逊搜索关键词")
    parser.add_argument("--input-json", type=Path, help="读取本工具已采集的 JSON，直接生成 Markdown")
    parser.add_argument("--ai-analysis", action="store_true", help="用 .env 中的模型归并竞品卖点")
    parser.add_argument("--ai-extract", action="store_true", help="实采时用模型补提取缺失的五点描述及商品属性")
    parser.add_argument("--output-dir", type=Path, default=Path("reports"), help="报告和原始 JSON 的输出目录")
    parser.add_argument("--max-pages", type=int, default=3, help="收集 10 个 ASIN 前最多查找的搜索页数（默认 3）")
    parser.add_argument("--browser-path", type=Path, help="指定浏览器可执行文件路径（默认 Google Chrome）")
    parser.add_argument("--headed", action="store_true", help="显示采集使用的浏览器窗口")
    args = parser.parse_args(argv)
    if args.input_json and (args.keyword is not None or args.ai_extract):
        parser.error("--input-json 不能与关键词或 --ai-extract 同时使用")
    if not args.input_json and (not args.keyword or not args.keyword.strip()):
        parser.error("请输入关键词或使用 --input-json")
    if args.max_pages < 1:
        parser.error("--max-pages 必须为正整数")

    analysis = analysis_note = analysis_error = None
    pending_synonyms = []
    try:
        model = ModelClient.from_environment() if args.ai_analysis or args.ai_extract else None
        if args.input_json:
            report = json.loads(args.input_json.read_text(encoding="utf-8-sig"))
            if not isinstance(report, dict) or not isinstance(report.get("products"), list) or not report.get("keyword"):
                raise ValueError("请输入本工具导出的竞品 JSON")
        else:
            report = collect_with_browser(
                args.keyword.strip(), args.max_pages, model if args.ai_extract else None,
                browser_path=args.browser_path, headed=args.headed,
            )
        if args.ai_analysis:
            try:
                analysis = model_selling_points(
                    model, report["keyword"], report["products"],
                    progress=lambda message: print(message, file=sys.stderr, flush=True),
                    on_incomplete=pending_synonyms.extend,
                )
                analysis_note = (
                    f"卖点归并使用模型 {model.model}。证据分批分析，同义卖点跨批合并，覆盖数由程序按 ASIN 去重。"
                    "模型每条最多读取 260 字符，报告引用采集原文。"
                    if analysis[0] else "没有可提交给模型的卖点证据。"
                )
                if pending_synonyms:
                    examples = "、".join(f"「{a}」与「{b}」" for a, b in pending_synonyms[:5])
                    warning = (
                        f"跨批同义比较仍有 {len(pending_synonyms)} 对标签未核实，"
                        f"例如 {examples}。报告保留已完成的 AI 分析和合并，未确认同义的主题单独列出。"
                    )
                    analysis_note += warning
                    print(warning, file=sys.stderr)
            except ModelError as exc:
                analysis_error = str(exc)
                analysis_note = f"AI 卖点归并未完成（{analysis_error}），以下使用本地规则分析。"
                print(analysis_note, file=sys.stderr)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        name = datetime.now(timezone.utc).strftime("amazon-us-%Y%m%dT%H%M%S-%fZ")
        output = args.output_dir / f"{name}.md"
        output.write_text(render_report(report, analysis, analysis_note), encoding="utf-8")
        if not args.input_json:
            output.with_suffix(".json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
    except Exception as exc:
        print(f"运行失败 · {exc}", file=sys.stderr)
        return 1
    print(f"报告 · {output.resolve()}")
    print(f"原始数据 · {(args.input_json or output.with_suffix('.json')).resolve()}")
    if report.get("ai_extraction_error"):
        print(f"AI 补采停止 · {report['ai_extraction_error']}", file=sys.stderr)
    has_details = any(product["title"] for product in report["products"])
    collection_error = not args.input_json and (
        report["search_error"] or report["detail_stop"] or (report["products"] and not has_details)
    )
    return int(bool(
        analysis_error or pending_synonyms
        or (args.ai_extract and report.get("ai_extraction_error")) or collection_error
    ))
