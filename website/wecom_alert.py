"""Purchase exceptions only. Business writes and outbox inserts share one transaction."""
import hashlib
import http.client
import json
import logging
import os
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

DEFAULT_URL = "http://127.0.0.1:8080/api/internal/wecom/push-group"
BACKOFF = (30, 90, 180)
LOG = logging.getLogger(__name__)
TZ = timezone(timedelta(hours=8))


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS wecom_alert_outbox(
        event_id TEXT PRIMARY KEY, payload TEXT NOT NULL, created INTEGER NOT NULL,
        state TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0,
        due INTEGER NOT NULL, last_error TEXT NOT NULL DEFAULT '')""")
    db.execute("""CREATE INDEX IF NOT EXISTS wecom_alert_due ON wecom_alert_outbox(due)
                  WHERE state='pending'""")


def enqueue(db, key, title, reason, data, now):
    # The ERP deduplicates this same ID if we crash between HTTP 200 and the local commit.
    event_id = "polaris.purchase." + hashlib.sha256(key.encode()).hexdigest()
    target = data.get("group") or data.get("vendor") or "未绑定"
    ref = data.get("doc") or data.get("ref") or data.get("id") or "未知"
    stamp = datetime.fromtimestamp(now, TZ).strftime("%Y-%m-%d %H:%M:%S")
    payload = dict(event_id=event_id, title=title, lines=[
        f"目标群/厂家：{target}", f"原因：{reason}", f"单号/时间：{ref} / {stamp}",
    ], url="https://ai.513sjbz.com/admin/polaris")
    db.execute("""INSERT INTO wecom_alert_outbox(event_id,payload,created,due)
                  VALUES(?,?,?,?) ON CONFLICT(event_id) DO NOTHING""",
               (event_id, json.dumps(payload, ensure_ascii=False), now, now))


def post(url, token, payload):
    dest = urlsplit(url)
    if dest.scheme not in ("http", "https") or not dest.hostname:
        raise ValueError("invalid push endpoint")
    connection = http.client.HTTPSConnection if dest.scheme == "https" else http.client.HTTPConnection
    client = connection(dest.hostname, dest.port, timeout=5)
    try:
        path = dest.path or "/"
        if dest.query:
            path += "?" + dest.query
        client.request("POST", path, payload.encode(), {
            "Authorization": "Bearer " + token, "Content-Type": "application/json",
        })
        return client.getresponse().status
    finally:
        client.close()


def tick(db, url, token):
    # Single consumer. Exhaust the SELECT before network I/O to release the read lock.
    rows = db.execute("""SELECT event_id,payload,attempts FROM wecom_alert_outbox
                         WHERE state='pending' AND due<=? ORDER BY due,rowid LIMIT 1""",
                      (int(time.time()),)).fetchall()
    if not rows:
        return False
    event_id, payload, attempts = rows[0]
    try:
        status = post(url, token, payload)
    except (OSError, http.client.HTTPException):
        status = "connection"
    except ValueError:
        status = "configuration"
    now = int(time.time())
    state, due = "dead", now
    if status == 200:
        state = "sent"
    elif status in (503, 504, "connection") and attempts < len(BACKOFF):
        state, due = "pending", now + BACKOFF[attempts]
    if state == "dead":
        LOG.error("WeCom purchase dead letter event=%s status=%s", event_id, status)
    with db:
        db.execute("""UPDATE wecom_alert_outbox SET state=?,attempts=attempts+1,due=?,last_error=?
                      WHERE event_id=?""",
                   (state, due, "" if state == "sent" else str(status), event_id))
    return True


def start(path):
    token = os.getenv("POLARIS_ERP_WECOM_PUSH_TOKEN", "").strip()
    if not token:
        LOG.warning("WeCom purchase push token missing, delivery suspended")
        return
    url = os.getenv("POLARIS_ERP_WECOM_PUSH_URL") or DEFAULT_URL

    def work():
        while True:
            try:
                with closing(sqlite3.connect(path)) as db:
                    with db:
                        init(db)
                    while True:
                        if not tick(db, url, token):
                            time.sleep(2)
            except Exception as exc:
                LOG.error("WeCom purchase worker error=%s", type(exc).__name__)
                time.sleep(5)

    threading.Thread(target=work, name="purchase-wecom", daemon=True).start()
