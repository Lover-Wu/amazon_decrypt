"""Local recurring research and opt-in delivery."""

from contextlib import asynccontextmanager
from datetime import timedelta
import json
import logging
from pathlib import Path
import re
import shutil
import subprocess
from threading import Event, Thread

from . import channels, notify
from .library import dump
from .monitor import clock
from .selection import observations

WORKER = Path(__file__).resolve().parents[1] / "frontend" / "scheduled.mjs"


def next_due(now, at, weekday):
    hour, minute = map(int, at.split(":"))
    due = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if due <= now:
        due += timedelta(days=1)
    if weekday != -1:
        due += timedelta(days=(weekday - due.weekday()) % 7)
    return due.isoformat()


def validate(data):
    c = data.get("config")
    if not isinstance(c, dict) or data.get("consent") is not True:
        raise ValueError("请确认选品条件和定时模型调用")
    if not isinstance(c.get("category"), str) or not 1 <= len(c["category"].strip()) <= 120:
        raise ValueError("请填写品类")
    sites = c.get("sites")
    if (
        not isinstance(sites, list)
        or not 1 <= len(sites) <= 6
        or not all(m in channels.SITES for m in sites)
    ):
        raise ValueError("请选择平台")
    for k, limit in dict(
        words=3, limit=30, candidates=20, offers=10, maxCalls=500, minutes=720, qty=10000000
    ).items():
        if type(c.get(k)) is not int or not 1 <= c[k] <= limit:
            raise ValueError("任务数量或限额无效")
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", data.get("time", "")) or data.get(
        "weekday"
    ) not in range(-1, 7):
        raise ValueError("请检查执行时间")
    if not re.fullmatch(r"\d{5}", c.get("zip", "")) or not isinstance(c.get("fees"), dict):
        raise ValueError("请检查地区与费用")
    if any(not isinstance(c["fees"].get(m), dict) for m in sites):
        raise ValueError("请补齐平台费率")
    for k in ("fx", "budget", "maxKg", "step", "divisor", "kg", "length", "width", "height"):
        if type(c.get(k)) not in (int, float) or c[k] <= 0:
            raise ValueError("请检查预算和物流参数")
    if not isinstance(data.get("settings"), dict) or not isinstance(data.get("plans"), dict):
        raise ValueError("请同步风险与包装参数")


