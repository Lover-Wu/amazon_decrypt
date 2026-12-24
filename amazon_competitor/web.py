"""Local web workspace for Amazon US product research."""

import argparse
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, FileResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
import uvicorn

from .library import Library, excel, validate_report
import json
from pathlib import Path
import re
from threading import Lock
from urllib.parse import urlsplit
from uuid import uuid4

from . import WEB_PRODUCT_LIMIT
from .monitor import Monitor
from .business import Business, HEADERS
from .sourcing import Sourcing, image_response
from .reviews import Reviews, ModelError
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


def parse_batch(entries):
    if not isinstance(entries, list) or not entries or len(entries) > 1000:
        raise ValueError("请提供 ASIN 或 Amazon 商品链接列表")
    unique = {}
    for index, value in enumerate(entries, 1):
        try:
            _, code = parse_query(value)
        except ValueError:
            code = None
        if not code:
            raise ValueError(f"第 {index} 条不是有效的 ASIN 或 Amazon 美国站商品链接")
        unique[code] = None
    if len(unique) > WEB_PRODUCT_LIMIT:
        raise ValueError(f"去重后每批最多 {WEB_PRODUCT_LIMIT} 件")
    return list(unique)


def read_batch_file(content):
    from io import BytesIO
    from zipfile import ZipFile
    import csv
    if content[:2] == b"PK":
        from openpyxl import load_workbook
        with ZipFile(BytesIO(content)) as archive:
            if len(archive.infolist()) > 500 or sum(f.file_size for f in archive.infolist()) > 20_000_000:
                raise ValueError("表格过大，请仅保留需要的商品编号")
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=True, keep_links=False)
        try:
            rows = list(workbook.active.iter_rows(max_row=1002, max_col=1, values_only=True))
        finally:
            workbook.close()
    else:
        rows = csv.reader(content.decode("utf-8-sig").splitlines())
    values = [str(r[0]).strip() for r in rows if r and r[0] is not None and str(r[0]).strip()]
    if values and values[0].lower() in ("asin", "商品编号", "商品链接", "链接", "url"):
        values.pop(0)
    return parse_batch(values)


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


