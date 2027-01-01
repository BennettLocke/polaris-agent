"""Purchase incidents. One scheduler per website, no desktop transport."""
import json
import logging
import os
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS editor36(
        job TEXT PRIMARY KEY, station TEXT, since INTEGER, attempt INTEGER,
        due INTEGER, deadline INTEGER, closed INTEGER DEFAULT 0,
        step INTEGER DEFAULT 0, first_id TEXT, last_id TEXT, retry INTEGER DEFAULT 0,
        kind TEXT DEFAULT '')""")
    try:
        db.execute("ALTER TABLE editor36 ADD COLUMN kind TEXT DEFAULT ''")
    except sqlite3.OperationalError:
        pass
    db.execute("""CREATE TABLE IF NOT EXISTS editor_events36(
        event TEXT PRIMARY KEY, job TEXT, kind TEXT, phase TEXT, at INTEGER)""")
    db.execute("CREATE INDEX IF NOT EXISTS editor_events36_job ON editor_events36(job)")

    db.execute("""CREATE TABLE IF NOT EXISTS feishu_incidents(
        job TEXT PRIMARY KEY, kind TEXT NOT NULL, since INTEGER NOT NULL,
        closed INTEGER DEFAULT 0, step INTEGER DEFAULT 0, first_id TEXT,
        last_id TEXT, retry INTEGER DEFAULT 0)""")
    db.execute("""CREATE INDEX IF NOT EXISTS feishu_open ON feishu_incidents(kind)
                  WHERE closed=0""")
    db.execute("""CREATE TABLE IF NOT EXISTS feishu_attempts(
        source TEXT, job TEXT, since INTEGER, step INTEGER, attempt INTEGER,
        at INTEGER, status TEXT, reason TEXT DEFAULT '',
        PRIMARY KEY(source,job,since,step,attempt))""")


def review_timeout(db, job, now):
    # An existing open editor incident already covers this task.
    db.execute("""INSERT OR IGNORE INTO feishu_incidents(job,kind,since)
        SELECT ?, 'review', ? WHERE NOT EXISTS (
            SELECT 1 FROM editor36 WHERE job=? AND closed=0)""", (job, now, job))


def isolate(db, job, kind, now):
    # One escalation chain per job, even following a preflight editor incident.
    db.execute("UPDATE editor36 SET closed=? WHERE job=? AND closed=0", (now, job))
    db.execute("""INSERT OR IGNORE INTO feishu_incidents(job,kind,since)
                  VALUES(?,?,?)""", (job, kind, now))


def protection(db, drained, now):
    if drained:
        db.execute("""INSERT OR IGNORE INTO feishu_incidents(job,kind,since)
            SELECT ?, 'drained', ? WHERE NOT EXISTS (
                SELECT 1 FROM feishu_incidents WHERE kind='drained' AND closed=0)""",
                   (f"drained-{now}", now))
    else:
        db.execute("UPDATE feishu_incidents SET closed=? WHERE kind='drained' AND closed=0", (now,))


def online(db, now):
    db.execute("UPDATE feishu_incidents SET closed=? WHERE kind='offline' AND closed=0", (now,))


def check_heartbeat(db, now):
    # Independent of ERP scans and any traffic to the console.
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='config'").fetchone():
        return
    row = db.execute("SELECT v FROM config WHERE k='device'").fetchone()
    last = json.loads(row[0]).get("at") if row else None
    if type(last) is int and last > 0 and now - last > 90:
        db.execute("""INSERT OR IGNORE INTO feishu_incidents(job,kind,since)
                      VALUES(?,'offline',?)""", (f"connection-{last}", last))


KINDS = {
    "draft_ocr_mismatch": "草稿核验未通过",
    "send_failed": "发送前检查未通过",
    "editor_busy": "输入框有未发送内容（占用）",
    "wecom_restore_failed": "企微窗口恢复失败（最小化/后台/遮挡）",
    "composer_not_visible": "企微窗口可见但未检测到输入框",
    "editor_clear_failed": "输入框连续清空与切群刷新均失败",
    "ambiguous": "发送后未回读到气泡，结果待核对",
    "suspected": "疑似已人工发送，需核对",
    "history_gap": "聊天历史不足，无法确认是否已发",
}


def task_title(task, level):
    if task.get("kind") == "进货日报":
        return level + " · 进货日报异常待核对"
    if "work_reminder" in task or task.get("kind") == "工作提醒":
        return level + " · 工作提醒异常待核对"
    if "channel_reply" in task or task.get("kind") == "大脑回复":
        return level + " · 北极星问答回复异常待核对"
    return level + " · 进货通知异常待核对"


def close(db, job, now):
    db.execute("UPDATE editor36 SET closed=? WHERE job=? AND closed=0", (now, job))
    db.execute("UPDATE feishu_incidents SET closed=? WHERE job=? AND closed=0", (now, job))


class Rejected(Exception):
    """Only allow known field names and numeric codes into persistent diagnostics."""


class SmsQuotaExhausted(Rejected):
    """Feishu explicitly rejected SMS acceleration without consuming a send."""


def rejection(value, status=None):
    details = []
    error_type = Rejected
    if status is not None:
        details.append(f"http={status}")
    if isinstance(value, dict):
        code = value.get("code")
        if type(code) is int and 0 <= code <= 999999999:
            details.append(f"code={code}")
            if code == 230024:
                error_type = SmsQuotaExhausted
        error = value.get("error")
        fields = error.get("field_violations") if isinstance(error, dict) else None
        if isinstance(fields, list):
            for item in fields:
                field = item.get("field") if isinstance(item, dict) else None
                if field in ("user_id_list", "user_id_type", "message_id", "receive_id", "receive_id_type"):
                    details.append(f"field={field}")
        if isinstance(value.get("data"), dict) and value["data"].get("invalid_user_id_list"):
            details.append("invalid_user_id_list")
    return error_type(" ".join(details) or "invalid_response")


class Feishu:
    def __init__(self, env):
        self.env = env
        self.receiver = env.get("FEISHU_ALERT_RECEIVE_ID")
        self.kind = env.get("FEISHU_ALERT_RECEIVE_ID_TYPE") or "open_id"
        if self.kind not in ("open_id", "user_id", "union_id"):
            raise ValueError("个人收件人类型无效")
        self.url = env["FEISHU_ALERT_SITE_URL"]
        if not self.url.startswith("https://"):
            raise ValueError("处理链接需要 HTTPS")
        self.expires = 0

    def call(self, path, data, auth=True, method="POST"):
        headers = {"Content-Type": "application/json; charset=utf-8"}
        if auth:
            headers["Authorization"] = "Bearer " + self.token
        req = Request("https://open.feishu.cn/open-apis/" + path,
                      json.dumps(data).encode(), headers, method=method)
        try:
            with urlopen(req, timeout=5) as response:
                value = json.load(response)
        except HTTPError as exc:
            with exc:
                try:
                    body = json.loads(exc.read(16384))
                except (ValueError, OSError):
                    body = {}
            raise rejection(body, exc.code) from None
        if (type(value.get("code")) is not int or value["code"] != 0
                or (value.get("data") or {}).get("invalid_user_id_list")):
            raise rejection(value)
        return value

    def prepare(self):
        if time.monotonic() >= self.expires:
            v = self.call("auth/v3/tenant_access_token/internal", {
                "app_id": self.env["FEISHU_ALERT_APP_ID"],
                "app_secret": self.env["FEISHU_ALERT_APP_SECRET"]}, False)
            self.token = v["tenant_access_token"]
            self.expires = time.monotonic() + max(0, int(v["expire"]) - 120)
        if not self.receiver:
            self.kind = "open_id"
            rows = self.call("contact/v3/users/batch_get_id?user_id_type=open_id",
                             {"mobiles": [self.env["FEISHU_ALERT_MOBILE"]]})["data"]["user_list"]
            if len(rows) != 1 or not rows[0].get("user_id"):
                raise ValueError("无法唯一确定收件人")
            self.receiver = rows[0]["user_id"]

    def card(self, key, level, summary, *, title=None):
        card = {"header": {"template": "red", "title": {"tag": "plain_text",
                "content": title or (level + " · 进货通知异常待核对")}},
                "elements": [{"tag": "div", "text": {"tag": "plain_text", "content": summary}},
                             {"tag": "action", "actions": [{"tag": "button", "type": "primary",
                              "text": {"tag": "plain_text", "content": "打开网站处理"}, "url": self.url}]}]}
        data = self.call("im/v1/messages?" + urlencode({"receive_id_type": self.kind}),
                         {"receive_id": self.receiver, "msg_type": "interactive",
                          "content": json.dumps(card, ensure_ascii=False), "uuid": key})
        mid = data["data"]["message_id"]
        if not mid:
            raise ValueError("缺少消息编号")
        return mid

    def sms(self, mid):
        self.urgent(mid, "urgent_sms")

    def urgent(self, mid, operation):
        self.call(f"im/v1/messages/{mid}/{operation}?" + urlencode({"user_id_type": self.kind}),
                  {"user_id_list": [self.receiver]}, method="PATCH")


def message(db, row, level, now):
    key = row["job"]
    minutes = (now - row["since"]) // 60
    if row["source"] == "feishu_incidents":
        if row["kind"] == "drained":
            return level + " · B 工位保护停机", "请检查企微登录、桌面和待核账本，核对发送结果后手动恢复。"
        if row["kind"] == "offline":
            return level + " · B 工位离线", f"B 工位心跳已中断 {minutes} 分钟，请检查北极星客户端。"
        task = json.loads(row["data"])
        if row["kind"] in ("lookup", "delivery"):
            reason = db.execute("SELECT reason FROM jobs WHERE id=?", (key,)).fetchone()[0]
            group = (task.get("work_reminder") or task.get("center31") or {}).get("group", task["room"])
            return task_title(task, level), (
                f"群：{group} / {task.get('ref', '')}\n故障：{reason}\n请核对原群和通知记录，切勿重复发送。")
        return level + " · 发送超时待核对", (
            f"任务：{task.get('kind', '通知')} / {task.get('ref', '')}\n单据：{row['ord']}\n"
            f"等待核对 {minutes} 分钟，请先确认是否已发送，避免重复发送。")
    task = json.loads(row["data"])
    group = task.get("supplier", {}).get("group") or task.get("work_reminder", {}).get("group") or task["room"]
    last = db.execute("""SELECT kind FROM editor_events36 WHERE job=? AND kind<>'healed'
        ORDER BY at DESC,rowid DESC LIMIT 1""", (key,)).fetchone()
    kind = (last["kind"] if last else "") or row["kind"]
    fault = KINDS.get(kind, "输入框占用或发送受阻")
    is_work = "work_reminder" in task or task.get("kind") == "工作提醒"
    task_label = "工作提醒" if is_work else "进货通知"
    title = task_title(task, level)
    summary = (f"任务：{task_label}\n故障：{fault}\n站点：{row['station']}\n群：{group}\n"
               f"单据：{row['ord']} / {task.get('ref', '')}\n"
               f"持续：{(now-row['since'])//60} 分钟\n请打开网站核对，处理后点「已处理」或「已人工发送」停止提醒。")
    return title, summary


# At most three calls per operation. A negative retry marks a suspended step.
BACKOFF = (60, 180)


def claim(db, now):
    with db:
        db.execute("BEGIN IMMEDIATE")
        check_heartbeat(db, now)
        row = db.execute("""
            SELECT * FROM (
                SELECT 'editor36' source,e.job,e.station,e.since,e.kind,e.step,
                       e.first_id,e.last_id,e.retry,j.data,j.ord
                FROM editor36 e JOIN jobs j ON j.id=e.job
                WHERE e.closed=0 AND j.state IN ('queued','review','reserved','submitted')
                UNION ALL
                SELECT 'feishu_incidents',f.job,'B',f.since,f.kind,f.step,
                       f.first_id,f.last_id,f.retry,j.data,j.ord
                FROM feishu_incidents f LEFT JOIN jobs j ON j.id=f.job
                WHERE f.closed=0 AND (f.kind IN ('offline','drained') OR j.state IN ('review','lookup_failed'))
            ) WHERE step<4 AND retry BETWEEN 0 AND ?
              AND since+CASE WHEN step=0 AND kind IN ('delivery','lookup','drained') THEN 0
                         WHEN step=0 THEN 300 WHEN step=1 THEN 900 ELSE 1800 END<=?
            ORDER BY since,step,job LIMIT 1""", (now, now)).fetchone()
        if not row:
            return None
        identity = tuple(row[k] for k in ("source", "job", "since", "step"))
        source, job, _, step = identity
        prior = db.execute("""SELECT attempt,status FROM feishu_attempts
            WHERE source=? AND job=? AND since=? AND step=? ORDER BY attempt DESC LIMIT 1""",
                           identity).fetchone()
        attempt = prior["attempt"] + 1 if prior else 1
        if prior and prior["status"] == "sending":
            # A crash after PATCH could mean acceptance. Never replay an unacknowledged SMS.
            db.execute("""UPDATE feishu_attempts SET status='unknown',reason='lease_expired'
                WHERE source=? AND job=? AND since=? AND step=? AND attempt=?""",
                       (*identity, prior["attempt"]))
            if step in (1, 3) or attempt > len(BACKOFF) + 1:
                db.execute(f"UPDATE {source} SET retry=-1 WHERE job=?", (job,))
                logger.error("飞书告警受理结果未知 step=%d", step)
                return None
        db.execute(f"UPDATE {source} SET retry=? WHERE job=?", (now + 60, job))
        db.execute("""INSERT INTO feishu_attempts(source,job,since,step,attempt,at,status)
                      VALUES(?,?,?,?,?,?,'sending')""", (*identity, attempt, now))
        return row, (*identity, attempt)


def tick(db, client, now):
    # Network I/O never holds the order write lock.
    work = claim(db, now)
    if not work:
        return False
    row, identity = work
    source, job, since, step, attempt = identity
    status, reason, mid = "accepted", "", None
    operation = "prepare"
    try:
        client.prepare()
        active = db.execute(f"""SELECT 1 FROM {source}
            WHERE job=? AND since=? AND closed=0 AND step=?""", (job, since, step)).fetchone()
        if not active:
            status = "cancelled"
        elif step in (0, 2):
            operation = "card"
            level = "L1" if step == 0 else "L3"
            title, summary = message(db, row, level, now)
            uid = uuid.uuid5(uuid.NAMESPACE_URL, f"{row['station']}/{job}/{since}/{step}")
            mid = client.card(str(uid), level, summary, title=title)
        else:
            operation = "urgent_sms"
            target = row["first_id"] if step == 1 else row["last_id"]
            try:
                client.sms(target)
            except SmsQuotaExhausted:
                operation = "urgent_app"
                client.urgent(target, operation)
                reason = "urgent_sms code=230024 urgent_app"
    except Exception as exc:  # noqa: BLE001 - isolate each incident without logging response bodies
        # PATCH has no idempotency key. A dropped response is not a known rejection.
        status = "unknown" if operation in ("urgent_sms", "urgent_app") and not isinstance(exc, (Rejected, HTTPError)) else "failed"
        detail = str(exc) if isinstance(exc, Rejected) else type(exc).__name__
        reason = f"{operation} {detail}"
        logger.error("飞书告警失败 source=%s step=%d attempt=%d %s", source, step, attempt, reason)
    with db:
        if not db.execute("""UPDATE feishu_attempts SET status=?,reason=?
                WHERE source=? AND job=? AND since=? AND step=? AND attempt=? AND status='sending'""",
                          (status, reason, *identity)).rowcount:
            return True
        where = "WHERE job=? AND since=? AND step=? AND closed=0"
        if status == "accepted":
            column = "first_id" if step == 0 else "last_id"
            db.execute(f"""UPDATE {source} SET {column}=COALESCE(?,{column}),step=step+1,retry=0
                           {where}""", (mid, job, since, step))
        elif status in ("failed", "unknown"):
            retry = -1
            if status == "failed" and attempt <= len(BACKOFF):
                retry = now + BACKOFF[attempt - 1]
            db.execute(f"UPDATE {source} SET retry=? {where}", (retry, job, since, step))
    return True


def start():
    if os.getenv("FEISHU_ALERT_ENABLED") != "1":
        return

    def loop():
        path = Path(os.getenv("STATE_DIRECTORY", "/var/lib/polaris-knowledge")) / "purchase.sqlite3"
        client = None
        while True:
            try:
                client = client or Feishu(os.environ)
                db = sqlite3.connect(path)
                try:
                    db.row_factory = sqlite3.Row
                    with db:
                        init(db)
                    if tick(db, client, int(time.time())):
                        continue
                finally:
                    db.close()
            except Exception as exc:  # noqa: BLE001 - keep the scheduler alive
                logger.error("告警调度异常 %s", type(exc).__name__)
            time.sleep(10)

    threading.Thread(target=loop, daemon=True, name="feishu-alert").start()


if __name__ == "__main__":
    import sys
    if sys.argv[1:] != ["--test-card"] or os.getenv("FEISHU_ALERT_ENABLED") != "1":
        sys.exit("请显式启用并指定 --test-card")
    api = Feishu(os.environ)
    api.prepare()
    api.card(str(uuid.uuid4()), "联调", "单条测试卡片，不触发短信加急")
    print("测试卡片已受理")
