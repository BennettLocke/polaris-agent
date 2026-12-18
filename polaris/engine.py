import hashlib
import json
import re
import time
from datetime import date

from langgraph.graph import END, START, StateGraph

from .actions import Controls
from .events import EVENTS, Frame
from .store import BINDINGS, TARGETS

SENSITIVE = re.compile(
    "成本|利润|底价|报价|最低|密码|密钥|绑定|订单|退款|投诉|地址|电话|修改|删除|发货|今天|交期|定制|多少钱|价格|转账"
)
QUESTION = re.compile("有货|现货|库存|能否|能不能|怎么|请问|[吗呢？?]|在不在")
GREETING = {"在吗", "在吗？", "在吗?", "你好", "您好", "你好呀", "在不在"}


class Polaris(Controls):
    def __init__(self, root, now=time.time):
        super().__init__(root, now)
        builder = StateGraph(Frame)
        for step in ("validate", "route", "execute", "record"):
            builder.add_node(step, getattr(self, step))
        builder.add_edge(START, "validate")
        builder.add_conditional_edges(
            "validate", lambda s: END if s["replay"] else "route", [END, "route"]
        )
        builder.add_edge("route", "execute")
        builder.add_edge("execute", "record")
        builder.add_edge("record", END)
        self.graph = builder.compile()

    def dispatch(self, kind, key, body):
        if not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,100}", key) or kind not in EVENTS:
            raise ValueError("事件编号或类型不合法")
        with self.transaction():
            result = self.graph.invoke({"kind": kind, "key": key, "body": body})
            return result["reason"]

    def validate(self, state):
        kind, key = state["kind"], state["key"]
        event = EVENTS[kind].model_validate(state["body"])
        digest = hashlib.sha256(json.dumps(event.model_dump(), sort_keys=True).encode()).hexdigest()
        old = self.sql("SELECT * FROM events WHERE id=?", (key,)).fetchone()
        if old:
            if old["digest"] != digest or old["kind"] != kind:
                raise ValueError("事件编号已被其他内容占用")
            return {"replay": True, "reason": "重复投递，已跳过"}
        return {"event": event, "replay": False, "digest": digest}

    def route(self, state):
        flags = self.get("enabled")
        return {
            "skills": [
                s.id for s in self.tools.skills.values() if s.event == state["kind"] and flags[s.id]
            ]
        }

    def execute(self, state):
        event = state["event"]
        if state["kind"] == "sales.cancelled":
            self.cancel(event.order_id)
            return {"reason": "销售单已取消，未确认通知已撤销"}
        if self.get("paused"):
            return {"reason": "已暂停，不积压新任务"}
        handlers = {
            "purchase": self.purchase,
            "reply": self.reply,
            "timeout": self.timeout,
            "digest": self.digest,
        }
        reasons = []
        if state["kind"] == "customer.message":
            # Safety checks and timer creation also run when instant replies are disabled.
            reason = self.observe(state, event)
            if reason:
                return {"reason": reason}
        for skill_id in state["skills"]:
            skill = self.tools.skills[skill_id]
            reasons.append(handlers[skill.handler](state, event, skill))
        return {"reason": " · ".join(reasons) or "对应技能未启用"}

    def record(self, state):
        self.sql(
            "INSERT INTO events VALUES(?,?,?,?,?)",
            (state["key"], state["kind"], state["digest"], state["reason"], self.now()),
        )
        self.log(state["key"], state["reason"])
        return {"reason": state["reason"]}

    def propose(
        self,
        state,
        skill,
        target,
        text,
        reason,
        *,
        review=False,
        order_id="",
        supplier="",
        evidence="",
    ):
        if target in self.get("takeover"):
            review, reason = True, "人工已接管，请人工核实"
        self.sql(
            """INSERT INTO tasks(event,skill,version,target,text,status,reason,created,order_id,supplier,evidence)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                state["key"],
                skill.id,
                skill.version,
                target or "",
                text,
                "review" if review else "preview",
                reason,
                self.now(),
                order_id,
                supplier,
                evidence,
            ),
        )

    def cancel(self, order_id):
        self.sql("INSERT OR REPLACE INTO orders VALUES(?,0,'',1)", (order_id,))
        self.revoke("销售单已取消", order_id=order_id)

    def purchase(self, state, event, skill):
        oid = event.order_id
        old = self.sql("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
        if old and (old["cancelled"] or old["revision"] > event.revision):
            return "已取消或过期的订单"
        if event.cancelled:
            self.cancel(oid)
            return "已取消的订单"
        if old and old["revision"] == event.revision:
            if old["digest"] != state["digest"]:
                raise ValueError("同一订单版本的明细冲突")
            return "重复的订单版本，已跳过"
        self.revoke("已有新版本", order_id=oid)
        self.sql(
            "INSERT OR REPLACE INTO orders VALUES (?,?,?,0)", (oid, event.revision, state["digest"])
        )
        if not event.confirmed or not event.sold:
            return "未勾选或销售未成功"
        groups = {}
        for line in event.lines:
            if line.ordered > line.available:
                groups.setdefault(line.supplier, []).append(line)
        for supplier, lines in groups.items():
            target = self.get("bindings").get(supplier)
            text = (
                "您好，麻烦安排以下补货：\n"
                + "\n".join(r.describe() for r in lines)
                + "\n请确认数量和交期，谢谢。"
            )
            evidence = " · ".join(
                f"{r.item} 销售 {r.ordered} − 可用 {r.available} = 缺 {r.ordered - r.available} {r.unit}"
                for r in lines
            )
            sent = self.sql(
                "SELECT 1 FROM tasks WHERE order_id=? AND supplier=? AND status IN ('simulated','review')",
                (oid, supplier),
            ).fetchone()
            reason = "按厂家拆分，缺口向上取整" if target else "厂家未绑定，禁止自动选择群"
            if sent:
                reason = "旧版本已有回执或待核对，请人工确认差异"
            self.propose(
                state,
                skill,
                target,
                text,
                reason,
                review=not target or bool(sent),
                order_id=oid,
                supplier=supplier,
                evidence=evidence,
            )
        return f"{oid} · 生成 {len(groups)} 份厂家任务"

    def stop_conversation(self, room, reason):
        self.sql("DELETE FROM pending WHERE room=?", (room,))
        for skill in self.tools.skills.values():
            if skill.handler in ("reply", "timeout"):
                self.revoke(reason, target=room, skill=skill.id)

    def observe(self, state, event):
        room = event.room
        if room not in TARGETS or (event.channel == "qianniu") != (room == "QN-1"):
            return "未登记会话，保持静默"
        if room in BINDINGS.values() and room not in self.get("bindings").values():
            return "厂家已解绑，保持静默"
        if room in self.get("takeover"):
            return "人工接管中"
        if event.sender in ("staff", "self"):
            self.stop_conversation(room, "员工已回复")
            return "员工已回复，取消等待和旧建议"
        if event.channel == "qianniu":
            if event.sender != "customer":
                return "忽略未知身份"
            self.stop_conversation(room, "买家有新消息")
            return None
        if event.sender == "owner" and event.mention:
            self.stop_conversation(room, "本人已提及")
            return None
        if room != "G-C" or event.sender != "customer" or event.mention or "@" in event.text:
            return "不符合授权提及或客户群条件"
        if not self.get("enabled").get("group_timeout_reply"):
            return "超时补答已停用"
        risky = bool(SENSITIVE.search(event.text))
        if self.sql("SELECT 1 FROM pending WHERE room=?", (room,)).fetchone():
            self.sql("UPDATE pending SET risky=max(risky,?) WHERE room=?", (risky, room))
            return "追问已合并，保留首次截止时间"
        if not QUESTION.search(event.text) and not risky:
            return "无需答复，保持静默"
        self.stop_conversation(room, "客户有新问题")
        self.sql(
            "INSERT INTO pending VALUES (?,?,?,?)",
            (room, self.now() + 60 * self.get("timeout"), state["key"], risky),
        )
        return "已开始等待员工答复"

    def reply(self, state, event, skill):
        if event.text.strip() in GREETING:
            text, reason = "您好，在的，请问需要哪款包装？", "匹配已审核的问候语"
        elif (
            event.sender == "owner"
            and event.mention
            and event.text.strip() in {"帮查红色库存", "山水红盒有货吗", "查山水红盒库存"}
        ):
            result = self.tools.call(skill.id, "inventory", "BX01")
            if result.status not in ("available", "empty"):
                self.propose(state, skill, event.room, "", result.message, review=True)
                return "库存无法核实，转人工"
            text, reason = result.message, "本人真实提及 · 模拟库存 BX01"
        else:
            self.propose(state, skill, event.room, "", "超出简答范围，需人工核对", review=True)
            return "超出简答范围，转人工"
        self.propose(state, skill, event.room, text, reason)
        return "已生成客服建议"

    def timeout(self, state, event, skill):
        row = self.sql(
            "SELECT * FROM pending WHERE room=? AND deadline=?", (event.room, event.deadline)
        ).fetchone()
        if not row:
            return "等待已结束"
        self.sql("DELETE FROM pending WHERE room=?", (event.room,))
        if event.room in self.get("takeover"):
            return "已接管"
        if row["risky"]:
            self.propose(state, skill, event.room, "", "问题涉及需人工核实的信息", review=True)
            return "到期转人工"
        self.propose(
            state,
            skill,
            event.room,
            "您好，收到您的问题了。麻烦告诉我款式和数量，我帮您核对货品信息。",
            "超过等待时间，员工尚未回复",
            evidence=row["source"],
        )
        return "生成一次超时补答"

    def tick(self, epoch=None):
        with self.lock:
            due = self.rows(
                "SELECT * FROM pending WHERE deadline<=?", (self.now() if epoch is None else epoch,)
            )
            for row in due:
                self.dispatch(
                    "timer.expired",
                    "timer:" + hashlib.sha256(row["source"].encode()).hexdigest(),
                    {"room": row["room"], "deadline": row["deadline"]},
                )

    def daily(self, day, at):
        date.fromisoformat(day)
        with self.lock:
            if (
                self.get("digest")["time"] == at
                and not self.get("paused")
                and self.get("enabled").get("stock_warning")
            ):
                key = f"daily:{day}"
                if self.sql("SELECT 1 FROM events WHERE id=?", (key,)).fetchone():
                    return "当天已处理，跳过重复汇总"
                return self.dispatch("schedule.daily", key, {"day": day, "at": at})

    def digest(self, state, event, skill):
        lines = self.tools.call(skill.id, "shortages")
        if not lines:
            return "无缺货条目，跳过"
        self.propose(
            state,
            skill,
            self.get("digest")["target"],
            "今日缺货汇总\n" + "\n".join(lines),
            "内部汇总 · 模拟仓库",
        )
        return "已生成缺货汇总"
