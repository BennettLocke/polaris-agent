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

    def pause(self, paused):
        with self.transaction():
            self.put("paused", paused)
            if paused:
                self.revoke("已全局暂停")
                self.sql("DELETE FROM pending")
            self.log("暂停" if paused else "恢复", "全局演练")

    def takeover(self, room, active):
        if room not in TARGETS:
            raise ValueError("会话不存在")
        with self.transaction():
            rooms = set(self.get("takeover"))
            if active:
                rooms.add(room)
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
                if self.tools.skills[skill].handler == "timeout":
                    self.sql("DELETE FROM pending")
            self.log("启用技能" if enabled else "停用技能", self.tools.skills[skill].title)

    def set_timeout(self, minutes):
        if type(minutes) is not int or not 1 <= minutes <= 120:
            raise ValueError("请设定 1 到 120 分钟")
        with self.transaction():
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
        if target not in TARGETS or target in self.get("takeover"):
            raise ValueError("目标未核实或已接管")
        if row["supplier"] and self.get("bindings").get(row["supplier"]) != target:
            raise ValueError("绑定已经变更")
        return row

    def begin_send(self, task_id):
        with self.transaction():
            self.check_task(task_id, "preview")
            self.sql("UPDATE tasks SET status='sending' WHERE id=?", (task_id,))
            self.log("确认预览", f"#{task_id}")

    def finish(self, task_id):
        with self.transaction():
            self.check_task(task_id, "sending")
            self.sql("INSERT INTO receipts VALUES(?,?)", (task_id, self.now()))
            self.sql("UPDATE tasks SET status='simulated' WHERE id=?", (task_id,))
            self.log("模拟回执", f"#{task_id} · 仅写入本机")

    def approve(self, task_id):
        self.begin_send(task_id)
        self.finish(task_id)

    def dismiss(self, task_id):
        with self.transaction():
            if not self.sql(
                "UPDATE tasks SET status='closed' WHERE id=? AND status IN ('review','preview')",
                (task_id,),
            ).rowcount:
                raise ValueError("任务无法关闭")
            self.log("人工关闭", f"#{task_id}")
