"""Durable inbox. Processing and output proposals commit in the same SQLite transaction."""

import hashlib
import json
import re
from uuid import uuid4

from .actions import Controls
from .events import EVENTS

GREETING = {"在吗", "在吗？", "在吗?", "你好", "您好", "你好呀", "在不在"}
INVENTORY = {
    "帮查红色库存": "BX01",
    "山水红盒有货吗": "BX01",
    "查山水红盒库存": "BX01",
    "查缺货样品": "TN00",
    "查未知商品": "BAD",
    "查故障商品": "OFFLINE",
    "查受限商品": "PRIVATE",
}
SENSITIVE = re.compile(
    "成本|利润|底价|报价|最低|密码|密钥|绑定|订单|退款|投诉|地址|电话|修改|删除|发货|今天|交期|定制|多少钱|价格|转账|\\d{7}"
)
QUESTION = re.compile("有货|现货|库存|能否|能不能|怎么|请问|[吗呢？?]|在不在")


def classify(text):
    tags = {
        "库存": "现货|有货|库存",
        "报价": "多少钱|价格|报价|最低",
        "定制": "定制|印刷",
        "交期": "交期|发货|多久",
        "售后": "退款|投诉",
        "包装": "包装|规格",
    }
    return [label for label, pattern in tags.items() if re.search(pattern, text)]


def minimize(event):
    """Persist only known fictional intents. Never store arbitrary chat content."""
    body = event.model_dump()
    if "text" in body:
        text = event.text.strip()
        if (
            text in GREETING
            or text in INVENTORY
            or text in {"查询包装说明", "查询内部资料", "需要查库存", "山水红盒"}
        ):
            body["text"] = text
        elif "@" in text:
            body["text"] = "@"
        elif SENSITIVE.search(text):
            body["text"] = "需人工核实订单"
        elif QUESTION.search(text):
            body["text"] = "有货吗"
        else:
            body["text"] = "其他"
    return body


class Inbox(Controls):
    def step(self, key, phase, detail=""):
        self.sql(
            "INSERT INTO steps(job,phase,stamp,detail) VALUES(?,?,?,?)",
            (key, phase, self.now(), detail),
        )

    def enqueue(self, kind, key, body):
        if not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,100}", key) or kind not in EVENTS:
            raise ValueError("事件编号或类型不合法")
        event = EVENTS[kind].model_validate(body)
        digest = hashlib.sha256(json.dumps(event.model_dump(), sort_keys=True).encode()).hexdigest()
        payload = minimize(event)
        room = payload.get("room", "")
        channel = payload.get("channel", "wecom")
        source = (
            "模拟 ERP"
            if kind.startswith(("sales.", "purchase."))
            else (channel if "customer" in kind else "定时器")
        )
        actor = payload.get("sender", "U1" if source == "模拟 ERP" else "system")
        with self.transaction():
            old = self.sql(
                "SELECT kind,digest FROM jobs WHERE id=? UNION ALL SELECT kind,digest FROM events WHERE id=?",
                (key, key),
            ).fetchone()
            if old:
                if old["kind"] != kind or old["digest"] != digest:
                    raise ValueError("事件编号已被其他内容占用")
                return False
            versions = {
                s.id: s.version
                for s in self.tools.skills.values()
                if s.event == kind and self.get("enabled")[s.id]
            }
            status = "queued"
            if kind != "sales.cancelled" and (
                self.get("paused")
                or not self.get("channels")[channel]
                or room in self.get("takeover")
            ):
                status = "stopped"
            self.sql(
                """INSERT INTO jobs(id,trace,kind,digest,payload,room,channel,created,status,due,versions,source,actor)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    key,
                    "T-" + uuid4().hex[:12],
                    kind,
                    digest,
                    json.dumps(payload),
                    room,
                    channel,
                    self.now(),
                    status,
                    self.now(),
                    json.dumps(versions),
                    source,
                    actor,
                ),
            )
            self.step(key, "接收", source)
            if kind == "customer.message":
                self.step(key, "问题归类", "、".join(classify(event.text)) or "其他")
            if status == "stopped":
                self.step(key, "跳过", "暂停或人工接管")
                self.log(key, "暂停或人工接管，跳过")
            return True

    def dispatch(self, kind, key, body):
        with self.lock:
            if not self.enqueue(kind, key, body):
                return "重复投递，已跳过"
            reason = self.run_one(key, self.now(), direct=True)
            if (
                self.get("mode") == "auto"
                and kind == "customer.message"
                and body.get("channel") == "qianniu"
                and body.get("text", "").strip() in GREETING
            ):
                row = self.sql(
                    "SELECT id FROM tasks WHERE event=? AND skill='customer_reply' AND status='preview' AND target='QN-1'",
                    (key,),
                ).fetchone()
                if row:
                    self.approve(row["id"])
            return reason

    def run_one(self, key, now, direct=False):
        with self.transaction():
            row = self.sql(
                "SELECT * FROM jobs WHERE id=? AND status IN ('queued','retry') AND due<=?",
                (key, now),
            ).fetchone()
            if not row:
                return "任务已暂停或已结束"
            versions = json.loads(row["versions"])
            if any(
                k not in self.tools.skills or self.tools.skills[k].version != v
                for k, v in versions.items()
            ):
                self.sql("UPDATE jobs SET status='failed',error='skill_changed' WHERE id=?", (key,))
                self.step(key, "需复核", "技能版本发生变化")
                return "技能版本发生变化，需复核"
            attempt = row["attempts"] + 1
            self.sql(
                "UPDATE jobs SET status='running', error='', attempts=? WHERE id=?", (attempt, key)
            )
            self.step(key, "执行", f"第 {attempt} 次")
            self.sql("SAVEPOINT graph_work")
            try:
                result = self.graph.invoke(
                    {
                        "key": key,
                        "kind": row["kind"],
                        "body": json.loads(row["payload"]),
                        "digest": row["digest"],
                        "skills": list(versions),
                    }
                )
            except Exception as exc:
                # Roll back every graph step before routing a worker failure to review.
                self.sql("ROLLBACK TO graph_work")
                self.sql("RELEASE graph_work")
                if direct and isinstance(exc, ValueError):
                    raise
                retry = isinstance(exc, (TimeoutError, ConnectionError)) and attempt < 3
                error = type(exc).__name__
                self.sql(
                    "UPDATE jobs SET status=?,error=?,due=? WHERE id=?",
                    ("retry" if retry else "failed", error, now + 5 * attempt, key),
                )
                reason = "临时故障，等待重试" if retry else "处理失败，需人工核对"
                self.step(key, reason, error)
                self.log(key, reason + " · " + error)
                if not retry and versions:
                    skill = self.tools.skills[next(iter(versions))]
                    self.propose({"key": key}, skill, row["room"], "", reason, review=True)
                return reason
            self.sql("RELEASE graph_work")
            self.sql(
                "UPDATE jobs SET status=CASE WHEN error='' THEN 'done' ELSE 'failed' END WHERE id=?",
                (key,),
            )
            self.step(key, "处理结果", result["reason"])
            return result["reason"]

    def drain(self, now):
        rows = self.rows(
            """SELECT id FROM jobs WHERE status IN ('queued','retry') AND due<=?
                          ORDER BY rowid LIMIT 50""",
            (now,),
        )
        for row in rows:
            self.run_one(row["id"], now)
