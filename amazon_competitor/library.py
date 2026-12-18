"""Append-only research archive, keyed by collection and delivery region."""
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sqlite3
from uuid import uuid4


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def dump(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False)


def validate_report(report):
    if not isinstance(report, dict) or not isinstance(report.get("keyword"), str):
        raise ValueError("请选择品研导出的 JSON 调研报告")
    items = report.get("products")
    if not isinstance(items, list) or not 1 <= len(items) <= 5000:
        raise ValueError("报告需包含 1 到 5000 件商品")
    seen = set()
    for p in items:
        if not isinstance(p, dict) or not re.fullmatch("[a-zA-Z0-9]{10}", str(p.get("asin", ""))):
            raise ValueError("商品 ASIN 无效")
        if not isinstance(p["asin"], str) or not isinstance(p.get("region", ""), str):
            raise ValueError("商品标识格式不正确")
        key = (p["asin"].upper(), str(p.get("region", "")))
        if key in seen:
            raise ValueError("同一地区存在重复 ASIN")
        seen.add(key)
        for field, expected in (("product_details", dict), ("images", list), ("sales_ranks", list),
                                ("bullet_points", list)):
            if p.get(field) is not None and not isinstance(p[field], expected):
                raise ValueError("商品属性格式不正确")
        variants = p.get("variants", [])
        if not isinstance(variants, list) or any(
                not isinstance(v, dict) or not isinstance(v.get("asin"), str)
                or not re.fullmatch("[A-Za-z0-9]{10}", v["asin"])
                or not isinstance(v.get("options", {}), dict) for v in variants):
            raise ValueError("SKU 数据格式不正确")
        if any(not isinstance(rank, dict) for rank in p.get("sales_ranks") or []):
            raise ValueError("排名格式不正确")
    if "asins" in report and (not isinstance(report["asins"], list) or not all(
            isinstance(code, str) and re.fullmatch("[a-zA-Z0-9]{10}", code) for code in report["asins"])):
        raise ValueError("批量商品编号格式不正确")
    for field in ("steps", "screenshots"):
        if field in report and (not isinstance(report[field], list) or not all(isinstance(x, str) for x in report[field])):
            raise ValueError("采集日志格式不正确")
    for field in ("marketplace", "generated_at", "details_at", "workspace_id"):
        if report.get(field) is not None and not isinstance(report[field], str):
            raise ValueError("报告字段格式不正确")
    if not isinstance(report.get("delivery", {}), dict):
        raise ValueError("配送信息格式不正确")


