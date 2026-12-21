"""Read the public US parcel calculator. Never create a shipping order."""
import json
import math
import re

import requests

from .library import now

PAGE = "https://www.aioexpress.com/calculate"
URL = "https://www.aioexpress.com/index.php?app=freight&mod=Index&act=delivery&callback=quote"


def parse_rates(text):
    match = re.fullmatch(r"\s*quote\((.*)\);?\s*", text, re.S)
    rows = json.loads(match[1] if match else text)
    if isinstance(rows, dict):
        rows = rows.values()
    rates = []
    for row in rows:
        if not isinstance(row, dict) or str(row.get("info")).lower() != "success":
            continue
        try:
            cost, kg = float(row["sum"]), float(row["weight"])
        except (KeyError, ValueError, TypeError):
            continue
        if not (0 < cost < math.inf and 0 < kg < math.inf and row.get("express")):
            continue
        rates.append(dict(name=str(row["express"]), yuan=cost, kg=kg, days=str(row.get("cdate") or "")))
    return sorted(rates, key=lambda r:r["yuan"])


def freight(data):
    params = dict(aid=1, bi=1)
    for k in ("weight", "l", "w", "h"):
        v = data.get(k)
        if type(v) not in (int,float) or not 0.1 <= v <= (9999.9 if k=="weight" else 999.9) or round(v,1)!=v:
            raise ValueError("请填写每箱毛重和外箱长宽高，最小 0.1，最多一位小数")
        params[k] = v
    try:
        res = requests.post(URL, data=params, headers={"Referer":PAGE}, timeout=(5,15), allow_redirects=False)
        res.raise_for_status()
        rates = parse_rates(res.content.decode("utf8"))
    except (requests.RequestException, ValueError, TypeError) as exc:
        raise ValueError("AIO 物流暂时无法返回报价，请稍后重试") from exc
    if not rates:
        raise ValueError("当前箱规暂无可用美国渠道，请核实单箱重量和尺寸")
    return dict(rates=rates, at=now(), url=PAGE)

