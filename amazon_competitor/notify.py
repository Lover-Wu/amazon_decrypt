"""Opt-in notification outbox. Credentials never cross the workbench API."""

import base64
from datetime import timedelta
from email.message import EmailMessage
import hashlib
import hmac
import os
import re
import smtplib
import ssl
import time

from dotenv import dotenv_values
import requests

from .model.client import ENV_FILE
from .monitor import clock

CHANNELS = ("企业微信", "飞书", "邮件")
TOPICS = ("竞品变化", "每日简报", "选品结果", "任务异常", "货源变化")


def settings():
    return {**dotenv_values(ENV_FILE), **os.environ}


def configured(env):
    return {
        "企业微信": bool(env.get("PINYAN_WECOM_URL")),
        "飞书": bool(env.get("PINYAN_FEISHU_URL")),
        "邮件": all(env.get("PINYAN_SMTP_" + k) for k in ("HOST", "USER", "PASSWORD", "TO")),
    }


def deliver(channel, message, env):
    if channel not in CHANNELS or not configured(env)[channel]:
        raise ValueError("渠道未配置")
    if channel == "邮件":
        host, user, password, to = [env["PINYAN_SMTP_" + k] for k in ("HOST", "USER", "PASSWORD", "TO")]
        port = int(env.get("PINYAN_SMTP_PORT") or 465)
        mail = EmailMessage()
        mail["From"], mail["To"], mail["Subject"] = user, to, "品研 Pro · 自动提醒"
        mail.set_content(message)
        ctx = ssl.create_default_context()
        if port == 465:
            client = smtplib.SMTP_SSL(host, port, timeout=12, context=ctx)
        else:
            client = smtplib.SMTP(host, port, timeout=12)
        with client:
            if port != 465:
                client.starttls(context=ctx)
            client.login(user, password)
            if client.send_message(mail):
                raise ValueError("部分收件人被拒收")
        return
    content = message.encode()[:1800].decode(errors="ignore")
    if channel == "企业微信":
        url = env["PINYAN_WECOM_URL"]
        if not re.fullmatch(
            r"https://qyapi\.weixin\.qq\.com/cgi-bin/webhook/send\?key=[a-zA-Z0-9_-]+", url
        ):
            raise ValueError("企业微信地址格式错误")
        payload = {"msgtype": "text", "text": {"content": content}}
    else:
        url = env["PINYAN_FEISHU_URL"]
        if not re.fullmatch(r"https://open\.feishu\.cn/open-apis/bot/v2/hook/[a-zA-Z0-9_-]+", url):
            raise ValueError("飞书地址格式错误")
        payload = {"msg_type": "text", "content": {"text": content}}
        secret = env.get("PINYAN_FEISHU_SECRET")
        if secret:
            ts = str(int(time.time()))
            key = (ts + "\n" + secret).encode()
            payload.update(
                timestamp=ts, sign=base64.b64encode(hmac.new(key, b"", hashlib.sha256).digest()).decode()
            )
    r = requests.post(url, json=payload, timeout=12, allow_redirects=False)
    if r.status_code != 200:
        raise ValueError("机器人请求失败")
    result = r.json()
    code = (
        result.get("errcode") if channel == "企业微信" else result.get("code", result.get("StatusCode"))
    )
    if code != 0:
        raise ValueError("机器人拒收")


def initialize(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS routes(channel TEXT, topic TEXT, PRIMARY KEY(channel,topic));
    CREATE TABLE IF NOT EXISTS outbox(id INTEGER PRIMARY KEY, channel TEXT,topic TEXT,body TEXT,
        state TEXT DEFAULT '待发送', attempts INTEGER DEFAULT 0,due TEXT DEFAULT '',created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TRIGGER IF NOT EXISTS supply_change BEFORE INSERT ON offer_reviews
    WHEN NEW.id NOT GLOB '*[^0-9]*' AND EXISTS(SELECT 1 FROM routes WHERE topic='货源变化')
    BEGIN
      INSERT INTO outbox(channel,topic,body)
      SELECT channel,topic,'1688 · '||NEW.id||' · '||json_extract(n.value,'$.name')||
        CASE WHEN json_extract(n.value,'$.stock')=0 THEN ' 缺货' ELSE ' 报价上涨' END
      FROM routes,offer_reviews prior,json_each(prior.payload,'$.skus') oldsku,json_each(NEW.payload,'$.skus') n
      WHERE prior.id=NEW.id AND topic='货源变化'
      AND json_extract(n.value,'$.name')=json_extract(oldsku.value,'$.name')
      AND json_extract(n.value,'$.dimension')=json_extract(oldsku.value,'$.dimension')
      AND ((json_extract(n.value,'$.stock')=0 AND json_extract(oldsku.value,'$.stock')>0)
        OR json_extract(n.value,'$.yuan')>json_extract(oldsku.value,'$.yuan'));
    END;
    CREATE TRIGGER IF NOT EXISTS send_alert AFTER INSERT ON alerts BEGIN
      INSERT INTO outbox(channel,topic,body) SELECT channel,topic,NEW.asin||' · '||NEW.region||' · '||NEW.kind||' · '||NEW.detail
      FROM routes WHERE topic='竞品变化';
    END;
    CREATE TRIGGER IF NOT EXISTS send_brief AFTER INSERT ON briefs BEGIN
      INSERT INTO outbox(channel,topic,body) SELECT channel,topic,NEW.day||' · '||substr(NEW.summary,1,1000)
      FROM routes WHERE topic='每日简报';
    END;
    """)
    db.execute("UPDATE outbox SET state='结果未知' WHERE state='发送中'")


def enqueue(db, topic, body):
    db.execute(
        "INSERT INTO outbox(channel,topic,body) SELECT channel,topic,? FROM routes WHERE topic=?",
        (body[:1200], topic),
    )


def configure(db, routes):
    if not isinstance(routes, list) or any(
        not isinstance(pair, list) or len(pair) != 2 or pair[0] not in CHANNELS or pair[1] not in TOPICS
        for pair in routes
    ):
        raise ValueError("渠道或事件无效")
    ready = configured(settings())
    if any(not ready[c] for c, _ in routes):
        raise ValueError("请先填写 config/.env 对应渠道配置")
    db.execute("DELETE FROM routes")
    db.executemany("INSERT OR IGNORE INTO routes VALUES(?,?)", routes)
    db.execute("""UPDATE outbox SET state='已取消' WHERE state='待发送'
               AND NOT EXISTS(SELECT 1 FROM routes WHERE channel=outbox.channel AND topic=outbox.topic)""")


def flush(library):
    with library.db() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT * FROM outbox WHERE state='待发送' AND due<=? ORDER BY id LIMIT 1",
            (clock().isoformat(),),
        ).fetchone()
        if not row:
            return
        db.execute("UPDATE outbox SET state='发送中' WHERE id=?", (row["id"],))
    n = row["attempts"] + 1
    try:
        deliver(row["channel"], "品研 Pro · " + row["topic"] + "\n" + row["body"], settings())
        state = "已发送"
    except Exception:
        state = "待发送" if n < 3 else "发送失败"
    with library.db() as db:
        db.execute(
            "UPDATE outbox SET state=?,attempts=?,due=? WHERE id=?",
            (state, n, (clock() + timedelta(minutes=n)).isoformat(), row["id"]),
        )
        db.execute(
            "DELETE FROM outbox WHERE id<(SELECT max(id)-1000 FROM outbox) AND state NOT IN ('待发送','发送中')"
        )
