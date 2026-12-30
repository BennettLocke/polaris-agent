"""Hermetic Flask/SQLite tests. No network, real device or message transport."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import console
import purchase as p
import qianniu_refresh as refresh
import test_purchase
from contract22 import ROOMS, validate

qn = p.qianniu_print
ROW = {
    "code": "B001",
    "sku": "坑涧肉桂-SJ00900;100个;55MM×150MM",
    "qty": 1,
    "printing": "unprinted",
}


class PrintTests(unittest.TestCase):
    get = test_purchase.Purchases.get
    post = test_purchase.Purchases.post
    b = test_purchase.Purchases.b

    def setUp(self):
        test_purchase.Purchases.setUp(self)
        self.now = 1798516800
        self.heartbeat()
        self.enterContext(patch.object(p, "clock", side_effect=lambda: self.now))
        self.enterContext(
            patch.object(qn, "millis", side_effect=lambda: self.now * 1000 + self.offset)
        )
        self.offset = 0
        self.db = self.path + ".orders"
        self.s = {
            "captured_at": self.now * 1000,
            "state": "complete",
            "page": 1,
            "count": 1,
            "rows": [ROW],
        }

    def heartbeat(self):
        with console.transaction(self.path) as q:
            q("UPDATE polaris_device SET seen=?", self.now)

    def save(self, **kw):
        return self.post("qianniuPrintSave", **(qn.DEFAULT | {"target_group": ROOMS[0]} | kw))

    def upload(self, **kw):
        return self.b("qianniuSnapshot", snapshot=self.s | kw)

    def trial(self, state="stable", snapshot=None, skew=0):
        def respond(_):
            command = self.b("qianniuRefresh", result=None).json["command"]
            self.assertNotIn("command", self.b("qianniuRefresh", result=None).json)
            self.offset += 100
            result = {"command": command, "state": state}
            if state == "stable":
                result.update(
                    claimed_at=command["requested_at"] + skew, reported_at=qn.millis() + skew
                )
                result["snapshot"] = dict(snapshot or self.s, captured_at=qn.millis() + skew)
            self.assertTrue(self.b("qianniuRefresh", result=result).json["ok"])

        with patch.object(refresh.time, "sleep", side_effect=respond):
            return self.post("qianniuPrintTest", revision=1)

    def poll(self):
        return self.b(qianniuPrintReminder=True, editor36=True).json

    def test_hidden_one_second_after_reload_preserves_take_without_renewal(self):
        self.save()
        self.poll()
        source = "a" * 32
        fresh = dict(
            self.s,
            source=source,
            count=2,
            total=2,
            rows=[
                dict(ROW, sku="茶叶泡袋 金色 55MM×150MM"),
                dict(ROW, code="B002", sku="双罐礼盒 300×195×73", qty=2),
            ],
        )
        self.assertTrue(self.trial(snapshot=fresh).json["ok"])
        before = self.get()[qn.KEY]
        self.now += 1
        hidden = dict(
            source=source, state="hidden", captured_at=qn.millis(), page=0, count=0, rows=[]
        )
        for _ in range(2):
            self.assertTrue(self.upload(**hidden).json["ok"])
        after = self.get()[qn.KEY]
        self.assertTrue(after["hidden"])
        self.assertEqual(after["snapshot"], before["snapshot"])
        self.assertIn("共 2 笔（本页已读齐）", after["coverage"])
        self.assertIn("已核实待打印 2 笔", after["preview_text"])
        self.assertEqual(self.upload(**fresh).status_code, 409)
        job = validate(self.poll()["job"])
        self.assertEqual(set(job["work_reminder"]["qianniu_print"]), set(self.s))
        for op in ("checkTake", "take", "checkSubmit", "submit"):
            self.assertTrue(self.b(op, job).json["ok"])
        self.now += 300
        self.heartbeat()
        self.assertTrue(self.get()[qn.KEY]["is_stale"])

    def test_visible_coverage_does_not_change_legacy_group_text(self):
        self.upload(state="visible", source="a" * 32, count=20, total=35)
        result = self.post("qianniuPrintPreview").json
        self.assertEqual(result["coverage"], "第 1 页可见 20 笔 / 共 35 笔（未自动翻页）")
        self.assertIn("分页总数待核对", result["preview_text"])
        self.now += 1
        self.upload(state="visible", captured_at=qn.millis())
        self.assertFalse(self.get()[qn.KEY]["coverage"])

    def test_hidden_cannot_hide_order_change_or_warning(self):
        self.save(send_warnings=True)
        source = "a" * 32
        for state in (
            "hidden",
            "login",
            "qr",
            "slider",
            "captcha",
            "blocked",
            "stopped",
            "error",
            "conflict",
            "complete",
        ):
            with self.subTest(state=state):
                self.poll()
                self.assertTrue(self.trial(snapshot=dict(self.s, source=source)).json["ok"])
                job = self.poll()["job"]
                self.now += 1
                if state == "complete":
                    self.upload(captured_at=qn.millis(), source=source, rows=[dict(ROW, qty=3)])
                else:
                    extra = {"source": "b" * 32} if state == "hidden" else {}
                    self.upload(
                        captured_at=qn.millis(), state=state, page=0, count=0, rows=[], **extra
                    )
                self.assertFalse(self.b("take", job).json["ok"])
                self.now += 61
                self.heartbeat()

    def test_saved_group_or_revision_change_revokes_take(self):
        self.save()
        for changes in ({"revision": 2}, {"target_group": ROOMS[1]}):
            self.poll()
            self.assertTrue(self.trial(snapshot=dict(self.s, source="b" * 32)).json["ok"])
            job = self.poll()["job"]
            with p.store(self.db) as db:
                original = qn.settings(db)
                p.put(db, qn.KEY, original | changes)
            self.assertFalse(self.b("take", job).json["ok"])
            with p.store(self.db) as db:
                p.put(db, qn.KEY, original)
            self.now += 61
            self.heartbeat()

    def test_defaults_missing_warning_and_auth(self):
        state = self.get()[qn.KEY]
        self.assertEqual(state["config"], qn.DEFAULT)
        self.assertTrue(state["is_stale"])
        self.assertIn("上次更新：未收到", state["preview_text"])
        self.assertIn("请人工核对千牛页面", state["preview_text"])
        self.assertEqual(self.c.post(self.api, json={"op": "qianniuPrintPreview"}).status_code, 403)
        self.assertEqual(
            self.c.post("/api/polaris-agent/purchase", json={"station": self.sid}).status_code, 401
        )
        self.assertEqual(self.save().status_code, 200)
        self.poll()
        self.assertEqual(self.trial("missing").status_code, 400)
        self.assertFalse(self.get()[qn.KEY]["runs"])

    def test_privacy_schema_and_replay(self):
        for bad in (
            {"buyer": "姓名"},
            {"order": "1234567890"},
            {"captured_at": True},
            {"captured_at": self.now * 1000 + 150000},
            {"state": "login"},
            {"rows": [ROW] * 16},
            *[
                {"rows": [ROW | r]}
                for r in (
                    {"phone": "123"},
                    {"sku": "张三"},
                    {"sku": "SJ00900" * 12},
                    {"sku": "茶叶13812345678"},
                    {"sku": "茶叶1234567890123456789"},
                    {"sku": "茶叶11010519991212345X"},
                    {"sku": "礼盒138-1234-5678"},
                    {"sku": "茶叶\n备注"},
                    {"sku": "泡袋收件人姓名"},
                    {"qty": True},
                    {"code": "B000"},
                    {"qty": 9999},
                    {"printing": "13812345678"},
                    {"note": "备注"},
                )
            ],
        ):
            self.assertEqual(self.upload(**bad).status_code, 409, bad)
        self.assertIsNone(self.get()[qn.KEY]["snapshot"])
        first = self.upload().json
        self.now += 10
        self.assertEqual(self.upload().json, first)
        self.assertEqual(self.upload(captured_at=self.now * 1000 - 11000).status_code, 409)

    def test_preview_stale_incomplete_and_interception(self):
        self.upload(captured_at=(self.now - 1200) * 1000)

        def preview():
            result = self.post("qianniuPrintPreview").json
            self.assertTrue(result["warning"])
            text = result["preview_text"]
            self.assertIn("请人工核对千牛页面", text)
            self.assertNotIn("暂无待打印", text)
            return text

        self.assertIn("数据已过期", preview())
        self.assertNotIn("B001", preview())
        self.upload(state="visible")
        self.assertIn("第 1 页可见 1 笔，分页总数待核对", preview())
        for state, word in (
            ("login", "登录"),
            ("slider", "滑块"),
            ("hidden", "最小化"),
            ("empty", "空表"),
            ("incomplete", "清单不全"),
        ):
            self.now += 1
            self.assertTrue(
                self.upload(
                    captured_at=self.now * 1000, state=state, page=0, count=0, rows=[]
                ).json["ok"]
            )
            self.assertIn(word, preview())
        self.assertFalse(self.get()[qn.KEY]["runs"])

    def test_invalid_config_and_revision(self):
        for bad in (
            {"enabled": 1},
            {"time": "24:00"},
            {"stale_minutes": True},
            {"stale_minutes": 31},
            {"send_warnings": 1},
            {"note": "@所有人"},
            {"note": "字" * 25},
            {"target_group": "陌生群"},
            {"target_group": "", "enabled": True},
            {"extra": True},
        ):
            self.assertEqual(self.save(**bad).status_code, 400, bad)
        self.assertEqual(self.save(note="辛苦啦！").status_code, 200)
        self.assertEqual(self.save().status_code, 400)
        with p.store(self.db) as db:
            self.assertEqual(
                db.execute("SELECT actor FROM trace WHERE op='qianniuPrintSave'").fetchone()[0], 9
            )

    def test_queue_contract_and_audit(self):
        self.save()
        self.upload()
        result = self.post("qianniuPrintPreview", is_test=True).json
        self.assertFalse(result["warning"])
        self.assertIn(
            "B001 坑涧肉桂-SJ00900;100个;55MM×150MM × 1（快递单未打）", result["preview_text"]
        )
        self.assertEqual(self.trial().status_code, 400)
        self.poll()
        sent = self.trial().json
        self.assertEqual(self.trial().status_code, 400)
        self.assertIsNone(self.b(bagSilkscreenReminder=True, reminderCycle=True).json["job"])
        job = validate(self.poll()["job"])
        self.assertEqual(job["id"], sent["job_id"])
        self.assertEqual(job["text"], result["preview_text"])
        for op in ("checkTake", "take", "checkSubmit", "submit", "confirmed"):
            reply = self.b(op, job)
            self.assertTrue(reply.json["ok"], (op, reply.data))
        self.assertEqual(self.get()[qn.KEY]["runs"][0]["status"], "confirmed")

    def test_change_before_delivery_blocks_old_message(self):
        self.save(send_warnings=True)
        self.poll()
        self.assertTrue(self.trial().json["ok"])
        self.offset += 1
        self.upload(captured_at=qn.millis())
        self.assertFalse(self.poll()["ok"])
        self.assertEqual(self.get()[qn.KEY]["runs"][0]["status"], "review")

    def test_schedule_default_dedupe_and_skip(self):
        slot = qn.local(self.now).strftime("%H:%M")
        self.poll()
        self.upload()
        qn.tick(self.db, self.now)
        self.assertFalse(self.get()[qn.KEY]["runs"])
        self.save(time=slot, enabled=True)
        qn.tick(self.db, self.now + 60)
        self.assertFalse(self.get()[qn.KEY]["runs"])
        for _ in range(3):
            qn.tick(self.db, self.now)
        runs = self.get()[qn.KEY]["runs"]
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]["status"], "queued")
        self.assertNotIn("试发", runs[0]["preview_text"])
        self.now += 86400
        qn.tick(self.db, self.now)
        self.assertEqual(self.get()[qn.KEY]["runs"][0]["status"], "skipped")

    def test_local_expiry_can_only_downgrade_and_never_renew(self):
        first = self.upload().json
        self.now += 300
        self.heartbeat()
        self.assertEqual(self.upload(state="stale", count=0, page=0, rows=[]).json, first)
        self.assertEqual(self.upload().status_code, 409)
        self.assertTrue(self.get()[qn.KEY]["is_stale"])

    def test_formal_forbidden_even_with_confirmation(self):
        with p.store(self.db) as db:
            cfg = p.reminder.settings(db)
            cfg.update(
                target_group="已验证工作群", formal=True, proved=True, room=6, room_revision=1
            )
            p.put(db, "reminder37", cfg)
            directory = p.discovery.catalog(db)
            directory["6"] = {
                "room": 6,
                "name": "已验证工作群",
                "mode": "工作群",
                "revision": 1,
                "first": self.now,
                "proof": "群聊",
                "duty": False,
            }
            p.put(db, "directory25", directory)
        self.assertEqual(self.save(target_group="已验证工作群").status_code, 200)
        self.poll()
        self.upload()
        self.assertEqual(self.trial().status_code, 400)
        self.assertEqual(
            self.post("qianniuPrintTest", revision=1, confirmFormal=True).status_code, 400
        )
        self.assertIsNone(self.poll()["job"])

    def test_before_grant_expiry_or_new_capture_stops_delivery(self):
        self.save(stale_minutes=5)
        self.upload(captured_at=(self.now - 295) * 1000)
        self.poll()
        self.trial()
        job = self.poll()["job"]
        self.assertTrue(self.b("take", job).json["ok"])
        self.now += 300
        self.heartbeat()
        self.assertFalse(self.b("submit", job).json["ok"])
        self.assertEqual(self.get()[qn.KEY]["runs"][0]["status"], "review")

    def test_mixed_products_preview_and_queue(self):
        names = [
            "喜悦 半斤-卡其色",
            "纯色泡袋 170mm × 2",
            "【茶礼】[半斤]（红色）·50%+1",
            "unknown",
        ]
        rows = [dict(ROW, code=f"B{i:03}", sku=name) for i, name in enumerate(names, 1)]
        self.assertEqual(self.upload(state="visible", count=4, rows=rows).status_code, 200)
        self.save(send_warnings=True)
        self.poll()
        text = self.post("qianniuPrintPreview", is_test=True).json["preview_text"]
        for name in names[:-1]:
            self.assertIn(name, text)
        self.assertIn("B004 规格待核 × 1", text)
        self.assertTrue(
            self.trial(snapshot=dict(self.s, state="visible", count=4, rows=rows)).json["ok"]
        )
        self.assertEqual(validate(self.poll()["job"])["text"], text)

    def test_timeout_no_fallback_or_retry(self):
        self.save(send_warnings=True)
        self.upload()
        self.poll()

        def timeout(_):
            self.offset = 28000

        with patch.object(refresh.time, "sleep", side_effect=timeout) as wait:
            self.assertIn("超时", self.post("qianniuPrintTest", revision=1).json["error"])
            wait.assert_called_once()
        self.assertNotIn("command", self.b("qianniuRefresh", result=None).json)
        self.assertIn("冷却", self.trial().json["error"])
        self.assertIsNone(self.poll()["job"])

    def test_nonce_timestamp_and_stable_required(self):
        with p.store(self.db) as db:
            command = refresh.start(db)
        self.b("qianniuRefresh", result=None)
        self.offset = 50
        valid = {
            "command": command,
            "state": "stable",
            "claimed_at": command["requested_at"],
            "reported_at": qn.millis(),
            "snapshot": dict(self.s, captured_at=qn.millis()),
        }
        for bad in (
            {"command": dict(command, refresh_nonce="0" * 32)},
            {"command": dict(command, requested_at=0)},
            {"snapshot": self.s},
            {"claimed_at": qn.millis() + 1},
            {"claimed_at": True},
            {"reported_at": command["requested_at"] + 28000},
            {"snapshot": dict(self.s, captured_at=qn.millis() + 1)},
            {"state": "loading"},
            {"snapshot": dict(valid["snapshot"], buyer="private")},
        ):
            self.assertEqual(self.b("qianniuRefresh", result=valid | bad).status_code, 409)
        self.assertIsNone(self.get()[qn.KEY]["snapshot"])
        self.assertTrue(self.b("qianniuRefresh", result=valid).json["ok"])
        self.assertEqual(self.b("qianniuRefresh", result=valid).status_code, 409)

    def test_refresh_guards_and_verified_zero(self):
        self.save(send_warnings=True)
        self.upload()
        for state, reason in refresh.ERRORS.items():
            self.poll()
            self.assertIn(reason, self.trial(state).json["error"])
            self.assertIsNone(self.poll()["job"])
            self.now += 61
            self.heartbeat()
            self.offset = 0
        self.poll()
        zero = dict(self.s, count=0, rows=[])
        self.assertTrue(self.trial(snapshot=zero).json["nothing_to_print"])
        self.assertIn("已核实待打印 0 笔", self.get()[qn.KEY]["preview_text"])
        self.assertIsNone(self.poll()["job"])
        self.assertFalse(self.get()[qn.KEY]["config"]["enabled"])

    def test_refresh_empty_and_zero_finish_on_first_poll_without_queueing(self):
        with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]), *sys.path]):
            from desktop.qianniu_edge_proto import receiver, uplink

        def peer(result, *, refresh):
            response = self.b("qianniuRefresh", result=result)
            self.assertTrue(response.json["ok"])
            return response.json.get("command")

        def respond(_):
            with receiver.server("a" * 32) as bridge, patch.object(receiver, "time") as clock:
                bridge.relay = uplink.Relay(peer)
                clock.time.return_value = qn.millis() / 1000
                command = receiver.refresh(bridge, {})
                self.now += 7
                clock.time.return_value = qn.millis() / 1000
                result = {"command": command, "state": "empty"}
                if verified:
                    result.update(
                        state="stable",
                        page={
                            "filter": "fusion",
                            "state": "zero",
                            "session": "12345678-1234-4abc-8abc-123456789abc",
                            "captured_at": qn.millis() - 1,
                        },
                    )
                receiver.refresh(bridge, result)
                self.assertIsNone(bridge.command)

        self.save(send_warnings=True)
        for verified in (False, True):
            self.poll()
            with patch.object(refresh.time, "sleep", side_effect=respond) as sleep:
                reply = self.post("qianniuPrintTest", revision=1).json
            sleep.assert_called_once_with(0.2)
            if verified:
                self.assertTrue(reply["nothing_to_print"])
                self.assertIsNone(reply["job_id"])
            else:
                self.assertEqual(reply["error"], "千牛空表，无法核实订单总数")
                self.assertNotIn("nothing_to_print", reply)
                self.assertEqual(self.get()[qn.KEY]["state"], "empty")
            self.assertEqual(self.get()[qn.KEY]["runs"], [])
            self.assertIsNone(self.poll()["job"])
            self.now += 61
            self.heartbeat()
            self.offset = 0

    def test_clock_skew_normalizes_before_queue(self):
        with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]), *sys.path]):
            from desktop.qianniu_edge_proto import receiver, uplink

        def peer(result, *, refresh):
            response = self.b("qianniuRefresh", result=result)
            self.assertTrue(response.json["ok"])
            return response.json.get("command")

        def respond(_):
            with receiver.server("a" * 32) as bridge, patch.object(receiver, "time") as clock:
                bridge.relay = uplink.Relay(peer)
                clock.time.return_value = (start + skew) / 1000
                command = receiver.refresh(bridge, {})
                self.offset += 100
                clock.time.return_value = (qn.millis() + skew) / 1000
                page = {
                    "filter": "fusion",
                    "session": "12345678-1234-4abc-8abc-123456789abc",
                    "state": "visible",
                    "page": 1,
                    "captured_at": qn.millis() + skew - 20,
                    "rows": [{"order": 1, "sku": ROW["sku"], "qty": 1, "printing": "unprinted"}],
                }
                receiver.refresh(bridge, {"command": command, "state": "stable", "page": page})

        self.save(send_warnings=True)
        for skew in (-57000, -3000, 3000, 57000):
            self.poll()
            start = qn.millis()
            with patch.object(refresh.time, "sleep", side_effect=respond):
                response = self.post("qianniuPrintTest", revision=1)
            self.assertTrue(response.json["job_id"])
            self.assertEqual(self.get()[qn.KEY]["snapshot"]["captured_at"], start + 80)
            self.now += 180
            self.heartbeat()

    def test_clock_skew_outside_window_never_queues(self):
        self.save()
        for skew in (-150000, 180000):
            self.poll()
            self.assertIn("时钟偏移", self.trial(skew=skew).json["error"])
            self.assertIsNone(self.get()[qn.KEY]["snapshot"])
            self.assertIsNone(self.poll()["job"])
            self.now += 61
            self.heartbeat()

    def test_passive_future_clamped_and_replay_cannot_renew(self):
        for skew in (3000, 57000, 120000):
            stamp = qn.millis() + skew
            first = self.upload(captured_at=stamp)
            self.assertEqual(first.status_code, 200)
            self.assertEqual(self.get()[qn.KEY]["snapshot"]["captured_at"], qn.millis())
            self.now += 1
            self.assertEqual(self.upload(captured_at=stamp).json, first.json)
            self.assertEqual(self.upload(captured_at=stamp - 1).status_code, 409)