class Library:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS batches(
                    id TEXT PRIMARY KEY, keyword TEXT, region TEXT, collected TEXT, origin TEXT, payload TEXT);
                CREATE TABLE IF NOT EXISTS snapshots(
                    batch TEXT REFERENCES batches(id), asin TEXT, market TEXT, region TEXT, payload TEXT,
                    PRIMARY KEY(batch, asin, market, region));
                CREATE INDEX IF NOT EXISTS product_index ON snapshots(asin,market,region);
                CREATE TABLE IF NOT EXISTS analyses(
                    id TEXT PRIMARY KEY, batch TEXT, created TEXT, question TEXT, payload TEXT);
                CREATE TABLE IF NOT EXISTS checkpoints(
                    job TEXT PRIMARY KEY, request TEXT NOT NULL, candidates TEXT DEFAULT '[]',
                    processed INTEGER DEFAULT 0, pause INTEGER DEFAULT 0);
                CREATE TABLE IF NOT EXISTS jobs(
                    id TEXT PRIMARY KEY, keyword TEXT, region TEXT, target INTEGER, started TEXT,
                    state TEXT, steps TEXT, batch TEXT, screenshots TEXT);
            """)
            db.execute("UPDATE jobs SET state='服务中断' WHERE state='运行中'")

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def archive(self, report, origin, analysis=None):
        validate_report(report)
        ident = report.get("workspace_id") or sha256(dump(report).encode()).hexdigest()
        record = dict(report, workspace_id=ident)
        region = str((report.get("delivery") or {}).get("postal_code") or "")
        with self.db() as db:
            inserted = db.execute("INSERT OR IGNORE INTO batches VALUES (?,?,?,?,?,?)",
                                  (ident, report["keyword"], region, report.get("details_at") or
                                   report.get("generated_at"), origin, dump(record)))
            if inserted.rowcount:
                for p in report["products"]:
                    if not p.get("demo") and not report.get("demo") and (p.get("title") or p.get("search_title")):
                        db.execute("INSERT INTO snapshots VALUES (?,?,?,?,?)", (
                            ident, p["asin"].upper(), report.get("marketplace") or "Amazon US",
                            str(p.get("region") or region), dump(p)))
            if analysis and not db.execute("SELECT 1 FROM analyses WHERE batch=?", (ident,)).fetchone():
                db.execute("INSERT OR IGNORE INTO analyses VALUES (?,?,?,?,?)",
                           ("old-" + ident, ident, None, "", dump(analysis)))
        return record

    def migrate(self, directory):
        for path in sorted(directory.glob("*.json"), key=lambda p: (p.name == ".web-workspace.json", p.name)):
            try:
                data = json.loads(path.read_bytes())
                if isinstance(data, dict):
                    report = data.get("report", data)
                    if isinstance(report, dict) and report.get("products"):
                        self.archive(report, "历史迁移", data.get("analysis"))
            except (ValueError, TypeError, OSError, sqlite3.Error) as error:
                print(f"未迁移 {path.name}，原文件已保留：{error}")

    def add_analysis(self, batch, question, result):
        with self.db() as db:
            db.execute("INSERT INTO analyses VALUES (?,?,?,?,?)", (uuid4().hex, batch, now(), question, dump(result)))

    def task(self, keyword, region, target, request=None):
        key = uuid4().hex
        with self.db() as db:
            db.execute("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?)",
                       (key, keyword, region, target, now(), "运行中", "[]", None, "[]"))
            if request:
                db.execute("INSERT INTO checkpoints(job,request) VALUES (?,?)", (key, dump(request)))
        return key

    def save_translation(self, key, keyword, note):
        with self.db() as db:
            db.execute("""UPDATE checkpoints SET request=json_set(request, '$.translated', ?,
                          '$.translation_note', ?) WHERE job=?""", (keyword, note, key))

    def checkpoint(self, key, products, processed):
        with self.db() as db:
            db.execute("UPDATE checkpoints SET candidates=?,processed=? WHERE job=?",
                       (dump(products), processed, key))
            return bool(db.execute("SELECT pause FROM checkpoints WHERE job=?", (key,)).fetchone()[0])

    def pause(self, key):
        with self.db() as db:
            return db.execute("""UPDATE checkpoints SET pause=1 WHERE job=? AND EXISTS
                               (SELECT 1 FROM jobs WHERE id=job AND state='运行中')""", (key,)).rowcount

    def resume(self, key):
        with self.db() as db:
            row = db.execute("""SELECT c.*,j.steps,j.screenshots FROM checkpoints c JOIN jobs j ON j.id=c.job
                                WHERE c.job=? AND j.state IN ('已暂停','服务中断','失败','采集中断')""", (key,)).fetchone()
            if not row:
                raise ValueError("找不到可继续的任务")
            db.execute("UPDATE checkpoints SET pause=0 WHERE job=?", (key,))
            db.execute("UPDATE jobs SET state='运行中' WHERE id=?", (key,))
            return {k: json.loads(row[k]) for k in ("request","candidates","steps","screenshots")} | {
                "processed": row["processed"]}

    def rank_history(self, asin, market, region):
        """Preserve category identity. Missing ranks are never treated as zero."""
        with self.db() as db:
            rows = db.execute("""SELECT b.collected,s.payload FROM snapshots s JOIN batches b ON s.batch=b.id
                                 WHERE s.asin=? AND s.market=? AND s.region=? ORDER BY b.rowid""",
                              (asin.upper(), market, region)).fetchall()
        groups = {}
        for row in rows:
            item = json.loads(row["payload"])
            stamp = item.get("observed") or row["collected"]
            try:
                dt = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    continue
                utc = dt.astimezone(timezone.utc)
            except (ValueError, OverflowError):
                continue
            for entry in item.get("sales_ranks") or []:
                name, rank = entry.get("category"), entry.get("rank")
                if not isinstance(name, str) or not name.strip() or type(rank) is not int or rank <= 0:
                    continue
                label = " ".join(name.split())
                group = groups.setdefault(label.casefold(), (label, {}))
                group[1][utc] = rank
        return [{"category": label, "points": [{"at": at.isoformat(), "rank": values[at]}
                 for at in sorted(values)]} for label, values in groups.values()]

    def price_history(self, asin, market, region):
        with self.db() as db:
            rows = db.execute("""SELECT b.collected,s.payload FROM snapshots s JOIN batches b ON s.batch=b.id
                                 WHERE s.asin=? AND s.market=? AND s.region=? ORDER BY b.rowid""",
                              (asin.upper(), market, region)).fetchall()
        points = {}
        for row in rows:
            item = json.loads(row["payload"])
            stamp = item.get("observed") or row["collected"]
            price = re.fullmatch(r"(?:US)?[$]([0-9,]+(?:[.][0-9]+)?)", str(item.get("price", "")).strip())
            if not stamp or not price:
                continue
            try:
                dt = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    continue
                value = float(price[1].replace(",", ""))
                if not 0 < value < 1e12:
                    continue
            except ValueError:
                continue
            utc = dt.astimezone(timezone.utc)
            points[utc] = dict(at=utc.isoformat(), price=value, source=item.get("price_source") or "商品报价")
        return [points[key] for key in sorted(points)]

    def update(self, key, steps, state="运行中", batch=None, screenshots=()):
        with self.db() as db:
            db.execute("UPDATE jobs SET steps=?,state=?,batch=?,screenshots=? WHERE id=?",
                       (dump(steps), state, batch, dump(screenshots), key))
            if state in ("已完成", "部分完成"):
                db.execute("UPDATE checkpoints SET candidates='[]',pause=0 WHERE job=?", (key,))

    def report(self, ident):
        with self.db() as db:
            row = db.execute("SELECT payload FROM batches WHERE id=?", (ident,)).fetchone()
            return json.loads(row[0]) if row else None

    def overview(self):
        with self.db() as db:
            batches = [dict(r) for r in db.execute("""
                SELECT b.id,keyword,b.region,collected,origin,count(s.asin) AS size
                FROM batches b LEFT JOIN snapshots s ON b.id=s.batch
                GROUP BY b.id ORDER BY b.rowid DESC""")]
            items = [dict(json.loads(r["payload"]), region=r["region"], batch=r["batch"],
                          observed=json.loads(r["payload"]).get("observed") or r["collected"], market=r["market"]) for r in db.execute("""
                SELECT * FROM (SELECT s.*,b.collected, row_number() OVER(
                    PARTITION BY s.asin,s.region,s.market ORDER BY coalesce(json_extract(s.payload,'$.observed'),b.collected,'') DESC,b.rowid DESC
                ) AS position FROM snapshots s JOIN batches b ON s.batch=b.id)
                WHERE position=1 ORDER BY collected DESC, batch, json_extract(payload,'$.rank')""")]
            tasks = [dict(dict(r), steps=json.loads(r["steps"]), screenshots=json.loads(r["screenshots"]))
                     for r in db.execute("""SELECT j.*,c.processed,c.pause,json_extract(c.request,'$.asins') as asins
                            FROM jobs j LEFT JOIN checkpoints c ON j.id=c.job
                            WHERE j.rowid IN (SELECT rowid FROM jobs ORDER BY rowid DESC LIMIT 100)
                            OR j.state IN ('已暂停','服务中断','采集中断') ORDER BY j.rowid DESC""")]
            for task in tasks:
                task["asins"] = json.loads(task["asins"] or "[]")
            analyses = [dict(dict(r), payload=json.loads(r["payload"])) for r in
                        db.execute("SELECT * FROM analyses ORDER BY rowid DESC LIMIT 100")]
        return dict(batches=batches, products=items, tasks=tasks, analyses=analyses)


def excel(items):
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    book = Workbook()
    sheet = book.active
    sheet.title = "商品明细"
    sheet.append(["ASIN", "商品标题", "配送邮编", "价格", "评分", "评分数", "评论数", "畅销榜排名", "卖点", "商品链接", "主图", "采集时间"])
    for row, p in enumerate(items, 2):
        ranks = " / ".join(f"#{r.get('rank')} {r.get('category')}" for r in p.get("sales_ranks") or [] if isinstance(r, dict))
        fields = [p["asin"], p.get("title") or p.get("search_title"), p.get("region"), p.get("price"), p.get("rating"),
                  p.get("rating_count"), p.get("review_count"), ranks, " / ".join(map(str, p.get("bullet_points") or [])),
                  p.get("url"), (p.get("images") or [""])[0], p.get("observed")]
        sheet.append([v if v is None or isinstance(v, (int, float)) else ILLEGAL_CHARACTERS_RE.sub("", str(v)) for v in fields])
        for cell in sheet[row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"
    sheet.freeze_panes = "B2"
    sheet.auto_filter.ref = sheet.dimensions
    for col, width in zip("ABCDEFGHIJKL", [16, 56, 14, 14, 10, 12, 12, 36, 60, 38, 35, 28]):
        sheet.column_dimensions[col].width = width
    if any(p.get("variants") for p in items):
        skus = book.create_sheet("SKU 规格")
        skus.append(["来源商品", "父 ASIN", "子 ASIN", "配送邮编", "规格组合", "公开报价", "采集时间"])
        sku_row = 1
        for item in items:
            for variant in item.get("variants", []):
                options = " / ".join(f"{k} · {v}" for k, v in variant.get("options", {}).items())
                fields = [item["asin"], item.get("parent_asin"), variant["asin"], item.get("region"),
                          options, variant.get("price"), item.get("observed")]
                skus.append([ILLEGAL_CHARACTERS_RE.sub("", str(value or "")) for value in fields])
                sku_row += 1
                for cell in skus[sku_row]:
                    cell.data_type = "s"
        skus.freeze_panes = "D2"
        skus.auto_filter.ref = skus.dimensions
        for col, width in zip("ABCDEFG", [17, 17, 17, 14, 76, 15, 28]):
            skus.column_dimensions[col].width = width
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()