class ResearchService:
    def __init__(self, workspace, library, browser_path=None, headed=False):
        self.collection_lock = Lock()
        self.analysis_lock = Lock()
        self.workspace = workspace
        self.library = library
        self.reviews = Reviews(library)
        self.browser_path = browser_path
        self.headed = headed

    def send_json(self, status, value):
        return JSONResponse(value, status_code=status)

    def handle_research(self, payload, resume_id=None, monitoring=False, reviewing=False):
        from .scraping.collection import ResearchPaused
        if not self.collection_lock.acquire(blocking=False):
            return self.send_json(409, {"error": "已有调研任务运行，请等待完成后再试"})
        try:
            saved = self.library.resume(resume_id) if resume_id else {}
            if saved:
                payload = saved["request"]
                monitoring = payload.get("monitoring", False)
                reviewing = payload.get("reviewing", False)
            merchant = payload.get("merchant")
            if merchant and (not isinstance(merchant, str) or not re.fullmatch("[A-Z0-9]{8,20}", merchant)):
                raise ValueError("Amazon 卖家编号不正确")
            asins = parse_batch(payload["asins"]) if payload.get("asins") is not None else None
            query, asin = (f"批量采集 · {len(asins)} 件", None) if asins else parse_query(payload.get("query"))
            postal_code = parse_postal_code(payload.get("postal_code", ""))
            if merchant and (asin or asins or not postal_code):
                raise ValueError("店铺调研需要美国邮编，不能与 ASIN 批量采集混用")
            product_limit = len(asins) if asins else payload.get("product_limit", 10)
            if type(product_limit) is not int or not 1 <= product_limit <= WEB_PRODUCT_LIMIT:
                raise ValueError(f"采集数量须为 1 到 {WEB_PRODUCT_LIMIT} 件的整数")
            request = dict(merchant=merchant, reviewing=reviewing, monitoring=monitoring, query=query, postal_code=postal_code or "", asins=asins, product_limit=product_limit,
                           auto_analyze=payload.get("auto_analyze") is True)
            job = resume_id or self.library.task(query, postal_code, 1 if asin else product_limit, request)
        except ValueError as exc:
            self.collection_lock.release()
            return self.send_json(400, {"error": str(exc)})
        except Exception:
            self.collection_lock.release()
            raise

        steps = saved.get("steps", [])
        def progress(message):
            steps.append(message)
            self.workspace.set_progress("research", message)
            self.library.update(job, steps)

        def checkpoint(products, count):
            if self.library.checkpoint(job, products, count) and count < len(products):
                raise ResearchPaused()

        status, batch = "失败", None
        directory = self.workspace.path.parent
        capture = ResearchScreenshots(directory / "screenshots", progress)
        try:
            capture.names = saved.get("screenshots", [])
            progress(f"从断点继续 · 已处理 {saved['processed']} 件" if saved else "正在准备 Amazon 搜索")
            from .scraping.collection import collect_with_browser
            from .web_analysis import search_keyword

            aliases = json.loads((ASSETS / "search-terms.json").read_text(encoding="utf-8"))
            if merchant and query == "店铺全部商品":
                keyword, search_note = "", None
            elif asin or asins:
                keyword, search_note = query, None
            elif payload.get("translated") and saved:
                keyword, search_note = payload["translated"], payload.get("translation_note")
            else:
                keyword, search_note = search_keyword(query, aliases)
                self.library.save_translation(job, keyword, search_note)
            report = collect_with_browser(
                keyword, max(3, (product_limit + 23) // 24 + 1),
                browser_path=self.browser_path, headed=self.headed, asin=asin, postal_code=postal_code,
                product_limit=product_limit, progress=progress, retries=3, capture=capture, interactive=True,
                profile=directory / ".research-browser_data" if postal_code else None,
                asins=asins, checkpoint=checkpoint, candidates=saved.get("candidates"),
                processed=saved.get("processed", 0), merchant=merchant,
            )
            progress("调研已结束" if report.get("search_error") or report.get("detail_stop") else
                     f"调研完成 · 获取 {len(report['products'])} 件商品")
            report["steps"] = steps
            report["screenshots"] = capture.names
            report["auto_analyze"] = request["auto_analyze"]
            if asins:
                report["asins"] = asins
            if keyword != query:
                report.update(keyword=query, search_keyword=keyword)
            if merchant:
                report["keyword"] = f"店铺 {merchant} · {query}"
            if search_note:
                report["search_note"] = search_note
            self.reviews.save(report)
            for item in report["products"]:
                if "public_reviews" in item:
                    item["sample_count"] = len(item.pop("public_reviews"))
            if any(item.get("title") or item.get("search_title") for item in report["products"]):
                try:
                    if monitoring or reviewing:
                        report["workspace_id"] = uuid4().hex
                        self.library.archive(report, "评论采集" if reviewing else "竞品监控")
                    else:
                        report = self.workspace.save_report(report)
                        self.library.archive(report, "实时采集")
                except OSError:
                    report["workspace_note"] = "采集已完成，最近调研未能保存到本机"
            if monitoring:
                self.monitor.record(postal_code, asins, report)
        except ResearchPaused:
            status = "已暂停"
            progress("已暂停，采集断点已保存")
            return self.send_json(200, {"paused": True, "job": job, "steps": steps})
        except ImportError:
            return self.send_json(503, {"error": "请先运行 python -m pip install -r requirements.txt"})
        except Exception as exc:
            print("采集异常", type(exc).__name__)
            return self.send_json(502, {"error": "采集启动或运行失败，请检查 Chrome 和网络，或导入已有报告",
                                 "steps": self.workspace.activity()["steps"], "screenshots": capture.names})
        else:
            batch = report.get("workspace_id")
            if batch:
                status = "部分完成" if report.get("search_error") or report.get("detail_stop") or any(
                    p.get("status") != "collected" for p in report["products"]) else "已完成"
            if report.get("detail_stop"):
                status = "采集中断"
            elif not batch and report["products"]:
                status = "全部失败"
            if report.get("search_error") or report.get("detail_stop"):
                progress(report.get("search_error") or report["detail_stop"])
            return self.send_json(200, report)
        finally:
            try:
                self.library.update(job, steps, status, batch, capture.names)
            finally:
                self.workspace.set_progress("research")
                self.collection_lock.release()

    def handle_reviews(self, payload):
        region = parse_postal_code(payload.get("region"))
        if not region:
            raise ValueError("请填写配送邮编")
        codes = parse_batch(payload.get("asins"))
        action = payload.get("action")
        if action == "collect":
            response = self.handle_research({"postal_code": region, "asins": codes}, reviewing=True)
            if response.status_code != 200:
                return response
            report = json.loads(response.body)
            return dict(paused=report.get("paused"), error=report.get("search_error") or report.get("detail_stop"),
                        counts={p["asin"]: p.get("sample_count", 0) for p in report.get("products", [])})
        if len(codes) != 1 or action not in ("view", "analyze"):
            raise ValueError("请选择一件商品")
        if action == "view":
            return self.reviews.view(codes[0], region, payload.get("ids"))
        if not self.analysis_lock.acquire(blocking=False):
            raise ValueError("已有模型分析正在运行")
        try:
            self.workspace.set_progress("analysis", "正在分析评论情感与用户痛点")
            return self.reviews.view(codes[0], region, payload.get("ids"), True,
                                     progress=lambda msg: self.workspace.set_progress("analysis", msg))
        except ModelError as exc:
            return self.send_json(502, {"error": str(exc)})
        finally:
            self.workspace.set_progress("analysis")
            self.analysis_lock.release()

    def handle_analysis(self, payload):
        if not self.analysis_lock.acquire(blocking=False):
            return self.send_json(409, {"error": "已有模型分析正在运行，请稍后再试"})
        try:
            self.workspace.set_progress("analysis", "模型正在生成中文对比")
            from .model.client import ModelError
            from .web_analysis import analyze_products

            try:
                result = analyze_products(payload, progress=lambda message: self.workspace.set_progress("analysis", message))
            except ValueError as exc:
                return self.send_json(400, {"error": str(exc)})
            except ModelError as exc:
                return self.send_json(502, {"error": str(exc)})
            else:
                workspace_id = payload.get("workspace_id")
                if isinstance(workspace_id, str) and workspace_id:
                    asins = [product["asin"].strip().upper() for product in payload["products"]]
                    try:
                        self.workspace.save_analysis(workspace_id, result, asins)
                    except OSError:
                        result["workspace_note"] = "分析已完成，结果未能保存到本机"
                self.library.add_analysis(workspace_id if isinstance(workspace_id, str) else None,
                                          str(payload.get("question") or "")[:500],
                                          {**result, "asins": [p["asin"] for p in payload["products"]]})
                return self.send_json(200, result)
        except ImportError:
            return self.send_json(503, {"error": "请先运行 python -m pip install -r requirements.txt"})
        except Exception as exc:
            print("分析异常", type(exc).__name__)
            return self.send_json(502, {"error": "模型分析暂时无法完成"})
        finally:
            self.workspace.set_progress("analysis")
            self.analysis_lock.release()


def create_app(path=WORKSPACE_FILE, browser_path=None, headed=False):
    library = Library(path.parent / "pinyan.db")
    library.migrate(path.parent)
    state = WorkspaceState(path)
    service = ResearchService(state, library, browser_path, headed)
    business = Business(library, service)
    sourcing = Sourcing(library, service)
    monitor = service.monitor = Monitor(library, service)
    from .scheduler import Scheduler
    scheduler = Scheduler(library,service,business,sourcing,monitor)
    app = FastAPI(lifespan=scheduler.lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.research_service = service
    app.state.scheduler = scheduler

    @app.get("/api/scheduler")
    def schedules():
        return scheduler.view()

    dist = ASSETS.parents[1] / "frontend" / "dist"

    @app.middleware("http")
    async def local(request: Request, call_next):
        host = request.headers.get("host")
        port = request.scope["server"][1]
        if host not in {f"localhost:{port}", f"127.0.0.1:{port}"} or request.headers.get("origin") not in (
                None, f"http://{host}"):
            return JSONResponse({"error": "请通过本机访问"}, status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.get("/api/library")
    def overview():
        return library.overview()

    @app.get("/api/reports/{ident}")
    def history(ident: str):
        return library.report(ident) or JSONResponse({"error": "未找到调研"}, status_code=404)

    @app.get("/api/ranks/{asin}")
    def ranks(asin: str, region: str = "", market: str = "Amazon US"):
        return library.rank_history(asin, market, region)

    @app.get("/api/prices/{asin}")
    def prices(asin: str, region: str = "", market: str = "Amazon US"):
        return library.price_history(asin, market, region)

    @app.get("/api/activity")
    def activity():
        return {**state.activity(), "unread": monitor.unread()}

    @app.get("/api/supply-image")
    def supply_image(url: str):
        return image_response(url)

    @app.get("/api/business")
    def business_view():
        return business.view()

    @app.get("/api/business/selection")
    def selection_view():
        from .selection import observations
        with library.db() as db:
            return observations(db)

    @app.get("/api/business/trends")
    def product_trends(product: str):
        from .selection import observations
        if not product or len(product) > 300:
            return JSONResponse({"error":"商品编号无效"},status_code=400)
        with library.db() as db:
            return observations(db,product)

    @app.get("/api/business/template")
    def business_template():
        return Response(("\ufeff" + ",".join(HEADERS) + "\r\n").encode(), media_type="text/csv",
                        headers={"Content-Disposition": "attachment; filename=marketplaces.csv"})

    @app.get("/api/monitor")
    def watch_list():
        return monitor.view()

    @app.get("/api/workspace")
    def workspace():
        return {**state.snapshot(), **state.activity(), "product_limit": WEB_PRODUCT_LIMIT}

    @app.get("/api/screenshots/{name}")
    def screenshot(name: str):
        if re.fullmatch(r"(delivery|search|detail|browser)-[a-f0-9]{32}\.png", name):
            image = path.parent / "screenshots" / name
            if image.is_file():
                return FileResponse(image)
        return Response(status_code=404)

    @app.post("/api/batch-file")
    async def batch_file(request: Request):
        if request.headers.get("content-type") != "application/octet-stream":
            return JSONResponse({"error": "请上传 CSV 或 XLSX 文件"}, status_code=415)
        try:
            if not 0 < int(request.headers.get("content-length", 0)) <= 2_000_000:
                raise ValueError("批量文件不能超过 2 MB")
            return await run_in_threadpool(read_batch_file, await request.body())
        except ValueError as exc:
            message = "请使用 UTF-8 CSV 或 XLSX" if isinstance(exc, UnicodeError) else str(exc)
            return JSONResponse({"error": message}, status_code=400)
        except Exception:
            return JSONResponse({"error": "无法读取表格，请检查第一列"}, status_code=400)

    @app.post("/api/{action}")
    async def submit(action: str, request: Request):
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            return JSONResponse({"error": "请求须使用 JSON"}, status_code=415)
        try:
            limit = 256 * 1024 if action == "research" else 12 * 1024 * 1024
            length = int(request.headers.get("content-length", "0"))
            if not 0 < length <= limit:
                raise ValueError("请求大小无效")
            data = await request.json()
            if not isinstance(data, dict):
                raise ValueError("请求内容须为对象")
            if action == "scheduler":
                return await run_in_threadpool(scheduler.action,data)
            if action == "google-trends":
                from .google_trends import explore
                return await run_in_threadpool(explore,service,data)
            if action == "sourcing":
                return await run_in_threadpool(sourcing.handle, data)
            if action == "channels":
                from .channels import handle
                return await run_in_threadpool(handle,service,data)
            if action == "business":
                return await run_in_threadpool(business.handle, data)
            if action == "reviews":
                return await run_in_threadpool(service.handle_reviews, data)
            if action == "monitor":
                return await run_in_threadpool(monitor.action, data)
            if action in ("pause", "resume"):
                job = data.get("job")
                if not isinstance(job, str) or not re.fullmatch("[a-f0-9]{32}", job):
                    raise ValueError("任务编号无效")
                if action == "pause":
                    if not library.pause(job):
                        raise ValueError("任务已结束或无法暂停")
                    return {"pausing": True}
                return await run_in_threadpool(service.handle_research, {}, job)
            if action == "research":
                return await run_in_threadpool(service.handle_research, data)
            if action == "analyze":
                return await run_in_threadpool(service.handle_analysis, data)
            if action in ("excel", "import"):
                validate_report(data)
                if action == "excel":
                    return Response(await run_in_threadpool(excel, data["products"]),
                                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                    headers={"Content-Disposition": "attachment; filename=products.xlsx"})
                data.pop("workspace_id", None)
                return await run_in_threadpool(library.archive, data, "文件导入")
        except (ValueError, TypeError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        return Response(status_code=404)

    if dist.is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"))

    @app.get("/")
    def home():
        return FileResponse(dist / "index.html" if dist.is_dir() else ASSETS / "index.html")

    @app.get("/{filename}")
    def original(filename: str):
        asset = STATIC.get("/" + filename)
        if filename == "classic":
            asset = STATIC["/"]
        return FileResponse(ASSETS / asset[0]) if asset else Response(status_code=404)

    return app


def main():
    parser = argparse.ArgumentParser(description="启动本地商品调研工作台")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--browser-path", type=Path)
    parser.add_argument("--headed", action="store_true")
    args = parser.parse_args()
    uvicorn.run(create_app(WORKSPACE_FILE, args.browser_path, args.headed),
                host="127.0.0.1", port=args.port, proxy_headers=False, access_log=False)


if __name__ == "__main__":
    main()
