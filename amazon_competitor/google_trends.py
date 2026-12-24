"""Google Trends Explore: use the public CSV export, with a manual upload fallback."""

import csv
import io
import re
import tempfile
from datetime import date
from pathlib import Path
from socket import socket
from time import sleep
from urllib.parse import urlencode, urlsplit


def parse_csv(text):
    if not isinstance(text, str) or not 0 < len(text) <= 1000000:
        raise ValueError("请使用 1 MB 内的 Google Trends 时间序列 CSV")
    label = None
    points = {}
    for row in csv.reader(io.StringIO(text.lstrip("\ufeff"))):
        if not row:
            continue
        if row[0].strip().lower() in (
            "day",
            "week",
            "month",
            "date",
            "日期",
            "时间",
            "日",
            "周",
            "月",
            "星期",
            "月份",
            "天",
        ):
            if len(row) != 2:
                raise ValueError("请选择单一关键词的热度随时间变化 CSV")
            label = row[1].strip()[:250]
        elif label and len(row) == 2:
            stamp, value = map(str.strip, row)
            if not re.fullmatch(r"\d{4}-\d{2}(?:-\d{2})?", stamp):
                continue
            try:
                date.fromisoformat(stamp + "-01" if len(stamp) == 7 else stamp)
            except ValueError:
                continue
            if value == "<1":
                points[stamp] = 0.5
            elif value.isdigit() and len(value) <= 3 and int(value) <= 100:
                points[stamp] = int(value)
    if len(points) < 2:
        raise ValueError("未识别时间序列，请在 Google Trends 导出单个词的热度 CSV")
    return dict(label=label, points=sorted(points.items()))


def explore(service, data):
    if "csv" in data:
        return parse_csv(data["csv"])
    term = data.get("query")
    window = data.get("window")
    if (
        not isinstance(term, str)
        or not 1 <= len(term.strip()) <= 120
        or window not in ("today 3-m", "today 12-m", "today 5-y")
    ):
        raise ValueError("请输入关键词并选择时间范围")
    from .scraping.collection import ChromiumOptions, ChromiumPage, default_chrome_path

    if not service.collection_lock.acquire(False):
        raise ValueError("已有采集任务，请稍后重试")
    try:
        service.workspace.set_progress("research", "Google Trends · 读取公开搜索热度")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
            with socket() as port:
                port.bind(("127.0.0.1", 0))
                options = ChromiumOptions(read_file=False).set_local_port(port.getsockname()[1])
            options.set_browser_path(str(service.browser_path or default_chrome_path()))
            options.set_user_data_path(str(service.workspace.path.parent / ".channel-trends_data"))
            options.set_argument("--start-minimized")
            page = ChromiumPage(options)
            try:
                page.set.download_path(directory)
                url = "https://trends.google.com/trends/explore?" + urlencode(
                    dict(geo="US", date=window, q=term, hl="en-US")
                )
                page.get(url, timeout=35, retry=0)
                for _ in range(25):
                    sleep(1)
                    if urlsplit(page.url).hostname != "trends.google.com":
                        break
                    clicked = page.run_js("""const b=[...document.querySelectorAll('button')].find(el=>
                    el.getClientRects().length && /download/i.test([el.title,el.getAttribute('aria-label'),el.innerText,el.className].join(' ')));
                    if(b){b.click();return true} return false;""")
                    if clicked:
                        for _ in range(20):
                            sleep(0.5)
                            files = list(Path(directory).glob("*.csv"))
                            if files and files[0].stat().st_size <= 1000000:
                                return parse_csv(files[0].read_text(encoding="utf-8-sig"))
                        break
                raise ValueError("Google Trends 未提供 CSV，请检查访问限制或手动导入")
            finally:
                page.quit()
    except Exception as exc:
        raise ValueError("未取得 Google Trends 热度，请打开原页核查并导入 CSV") from exc
    finally:
        service.workspace.set_progress("research")
        service.collection_lock.release()
