import hashlib
import json
import re

from .store import BINDINGS, INTERNAL, TARGETS, Store


class Controls(Store):
    """All actions that may invalidate a proposal pass through one transactional gate."""

    def revoke(self, reason, **criteria):
        allowed = {"target", "supplier", "skill", "order_id"}
        if not set(criteria) <= allowed:
            raise ValueError("未知筛选条件")
        where = "".join(f" AND {key}=?" for key in criteria)
        self.sql(
            """UPDATE tasks SET status=CASE WHEN status='sending' THEN 'review' ELSE 'cancelled' END,
            reason=? WHERE status IN ('preview','sending')"""
            + where,
            (reason, *criteria.values()),
        )

    def set_mode(self, mode):
        if mode not in {"assist", "observe", "auto"}:
            raise ValueError("演练模式不合法")
        with self.transaction():
            if mode != self.get("mode"):
                self.revoke("演练模式已变更")
                self.sql("DELETE FROM pending")
                self.sql(
                    "UPDATE jobs SET status='stopped' WHERE status IN ('queued','retry') AND kind!='sales.cancelled'"
                )
                self.put("mode", mode)
                self.log("切换演练模式", mode)

    def channel(self, channel, active):
        with self.transaction():
            flags = self.get("channels")
            if channel not in flags or type(active) is not bool:
                raise ValueError("渠道设置不合法")
            flags[channel] = active
            self.put("channels", flags)
            if not active:
                for room in TARGETS:
                    if (room == "QN-1") == (channel == "qianniu"):
                        self.revoke("渠道暂停", target=room)
                        self.sql("DELETE FROM pending WHERE room=?", (room,))
                self.sql(
                    "UPDATE jobs SET status='stopped' WHERE channel=? AND status IN ('queued','retry') AND kind!='sales.cancelled'",
                    (channel,),
                )
            self.log("恢复渠道" if active else "暂停渠道", channel)

    def pause(self, paused):
        if type(paused) is not bool:
            raise ValueError("请指定暂停状态")
        with self.transaction():
            self.put("local_pause", paused)
            self.refresh_pause()
            self.log("本机暂停" if paused else "本机解除暂停", "全局演练")

    def refresh_pause(self):
        active = self.get("local_pause") or self.get("cloud_pause")
        self.put("paused", active)
        if active:
            self.revoke("已全局暂停")
            self.sql(
                "UPDATE jobs SET status='stopped' WHERE status IN ('queued','retry') AND kind!='sales.cancelled'"
            )
            self.sql("DELETE FROM pending")

    def takeover(self, room, active):
        if room not in TARGETS:
            raise ValueError("会话不存在")
        with self.transaction():
            rooms = set(self.get("takeover"))
            if active:
                rooms.add(room)
                self.sql(
                    "UPDATE jobs SET status='stopped' WHERE status IN ('queued','retry') AND room=?",
                    (room,),
                )
                self.revoke("人工接管", target=room)
                self.sql("DELETE FROM pending WHERE room=?", (room,))
            else:
                rooms.discard(room)
            self.put("takeover", sorted(rooms))
            self.log("人工接管" if active else "解除接管", room)

    def bind(self, supplier, target):
        if supplier not in BINDINGS or target not in (BINDINGS[supplier], None):
            raise ValueError("厂商和群不匹配")
        with self.transaction():
            bindings = self.get("bindings")
            if bindings[supplier] != target:
                self.revoke("厂家绑定有变化", supplier=supplier)
                if bindings[supplier]:
                    self.revoke("厂家绑定有变化", target=bindings[supplier])
                bindings[supplier] = target
                self.put("bindings", bindings)
                self.log("更新厂家绑定", f"{supplier} · {target or '未绑定'}")

    def enable(self, skill, enabled):
        if skill not in self.tools.skills:
            raise ValueError("技能未注册")
        with self.transaction():
            flags = self.get("enabled")
            flags[skill] = enabled
            self.put("enabled", flags)
            if not enabled:
                self.revoke("已关闭技能", skill=skill)
                self.sql(
                    "UPDATE jobs SET status='stopped' WHERE status IN ('queued','retry') AND kind=?",
                    (self.tools.skills[skill].event,),
                )
                if self.tools.skills[skill].handler == "timeout":
                    self.sql("DELETE FROM pending")
            self.log("启用技能" if enabled else "停用技能", self.tools.skills[skill].title)

    def set_timeout(self, minutes):
        if type(minutes) is not int or not 1 <= minutes <= 120:
            raise ValueError("请设定 1 到 120 分钟")
        with self.transaction():
            if self.get("cloud_revision"):
                raise ValueError("已由网站管理，请在桌面智能体的客服规则中修改")
            self.put("timeout", minutes)
            self.log("调整新问题的等待时间", f"{minutes} 分钟")

    def configure_digest(self, at, target):
        if target not in INTERNAL or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", at):
            raise ValueError("请检查内部群与时间")
        with self.transaction():
            self.put("previous", self.get("digest"))
            self.put("digest", {"time": at, "target": target})
            self.revoke("定时规则已修改", skill="stock_warning")
            self.log("调整每日汇总", f"{at} · {INTERNAL[target]}")

    def rollback_digest(self):
        with self.transaction():
            if not (previous := self.get("previous")):
                raise ValueError("还没有可回退的配置")
            self.put("digest", previous)
            self.put("previous", None)
            self.revoke("定时规则已回退", skill="stock_warning")
            self.log("回退每日汇总", previous["time"])

    def check_task(self, task_id, expected):
        row = self.sql("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if not row or row["status"] != expected:
            raise ValueError("任务已处理、已撤销或需要人工核对")
        skill = self.tools.skills.get(row["skill"])
        if (
            self.get("paused")
            or not skill
            or skill.version != row["version"]
            or not self.get("enabled")[skill.id]
        ):
            raise ValueError("技能不可用或已暂停")
        target = row["target"]
        if (
            self.get("mode") == "observe"
            or not self.get("channels")["qianniu" if target == "QN-1" else "wecom"]
        ):
            raise ValueError("观察模式或渠道已暂停")
        if target not in TARGETS or target in self.get("takeover"):
            raise ValueError("目标未核实或已接管")
        if row["supplier"] and self.get("bindings").get(row["supplier"]) != target:
            raise ValueError("绑定已经变更")
        return row

    def begin_send(self, task_id):
        with self.transaction():
            row = self.check_task(task_id, "preview")
            self.sql(
                "INSERT INTO approvals VALUES(?,?,?)", (task_id, self.fingerprint(row), self.now())
            )
            self.sql("UPDATE tasks SET status='sending' WHERE id=?", (task_id,))
            self.log("确认预览", f"#{task_id}")

    @staticmethod
    def fingerprint(row):
        return hashlib.sha256(
            json.dumps(
                [row[k] for k in ("target", "text", "skill", "version", "order_id", "event")]
            ).encode()
        ).hexdigest()

    def record_click(self, task_id):
        with self.transaction():
            row = self.check_task(task_id, "sending")
            approved = self.sql(
                "SELECT fingerprint FROM approvals WHERE task=?", (task_id,)
            ).fetchone()
            if not approved or approved[0] != self.fingerprint(row):
                raise ValueError("审批内容已改变")
            if not self.sql(
                "INSERT OR IGNORE INTO clicks VALUES(?,?,?)", (task_id, approved[0], self.now())
            ).rowcount:
                raise ValueError("已记录模拟点击，禁止重复执行")
            self.step(row["event"], "模拟点击", f"#{task_id}")

    def reconcile(self, task_id):
        with self.transaction():
            row = self.sql(
                "SELECT * FROM tasks WHERE id=? AND status='review'", (task_id,)
            ).fetchone()
            if (
                not row
                or not self.sql(
                    "SELECT 1 FROM clicks WHERE task=? AND fingerprint=?",
                    (task_id, self.fingerprint(row)),
                ).fetchone()
            ):
                raise ValueError("没有匹配的模拟回读记录")
            self.sql("INSERT INTO receipts VALUES(?,?)", (task_id, self.now()))
            self.sql(
                "UPDATE tasks SET status='simulated',reason='已核对历史回读，无再次发送' WHERE id=?",
                (task_id,),
            )
            self.log("人工补记回执", f"#{task_id}")

    def finish(self, task_id):
        with self.transaction():
            row = self.check_task(task_id, "sending")
            if not self.sql(
                "SELECT 1 FROM clicks WHERE task=? AND fingerprint=?",
                (task_id, self.fingerprint(row)),
            ).fetchone():
                raise ValueError("找不到匹配的模拟回读记录")
            self.sql("INSERT INTO receipts VALUES(?,?)", (task_id, self.now()))
            self.sql("UPDATE tasks SET status='simulated' WHERE id=?", (task_id,))
            self.log("模拟回执", f"#{task_id} · 仅写入本机")

    def approve(self, task_id):
        self.begin_send(task_id)
        self.record_click(task_id)
        self.finish(task_id)

    def dismiss(self, task_id):
        with self.transaction():
            if not self.sql(
                "UPDATE tasks SET status='closed' WHERE id=? AND status IN ('review','preview')",
                (task_id,),
            ).rowcount:
                raise ValueError("任务无法关闭")
            self.log("人工关闭", f"#{task_id}")