class Scheduler:
    def __init__(self, library, service, business, sourcing, monitor):
        self.library, self.service, self.business, self.sourcing, self.monitor = (
            library,
            service,
            business,
            sourcing,
            monitor,
        )
        self.stop = Event()
        with library.db() as db:
            notify.initialize(db)
            db.executescript("""
            CREATE TABLE IF NOT EXISTS schedules(id INTEGER PRIMARY KEY AUTOINCREMENT, category TEXT,
              payload TEXT, at TEXT,weekday INTEGER,due TEXT,enabled INTEGER);
            CREATE TABLE IF NOT EXISTS scheduled_runs(id INTEGER PRIMARY KEY AUTOINCREMENT, schedule INTEGER,
              category TEXT,started TEXT,status TEXT,checkpoint TEXT,count INTEGER,total REAL);
            UPDATE scheduled_runs SET status='服务中断' WHERE status='运行中';
            """)

    @asynccontextmanager
    async def lifespan(self, app):
        self.stop.clear()

        def loop(callback, interval):
            while not self.stop.wait(interval):
                try:
                    callback()
                except Exception:
                    logging.error("后台任务执行失败，请查看调度中心")

        workers = [
            Thread(target=loop, args=(self.tick, 15), daemon=True),
            Thread(target=loop, args=(lambda: notify.flush(self.library), 5), daemon=True),
        ]
        async with self.monitor.lifespan(app):
            for t in workers:
                t.start()
            try:
                yield
            finally:
                self.stop.set()
                for t in workers:
                    t.join(1)

    def view(self):
        with self.library.db() as db:

            def rows(sql):
                return [dict(r) for r in db.execute(sql)]

            return dict(
                ready=notify.configured(notify.settings()),
                topics=notify.TOPICS,
                routes=[list(r) for r in db.execute("SELECT * FROM routes")],
                node=bool(shutil.which("node") and WORKER.is_file()),
                plans=rows("""SELECT id,category,at,weekday,due,enabled,
                    json_extract(payload,'$.config.maxCalls') calls,json_extract(payload,'$.config.sites') sites
                    FROM schedules ORDER BY id DESC"""),
                runs=rows("""SELECT id,category,started,status,count,total,
                     json_extract(checkpoint,'$.current') step,json_extract(checkpoint,'$.calls') calls
                     FROM scheduled_runs ORDER BY id DESC LIMIT 40"""),
                delivery=rows("SELECT * FROM outbox ORDER BY id DESC LIMIT 50"),
            )

    def action(self, data):
        action = data.get("action")
        ident = data.get("id")
        now = clock()
        if action == "test":
            try:
                notify.deliver(data.get("channel"), "品研 Pro · 连接测试", notify.settings())
                return {"ok": True}
            except Exception:
                raise ValueError("发送失败，请检查配置、机器人安全规则和网络") from None
        with self.library.db() as db:
            if action == "routes":
                notify.configure(db, data.get("routes"))
            elif action == "create":
                validate(data)
                if not shutil.which("node"):
                    raise ValueError("需安装 Node.js 22.12 或以上版本并重启服务")
                at, day = data["time"], data["weekday"]
                db.execute(
                    "INSERT INTO schedules(category,payload,at,weekday,due,enabled) VALUES(?,?,?,?,?,1)",
                    (data["config"]["category"], dump(data), at, day, next_due(now, at, day)),
                )
            elif action == "result":
                row = db.execute("SELECT checkpoint FROM scheduled_runs WHERE id=?", (ident,)).fetchone()
                if not row or not row[0]:
                    raise ValueError("暂无任务快照")
                return json.loads(row[0])
            elif action in ("pause", "enable", "remove", "now", "sync"):
                row = db.execute("SELECT * FROM schedules WHERE id=?", (ident,)).fetchone()
                if not row:
                    raise ValueError("计划不存在")
                if (
                    action in ("now", "enable")
                    and db.execute(
                        "SELECT 1 FROM scheduled_runs WHERE schedule=? AND status='运行中'", (ident,)
                    ).fetchone()
                ):
                    raise ValueError("当前计划仍在运行，请等待结束")
                if action == "remove":
                    db.execute("DELETE FROM schedules WHERE id=?", (ident,))
                elif action == "sync":
                    original = json.loads(row["payload"])
                    original.update(settings=data.get("settings"), plans=data.get("plans"))
                    validate(original)
                    db.execute("UPDATE schedules SET payload=? WHERE id=?", (dump(original), ident))
                else:
                    due = (
                        now.isoformat() if action == "now" else next_due(now, row["at"], row["weekday"])
                    )
                    db.execute(
                        "UPDATE schedules SET enabled=?,due=? WHERE id=?",
                        (action != "pause", due, ident),
                    )
            elif action == "completed":
                n = data.get("count")
                if type(n) is not int or n not in range(21):
                    raise ValueError("候选数无效")
                notify.enqueue(
                    db, "选品结果", f"手动任务 · {str(data.get('category', ''))[:120]} · 候选 {n} 款"
                )
            else:
                raise ValueError("未知操作")
        return {"ok": True}

    def dispatch(self, path, data):
        if path == "google-trends":
            from .google_trends import explore

            return explore(self.service, data)
        if path == "channels":
            return channels.handle(self.service, data)
        if path == "business" and data.get("action") in ("workflow_terms", "workflow_supply"):
            return self.business.handle(data)
        if path == "sourcing" and data.get("action") in (
            "append",
            "detail",
            "inspect",
            "vision",
            "spec",
        ):
            return self.sourcing.handle(data)
        if path == "inventory":
            keys = {(h["market"], h["region"], h["asin"]) for h in data}

            def match(p):
                return (p["market"], p["region"], p["asin"]) in keys

            b = self.business.view()
            products = [p for p in self.library.overview()["products"] if match(p)]
            with self.library.db() as db:
                signals = observations(db)
            return dict(
                products=products,
                external=[p for p in b["external"] if match(p)],
                costs=b["costs"],
                quotes=b["quotes"],
                **signals,
            )
        raise ValueError("不支持的任务步骤")

    def tick(self):
        if self.service.collection_lock.locked() or self.service.analysis_lock.locked():
            return
        now = clock()
        with self.library.db() as db:
            db.execute("BEGIN IMMEDIATE")
            plan = db.execute(
                "SELECT * FROM schedules WHERE enabled AND due<=? ORDER BY due LIMIT 1",
                (now.isoformat(),),
            ).fetchone()
            if not plan:
                return
            db.execute(
                "UPDATE schedules SET due=? WHERE id=?",
                (next_due(now, plan["at"], plan["weekday"]), plan["id"]),
            )
            rid = db.execute(
                "INSERT INTO scheduled_runs(schedule,category,started,status) VALUES(?,?,?,'运行中')",
                (plan["id"], plan["category"], now.isoformat()),
            ).lastrowid
        try:
            status, count, total = self.execute(plan, rid)
        except Exception:
            status, count, total = "执行中断", 0, 0
        with self.library.db() as db:
            db.execute(
                "UPDATE scheduled_runs SET status=?,count=?,total=? WHERE id=?",
                (status, count, total, rid),
            )
            notify.enqueue(
                db,
                "选品结果" if status == "已完成" else "任务异常",
                f"定时选品 · {plan['category']} · {status} · 候选 {count} 款 · 预估占用 ¥{total:.2f}",
            )
            db.execute("DELETE FROM scheduled_runs WHERE id<=?", (rid - 100,))

    def execute(self, plan, rid):
        with subprocess.Popen(
            [shutil.which("node"), str(WORKER)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as worker:
            try:
                worker.stdin.write(plan["payload"] + "\n")
                worker.stdin.flush()
                for line in worker.stdout:
                    msg = json.loads(line)
                    path = msg["path"]
                    if path == "finished":
                        return msg["job"]["status"], msg["count"], msg["total"]
                    if path == "checkpoint":
                        with self.library.db() as db:
                            db.execute(
                                "UPDATE scheduled_runs SET checkpoint=? WHERE id=?",
                                (dump(msg["job"]), rid),
                            )
                            row = db.execute(
                                "SELECT enabled FROM schedules WHERE id=?", (plan["id"],)
                            ).fetchone()
                        if self.stop.is_set() or not row or not row[0]:
                            return "已停止", 0, 0
                        continue
                    try:
                        result = {"result": self.dispatch(path, msg["data"])}
                    except ValueError as exc:
                        result = {"error": str(exc)[:250]}
                    except Exception:
                        result = {"error": "调度步骤失败，请检查模型或浏览器"}
                    worker.stdin.write(dump(result) + "\n")
                    worker.stdin.flush()
                raise RuntimeError("任务进程异常退出")
            finally:
                if worker.poll() is None:
                    worker.terminate()
