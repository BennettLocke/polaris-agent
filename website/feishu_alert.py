"""Purchase incidents. One scheduler per website, no desktop transport."""
import json
import logging
import os
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen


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
    if "work_reminder" in task or task.get("kind") == "工作提醒":
        return level + " · 工作提醒异常待核对"
    if "channel_reply" in task or task.get("kind") == "大脑回复":
        return level + " · 北极星问答回复异常待核对"
    return level + " · 进货通知异常待核对"


def close(db, job, now):
    db.execute("UPDATE editor36 SET closed=? WHERE job=? AND closed=0", (now, job))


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
        headers = {"Content-Type": "application/json"}
        if auth:
            headers["Authorization"] = "Bearer " + self.token
        req = Request("https://open.feishu.cn/open-apis/" + path,
                      json.dumps(data).encode(), headers, method=method)
        with urlopen(req, timeout=5) as response:
            value = json.load(response)
        if value.get("code") != 0 or (value.get("data") or {}).get("invalid_user_id_list"):
            raise ValueError("飞书拒绝请求")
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
        self.call("im/v1/messages/" + mid + "/urgent_sms?" + urlencode({"user_id_type": self.kind}),
                  {"user_id_list": [self.receiver]}, method="PATCH")


def tick(db, client, now):
    # Claim one operation. Network I/O never holds the order write lock.
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("""SELECT e.*,j.data,j.ord FROM editor36 e JOIN jobs j ON j.id=e.job
            WHERE closed=0 AND step<4 AND retry<=? AND j.state IN ('queued','review','reserved','submitted')
            AND since+CASE step WHEN 0 THEN 300 WHEN 1 THEN 900 ELSE 1800 END<=?
            ORDER BY since,step LIMIT 1""", (now, now)).fetchone()
        if not row:
            return False
        key, step = row["job"], row["step"]
        db.execute("UPDATE editor36 SET retry=? WHERE job=?", (now + 60, key))
    client.prepare()
    if not db.execute("SELECT 1 FROM editor36 WHERE job=? AND closed=0 AND step=?", (key, step)).fetchone():
        return True
    if step in (0, 2):
        task = json.loads(row["data"])
        group = task.get("supplier", {}).get("group") or task.get("work_reminder", {}).get("group") or task["room"]
        last = db.execute("""SELECT kind FROM editor_events36 WHERE job=? AND kind<>'healed'
            ORDER BY at DESC,rowid DESC LIMIT 1""", (key,)).fetchone()
        kind = (last["kind"] if last else "") or (row["kind"] if "kind" in row.keys() else "")
        fault = KINDS.get(kind, "输入框占用或发送受阻")
        is_work = "work_reminder" in task or task.get("kind") == "工作提醒"
        task_label = "工作提醒" if is_work else "进货通知"
        level = "L1" if step == 0 else "L3"
        title = task_title(task, level)
        summary = (f"任务：{task_label}\n故障：{fault}\n站点：{row['station']}\n群：{group}\n"
                   f"单据：{row['ord']} / {task.get('ref', '')}\n"
                   f"持续：{(now-row['since'])//60} 分钟\n请打开网站核对，处理后点「已处理」或「已人工发送」停止提醒。")
        uid = uuid.uuid5(uuid.NAMESPACE_URL, f"{row['station']}/{key}/{row['since']}/{step}")
        mid = client.card(str(uid), level, summary, title=title)
        column = "first_id" if step == 0 else "last_id"
        with db:
            db.execute(f"UPDATE editor36 SET {column}=?,step=step+1,retry=0 WHERE job=? AND step=?",
                       (mid, key, step))
    else:
        # No idempotency key on urgent_sms. Persist the attempt before dispatch.
        with db:
            if not db.execute("""UPDATE editor36 SET step=step+1,retry=0
                    WHERE job=? AND step=? AND closed=0""", (key, step)).rowcount:
                return True
        client.sms(row["first_id"] if step == 1 else row["last_id"])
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
            except Exception as exc:
                logging.error("告警调度异常 %s", type(exc).__name__)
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
