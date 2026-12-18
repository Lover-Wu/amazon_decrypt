"""Local web workspace for Amazon US product research."""

import argparse
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
from threading import Lock
from urllib.parse import urlsplit
from uuid import uuid4

from . import WEB_PRODUCT_LIMIT
from .web_state import WorkspaceState


ASSETS = Path(__file__).with_name("web_assets")
WORKSPACE_FILE = ASSETS.parents[1] / "reports" / ".web-workspace.json"
STATIC = {
    "/": ("index.html", "text/html"),
    "/app.css": ("app.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
    "/search-terms.json": ("search-terms.json", "application/json"),
}
ASIN = re.compile(r"[A-Z0-9]{10}", re.ASCII | re.IGNORECASE)


def parse_query(value):
    if not isinstance(value, str) or not (query := value.strip()) or len(query) > 2048:
        raise ValueError("请输入关键词、ASIN 或 Amazon 美国站商品链接")
    if ASIN.fullmatch(query):
        return query.upper(), query.upper()
    if "://" in query or re.match(r"^(?:www\.)?amazon\.", query, re.IGNORECASE):
        url = urlsplit(query if "://" in query else f"https://{query}")
        match = re.search(r"/(?:dp|gp/product)/([A-Z0-9]{10})(?:/|$)", url.path, re.ASCII | re.IGNORECASE)
        if (url.scheme not in {"http", "https"} or url.netloc.lower()
                not in {"amazon.com", "www.amazon.com"} or not match):
            raise ValueError("请粘贴 Amazon 美国站的商品详情链接，或直接输入 ASIN")
        return match[1].upper(), match[1].upper()
    if len(query) > 160:
        raise ValueError("搜索关键词最多 160 个字符")
    return query, None


def parse_postal_code(value):
    if not isinstance(value, str) or (value.strip() and not re.fullmatch(r"[0-9]{5}", value.strip())):
        raise ValueError("美国邮编须为 5 位数字，例如 10001")
    return value.strip() or None


class ResearchScreenshots:
    def __init__(self, directory, progress):
        self.directory = directory
        self.progress = progress
        self.names = []

    def __call__(self, page, stage):
        if len(self.names) >= 6:
            return
        try:
            url = urlsplit(page.url)
            if url.hostname not in {"amazon.com", "www.amazon.com"} or url.path.startswith("/ap/"):
                return
            data = page.get_screenshot(as_bytes="png")
            if not data or not data.startswith(b"\x89PNG"):
                raise ValueError("Invalid screenshot")
            self.directory.mkdir(parents=True, exist_ok=True)
            name = f"{stage}-{uuid4().hex}.png"
            (self.directory / name).write_bytes(data)
            self.names.append(name)
            self.progress(f"异常截图已保存 · {name}")
        except Exception:
            self.progress("当前页面无法截图，继续处理原始问题")


class ResearchHandler(BaseHTTPRequestHandler):
    collection_lock = Lock()
    analysis_lock = Lock()
    workspace = WorkspaceState(WORKSPACE_FILE)

    def __init__(self, *args, browser_path=None, headed=False, **kwargs):
        self.browser_path = browser_path
        self.headed = headed
        super().__init__(*args, **kwargs)

    def send_content(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type if content_type == "image/png" else f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, value):
        self.send_content(status, "application/json", json.dumps(value, ensure_ascii=False).encode("utf-8"))

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in {"/api/workspace", "/api/activity"} or path.startswith("/api/screenshots/"):
            if not self.is_local_request():
                self.send_json(403, {"error": "请通过本机地址打开网页"})
                return
            if path == "/api/activity":
                self.send_json(200, self.workspace.activity())
                return
            if path.startswith("/api/screenshots/"):
                name = path.removeprefix("/api/screenshots/")
                if re.fullmatch(r"(delivery|search|detail|browser)-[a-f0-9]{32}\.png", name):
                    try:
                        data = (self.workspace.path.parent / "screenshots" / name).read_bytes()
                    except OSError:
                        pass
                    else:
                        self.send_content(200, "image/png", data)
                        return
                self.send_error(404)
                return
            state = self.workspace.snapshot()
            if state["progress"].get("research"):
                state["steps"] = self.workspace.activity()["steps"]
            self.send_json(200, {**state, "product_limit": WEB_PRODUCT_LIMIT})
            return
        asset = STATIC.get(path)
        if not asset:
            self.send_error(404)
            return
        filename, content_type = asset
        self.send_content(200, content_type, (ASSETS / filename).read_bytes())

    def is_local_request(self):
        port = self.server.server_port
        host = self.headers.get("Host")
        return host in {f"127.0.0.1:{port}", f"localhost:{port}"} and self.headers.get("Origin") in (None, f"http://{host}")

    def do_POST(self):
        if self.path not in {"/api/research", "/api/analyze"}:
            self.send_error(404)
            return
        if self.headers.get_content_type() != "application/json":
            self.send_json(415, {"error": "请求须使用 JSON"})
            return
        if not self.is_local_request():
            self.send_json(403, {"error": "请通过本机地址打开网页"})
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            limit = 2 * 1024 * 1024 if self.path == "/api/analyze" else 16384
            if not 0 < length <= limit:
                raise ValueError("请求大小无效")
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError("请求须为 JSON 对象")
        except (ValueError, UnicodeError) as exc:
            message = "请求内容不是有效的 JSON" if isinstance(exc, (json.JSONDecodeError, UnicodeError)) else str(exc)
            self.send_json(400, {"error": message})
            return
        if self.path == "/api/analyze":
            self.handle_analysis(payload)
        else:
            self.handle_research(payload)

    def handle_research(self, payload):
        try:
            query, asin = parse_query(payload.get("query"))
            postal_code = parse_postal_code(payload.get("postal_code", ""))
            product_limit = payload.get("product_limit", 10)
            if type(product_limit) is not int or not 1 <= product_limit <= WEB_PRODUCT_LIMIT:
                raise ValueError(f"采集数量须为 1 到 {WEB_PRODUCT_LIMIT} 件的整数")
        except ValueError as exc:
            self.send_json(400, {"error": str(exc)})
            return
        if not self.collection_lock.acquire(blocking=False):
            self.send_json(409, {"error": "已有调研任务运行，请等待完成后再试"})
            return
        progress = partial(self.workspace.set_progress, "research")
        directory = self.workspace.path.parent
        capture = ResearchScreenshots(directory / "screenshots", progress)
        try:
            progress("正在准备 Amazon 搜索")
            from .scraping.collection import collect_with_browser
            from .web_analysis import search_keyword

            aliases = json.loads((ASSETS / "search-terms.json").read_text(encoding="utf-8"))
            keyword, search_note = (query, None) if asin else search_keyword(query, aliases)
            report = collect_with_browser(
                keyword, max(3, (product_limit + 23) // 24 + 1),
                browser_path=self.browser_path, headed=self.headed, asin=asin, postal_code=postal_code,
                product_limit=product_limit, progress=progress, retries=3, capture=capture, interactive=True,
                profile=directory / ".research-browser_data" if postal_code else None,
            )
            progress("调研已结束" if report.get("search_error") or report.get("detail_stop") else
                     f"调研完成 · 获取 {len(report['products'])} 件商品")
            report["steps"] = self.workspace.activity()["steps"]
            report["screenshots"] = capture.names
            if keyword != query:
                report.update(keyword=query, search_keyword=keyword)
            if search_note:
                report["search_note"] = search_note
            if any(item.get("title") or item.get("search_title") for item in report["products"]):
                try:
                    report = self.workspace.save_report(report)
                except OSError:
                    report["workspace_note"] = "采集已完成，最近调研未能保存到本机"
        except ImportError:
            self.send_json(503, {"error": "请先运行 python -m pip install -r requirements.txt"})
        except Exception as exc:
            self.log_error("Amazon collection failed: %s", exc)
            self.send_json(502, {"error": "采集启动或运行失败，请检查 Chrome 和网络，或导入已有报告",
                                 "steps": self.workspace.activity()["steps"], "screenshots": capture.names})
        else:
            self.send_json(200, report)
        finally:
            self.workspace.set_progress("research")
            self.collection_lock.release()

    def handle_analysis(self, payload):
        if not self.analysis_lock.acquire(blocking=False):
            self.send_json(409, {"error": "已有模型分析正在运行，请稍后再试"})
            return
        try:
            self.workspace.set_progress("analysis", "模型正在生成中文对比")
            from .model.client import ModelError
            from .web_analysis import analyze_products

            try:
                result = analyze_products(payload, progress=lambda message: self.workspace.set_progress("analysis", message))
            except ValueError as exc:
                self.send_json(400, {"error": str(exc)})
            except ModelError as exc:
                self.send_json(502, {"error": str(exc)})
            else:
                workspace_id = payload.get("workspace_id")
                if isinstance(workspace_id, str) and workspace_id:
                    asins = [product["asin"].strip().upper() for product in payload["products"]]
                    try:
                        self.workspace.save_analysis(workspace_id, result, asins)
                    except OSError:
                        result["workspace_note"] = "分析已完成，结果未能保存到本机"
                self.send_json(200, result)
        except ImportError:
            self.send_json(503, {"error": "请先运行 python -m pip install -r requirements.txt"})
        except Exception as exc:
            self.log_error("Model analysis failed: %s", type(exc).__name__)
            self.send_json(502, {"error": "模型分析暂时无法完成"})
        finally:
            self.workspace.set_progress("analysis")
            self.analysis_lock.release()


def main():
    parser = argparse.ArgumentParser(description="启动本地商品调研工作台")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--browser-path", type=Path)
    parser.add_argument("--headed", action="store_true")
    args = parser.parse_args()
    handler = partial(ResearchHandler, browser_path=args.browser_path, headed=args.headed)
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
        print(f"商品调研工作台 · http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
