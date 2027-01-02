"""Unit and integration tests for website/channel38.py (unified channel inbound gateway)."""

from io import BytesIO
import json
import unittest
from urllib.error import HTTPError, URLError
from unittest.mock import patch

import channel38 as ch38
import console
import purchase as p
import test_purchase


class Channel38Tests(unittest.TestCase):
    setUp = test_purchase.Purchases.setUp
    for method in ("get", "post", "b", "queue"):
        locals()[method] = getattr(test_purchase.Purchases, method)

    @property
    def orders_path(self):
        return self.path + ".orders"

    def set_staff(self, names):
        rev = self.get()["learning35"]["revision"]
        res = self.post("staff35", revision=rev, add=list(names), remove=[])
        self.assertEqual(res.status_code, 200, res.data)
        self.assertTrue(res.json.get("ok"), res.json)

    def poll_b(self, *, channel38=True, editor36=True, reminder37=True):
        kw = {}
        if editor36:
            kw["editor36"] = True
        if reminder37:
            kw["reminder37"] = True
        if channel38:
            kw["channel38"] = True
        return self.b("poll", **kw)

    def send_inbound(
        self,
        *,
        room=1,
        group="北极星测试群",
        revision=0,
        token="a" * 32,
        sender="老板管理员",
        text="@北极星 查一下喜悦红库存",
        at=None,
    ):
        return self.b(
            "channel38",
            room=room,
            group=group,
            revision=revision,
            token=token,
            sender=sender,
            text=text,
            at=p.clock() if at is None else at,
        )

    def test_env_resolution_reuses_existing_erp_vars_zero_new_secrets(self):
        # Default fallback to local 127.0.0.1:8080/api/channel/inbound
        self.assertEqual(ch38.resolve_gateway_url({}), "http://127.0.0.1:8080/api/channel/inbound")
        # Reuse POLARIS_ERP_BASE_URL + POLARIS_ERP_READ_TOKEN (same as reminder37)
        env = {
            "POLARIS_ERP_BASE_URL": "http://127.0.0.1:8080/",
            "POLARIS_ERP_READ_TOKEN": "shared-read-tok",
        }
        self.assertEqual(ch38.resolve_gateway_url(env), "http://127.0.0.1:8080/api/channel/inbound")
        self.assertEqual(ch38.resolve_token(env), "shared-read-tok")
        self.assertTrue(ch38.env_status(env)["ready"])
        # Derive from POLARIS_ERP_UV_SUMMARY_URL when only full UV URL is set
        env_uv = {
            "POLARIS_ERP_UV_SUMMARY_URL": "https://ai.513sjbz.com/api/workflow/orders/uv-reminder-summary",
            "SJAGENT_AGENT_READ_TOKEN": "fallback-tok",
        }
        self.assertEqual(ch38.resolve_gateway_url(env_uv), "https://ai.513sjbz.com/api/channel/inbound")
        self.assertEqual(ch38.resolve_token(env_uv), "fallback-tok")
        # Explicit override wins
        env_direct = {
            "POLARIS_CHANNEL_INBOUND_URL": "http://10.0.0.2:9000/api/channel/inbound",
            "POLARIS_ERP_BASE_URL": "http://127.0.0.1:8080",
        }
        self.assertEqual(ch38.resolve_gateway_url(env_direct), "http://10.0.0.2:9000/api/channel/inbound")
        # POLARIS_ERP_READ_TOKEN takes precedence over SJAGENT_AGENT_READ_TOKEN,
        # and whitespace-only primary falls back cleanly to SJAGENT_AGENT_READ_TOKEN.
        self.assertEqual(
            ch38.resolve_token(
                {
                    "POLARIS_ERP_READ_TOKEN": "erp-primary-tok",
                    "SJAGENT_AGENT_READ_TOKEN": "sj-fallback-tok",
                }
            ),
            "erp-primary-tok",
        )
        self.assertEqual(
            ch38.resolve_token(
                {
                    "POLARIS_ERP_READ_TOKEN": "   ",
                    "SJAGENT_AGENT_READ_TOKEN": "sj-fallback-tok",
                }
            ),
            "sj-fallback-tok",
        )
        self.assertEqual(ch38.resolve_token({"POLARIS_ERP_READ_TOKEN": "erp-only"}), "erp-only")
        self.assertEqual(ch38.resolve_token({"SJAGENT_AGENT_READ_TOKEN": "sj-only"}), "sj-only")
        self.assertTrue(ch38.env_status({"SJAGENT_AGENT_READ_TOKEN": "sj-only"})["ready"])

    def test_mention_extraction_cleaning_and_2000_truncation(self):
        self.assertEqual(ch38.DEFAULT_CONFIG["bot_names"], ["北极星", "北极星AI"])
        self.assertEqual(ch38.extract_mention_content("@北极星 查一下库存"), (True, "查一下库存"))
        self.assertEqual(ch38.extract_mention_content("@北极星\u2005SJ1047库存"), (True, "SJ1047库存"))
        self.assertEqual(ch38.extract_mention_content("＠北极星：查今日UV工单"), (True, "查今日UV工单"))
        self.assertEqual(ch38.extract_mention_content("@北极星查喜悦红"), (True, "查喜悦红"))
        self.assertEqual(ch38.extract_mention_content("麻烦 @北极星 查一下订单"), (True, "麻烦 查一下订单"))
        # Default bot_names also matches @北极星AI and WeCom autocomplete @北极星AI(北极星AI)
        self.assertEqual(ch38.extract_mention_content("@北极星AI 查喜悦红库存"), (True, "查喜悦红库存"))
        self.assertEqual(ch38.extract_mention_content("＠北极星AI：查今日UV工单"), (True, "查今日UV工单"))
        self.assertEqual(ch38.extract_mention_content("@北极星AI(北极星AI) 查喜悦红库存"), (True, "查喜悦红库存"))
        self.assertEqual(ch38.extract_mention_content("@北极星AI（北极星AI）\u2005查喜悦红库存"), (True, "查喜悦红库存"))
        self.assertEqual(ch38.extract_mention_content("＠北极星AI(北极星AI)：查喜悦红库存"), (True, "查喜悦红库存"))
        self.assertEqual(ch38.extract_mention_content("@北极星AI(北极星AI)查喜悦红库存"), (True, "查喜悦红库存"))
        self.assertEqual(ch38.extract_mention_content("麻烦 @北极星AI(北极星AI) 查喜悦红库存"), (True, "麻烦 查喜悦红库存"))
        # Preserve genuine user parentheses that are NOT a bot alias
        self.assertEqual(ch38.extract_mention_content("@北极星AI (查喜悦红)"), (True, "(查喜悦红)"))
        # Empty after stripping @
        self.assertEqual(ch38.extract_mention_content("@北极星   "), (True, ""))
        self.assertEqual(ch38.extract_mention_content("@北极星AI(北极星AI)   "), (True, ""))
        # Mentioning someone else or quoted/forwarded messages are ignored
        self.assertEqual(ch38.extract_mention_content("@张三 查库存"), (False, ""))
        self.assertEqual(ch38.extract_mention_content("「@北极星 查库存」好的"), (False, ""))
        self.assertEqual(ch38.extract_mention_content("「@北极星AI(北极星AI) 查库存」好的"), (False, ""))
        self.assertEqual(ch38.extract_mention_content("回复@北极星 查库存"), (False, ""))
        self.assertEqual(ch38.extract_mention_content("> @北极星 查库存"), (False, ""))
        # Over-long content truncated strictly to <= 2000 chars
        long_q = "@北极星 " + ("茶" * 2500)
        matched, cleaned = ch38.extract_mention_content(long_q)
        self.assertTrue(matched)
        self.assertEqual(len(cleaned), 2000)

    def test_wecom_autocomplete_mention_and_token_fallback_end_to_end(self):
        self.set_staff(["老板管理员", "北极星AI"])
        poll0 = self.poll_b(channel38=True)
        self.assertEqual(poll0.json["duty"]["channel38"]["botNames"], ["北极星", "北极星AI"])

        # Self-message with WeCom autocomplete name is strictly blocked
        r_self = self.send_inbound(token="1" * 31 + "b", sender="北极星AI(北极星AI)", text="@北极星AI 查库存")
        self.assertFalse(r_self.json["accepted"])
        self.assertEqual(r_self.json["reason"], "self_message")

        # Admin @北极星AI(北极星AI) -> stripped cleanly before calling gateway
        res = self.send_inbound(
            token="1" * 31 + "c",
            sender="老板管理员",
            text="@北极星AI(北极星AI)\u2005查喜悦红库存",
        )
        self.assertTrue(res.json["accepted"])

        captured = {}

        def fake_urlopen(req, timeout=20):
            captured["headers"] = {k.lower(): v for k, v in req.header_items()}
            captured["body"] = json.loads(req.data.decode("utf-8"))
            resp_bytes = json.dumps(
                {
                    "ok": True,
                    "reply": "可用库存\n喜悦 红 A1 · 主仓 可用 12套",
                    "channel": "wecom_desktop",
                    "policy": "external_admin",
                    "denied": False,
                    "reason": "",
                    "elapsed_ms": 55,
                },
                ensure_ascii=False,
            ).encode("utf-8")
            cm = BytesIO(resp_bytes)
            cm.status = 200
            return cm

        env = {"POLARIS_ERP_READ_TOKEN": "", "SJAGENT_AGENT_READ_TOKEN": "sj-compat-tok"}
        with patch.dict("os.environ", env, clear=False), patch.object(ch38, "urlopen", side_effect=fake_urlopen):
            ch38.tick(self.orders_path, now=p.clock())

        self.assertEqual(captured["headers"]["x-sj-agent-token"], "sj-compat-tok")
        self.assertEqual(captured["body"]["content"], "查喜悦红库存")

    def test_global_staff_hit_calls_gateway_and_enqueues_full_delivery_lifecycle(self):
        self.set_staff(["老板管理员"])
        poll0 = self.poll_b(channel38=True)
        self.assertEqual(poll0.status_code, 200)
        self.assertTrue(poll0.json["channel38"])
        self.assertEqual(poll0.json["duty"]["channel38"]["rooms"], [1])

        res = self.send_inbound(token="1" * 32, sender="老板管理员", text="@北极星 查喜悦红库存")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json["accepted"])

        captured = {}

        def fake_urlopen(req, timeout=20):
            captured["url"] = req.full_url
            captured["method"] = req.get_method()
            captured["headers"] = {k.lower(): v for k, v in req.header_items()}
            captured["body"] = json.loads(req.data.decode("utf-8"))
            resp_bytes = json.dumps(
                {
                    "ok": True,
                    "reply": "可用库存\n喜悦 红 A1 · 主仓 可用 12套",
                    "channel": "wecom_desktop",
                    "policy": "external_admin",
                    "denied": False,
                    "reason": "",
                    "elapsed_ms": 123,
                },
                ensure_ascii=False,
            ).encode("utf-8")
            cm = BytesIO(resp_bytes)
            cm.status = 200
            return cm

        env = {"POLARIS_ERP_BASE_URL": "http://127.0.0.1:8080", "POLARIS_ERP_READ_TOKEN": "tok-xyz"}
        with patch.dict("os.environ", env, clear=False), patch.object(ch38, "urlopen", side_effect=fake_urlopen):
            ch38.tick(self.orders_path, now=p.clock())

        self.assertEqual(captured["url"], "http://127.0.0.1:8080/api/channel/inbound")
        self.assertEqual(captured["method"], "POST")
        self.assertEqual(captured["headers"]["x-sj-agent-token"], "tok-xyz")
        self.assertEqual(captured["body"]["channel"], "wecom_desktop")
        self.assertEqual(captured["body"]["policy"], "external_admin")
        self.assertEqual(captured["body"]["chat_id"], "wecom:room:1:北极星测试群")
        self.assertEqual(captured["body"]["sender_id"], "staff:老板管理员")
        self.assertEqual(captured["body"]["sender_name"], "老板管理员")
        self.assertEqual(captured["body"]["content"], "查喜悦红库存")

        # Desktop B polls and completes take -> submit -> confirmed
        poll1 = self.poll_b(channel38=True)
        job = poll1.json["job"]
        self.assertIsNotNone(job)
        self.assertEqual(job["kind"], "大脑回复")
        self.assertEqual(job["room"], 1)
        self.assertEqual(job["text"], "可用库存\n喜悦 红 A1 · 主仓 可用 12套")
        for op in ("take", "submit", "confirmed"):
            self.assertTrue(self.b(op, job).json["ok"], op)

        snap = self.get()
        run = snap["channel38"]["runs"][0]
        self.assertEqual(run["status"], "confirmed")
        self.assertEqual(run["elapsedMs"], 123)
        self.assertFalse(run["denied"])

    def test_non_staff_customer_strictly_rejected_never_calls_gateway(self):
        self.set_staff(["老板管理员"])
        self.poll_b(channel38=True)

        # Customer sends @北极星 -> strictly rejected
        res = self.send_inbound(token="2" * 32, sender="外部客户甲", text="@北极星 查喜悦红库存")
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.json["accepted"])
        self.assertEqual(res.json["reason"], "not_staff")

        called = []
        ch38.tick(self.orders_path, now=p.clock(), caller=lambda *a: called.append(a))
        self.assertEqual(called, [])
        self.assertEqual(self.get()["channel38"]["runs"], [])

        # Attempt to inject policy or channel via wire -> HTTP 400 rejected at API gate!
        inj = self.b(
            "channel38",
            room=1,
            group="北极星测试群",
            revision=0,
            token="3" * 32,
            sender="老板管理员",
            text="@北极星 查库存",
            at=p.clock(),
            policy="internal_superadmin",
        )
        self.assertEqual(inj.status_code, 400)

    def test_room_scope_switch_and_uv_purchase_exclusion(self):
        self.set_staff(["老板管理员"])
        self.poll_b(channel38=True)

        # Default only room 1 (北极星测试群) is enabled; room 2 is rejected
        r2 = self.send_inbound(room=2, group="北极星测试群2", token="4" * 32)
        self.assertFalse(r2.json["accepted"])
        self.assertEqual(r2.json["reason"], "room_disabled")

        # Turn off global switch -> even room 1 is rejected
        cfg = self.get()["channel38"]["config"]
        r_save_off = self.post("channelSave", revision=cfg["revision"], enabled=False, rooms=[1], bot_names=["北极星"])
        self.assertEqual(r_save_off.status_code, 200)
        self.assertTrue(r_save_off.json["ok"])
        r1_off = self.send_inbound(room=1, group="北极星测试群", token="5" * 32)
        self.assertFalse(r1_off.json["accepted"])
        self.assertEqual(r1_off.json["reason"], "disabled")

        # Register a confirmed customer group (room 5) and a UV work group (room 6)
        with p.store(self.orders_path) as db:
            p.discovery.observe(
                db,
                dict(
                    scan=dict(visible=4, dots=0, other=0, total=0, page=0, skipped=0),
                    events=[
                        ["授权测试客户群", "群聊", False, "已查看"],
                        ["UV制作正式群", "群聊", False, "已查看"],
                    ],
                ),
            )
            # Mark room 6 as UV formal work group
            wr = p.reminder.settings(db)
            wr.update(target_group="UV制作正式群", formal=True, proved=True, pending="", room=6, room_revision=1)
            p.put(db, "reminder37", wr)
            p.put(db, "directory25", p.discovery.catalog(db))

        # Cannot enable room 6 (工作群) or room 4 (内部通知中心)
        cfg = self.get()["channel38"]["config"]
        bad_uv = self.c.post(
            "/api/polaris/purchase",
            headers={"Origin": console.ORIGIN, "X-Polaris-Admin": "1"},
            json=dict(op="channelSave", revision=cfg["revision"], enabled=True, rooms=[1, 6], bot_names=["北极星"]),
        )
        self.assertEqual(bad_uv.status_code, 400)
        bad_center = self.c.post(
            "/api/polaris/purchase",
            headers={"Origin": console.ORIGIN, "X-Polaris-Admin": "1"},
            json=dict(op="channelSave", revision=cfg["revision"], enabled=True, rooms=[1, 4], bot_names=["北极星"]),
        )
        self.assertEqual(bad_center.status_code, 400)

        # Enable room 1 + verified customer group room 5 -> accepted
        r_save_on = self.post("channelSave", revision=cfg["revision"], enabled=True, rooms=[1, 5], bot_names=["北极星"])
        self.assertEqual(r_save_on.status_code, 200)
        self.assertTrue(r_save_on.json["ok"])
        cat = {g["room"]: g for g in self.get()["discovery"]["groups"]}
        r5 = self.send_inbound(
            room=5,
            group="授权测试客户群",
            revision=cat[5]["revision"],
            token="6" * 32,
            text="@北极星 查工单",
        )
        self.assertTrue(r5.json["accepted"])

    def test_anti_self_trigger_dedupe_and_daytime_learning_isolation(self):
        self.set_staff(["老板管理员", "北极星"])
        self.poll_b(channel38=True)

        # Bot's own name / 本机人工 never triggers even if listed in staff
        r_self1 = self.send_inbound(token="7" * 32, sender="北极星", text="@北极星 查库存")
        self.assertFalse(r_self1.json["accepted"])
        self.assertEqual(r_self1.json["reason"], "self_message")
        r_self2 = self.send_inbound(token="8" * 32, sender="本机人工", text="@北极星 查库存")
        self.assertFalse(r_self2.json["accepted"])
        self.assertEqual(r_self2.json["reason"], "self_message")

        # Duplicate exact token -> ignored
        r_ok = self.send_inbound(token="9" * 32, sender="老板管理员", text="@北极星 查喜悦红")
        self.assertTrue(r_ok.json["accepted"])
        r_dup_tok = self.send_inbound(token="9" * 32, sender="老板管理员", text="@北极星 查喜悦红")
        self.assertFalse(r_dup_tok.json["accepted"])
        self.assertTrue(r_dup_tok.json["duplicate"])
        self.assertEqual(r_dup_tok.json["reason"], "duplicate_token")

        # Different token but same room + sender + content within 60s -> ignored
        r_dup_recent = self.send_inbound(token="a" * 32, sender="老板管理员", text="@北极星 查喜悦红")
        self.assertFalse(r_dup_recent.json["accepted"])
        self.assertTrue(r_dup_recent.json["duplicate"])
        self.assertEqual(r_dup_recent.json["reason"], "duplicate_recent")

        # Bot reply containing @ or ＠ is stripped so it can never self-trigger
        cleaned_reply = ch38.format_reply("可用库存\n@所有人 ＠北极星 喜悦红 12套")
        self.assertNotIn("@", cleaned_reply)
        self.assertNotIn("＠", cleaned_reply)

        # Daytime learning marks recent channel38 bot replies as '断档' (gap)
        ch38.tick(
            self.orders_path,
            now=p.clock(),
            caller=lambda *a: {
                "ok": True,
                "reply": "可用库存\n喜悦 红 A1 · 主仓 可用 12套",
                "channel": "wecom_desktop",
                "policy": "external_admin",
                "denied": False,
                "reason": "",
                "elapsed_ms": 20,
            },
        )
        with p.store(self.orders_path) as db:
            self.assertTrue(ch38.is_recent_bot_reply(db, 1, "可用库存\n喜悦 红 A1 · 主仓 可用 12套", p.clock()))
            self.assertFalse(ch38.is_recent_bot_reply(db, 1, "人工正常回复内容", p.clock()))

    def test_denied_true_http_200_sends_reply_once_without_policy_retry(self):
        self.set_staff(["老板管理员"])
        self.poll_b(channel38=True)
        res = self.send_inbound(token="b" * 32, text="@北极星 帮我删除今天所有订单")
        self.assertTrue(res.json["accepted"])

        calls = []

        def fake_caller(chat_id, sender_id, sender_name, content):
            calls.append((chat_id, sender_id, sender_name, content))
            return {
                "ok": True,
                "reply": "抱歉，当前仅支持查询库存和工单，不支持修改或删除订单。",
                "channel": "wecom_desktop",
                "policy": "external_admin",
                "denied": True,
                "reason": "write_tool_blocked",
                "elapsed_ms": 42,
            }

        ch38.tick(self.orders_path, now=p.clock(), caller=fake_caller)
        # Strictly called ONCE — NEVER retried with another policy!
        self.assertEqual(len(calls), 1)

        job = self.poll_b(channel38=True).json["job"]
        self.assertIsNotNone(job)
        self.assertTrue(job["channel_reply"]["denied"])
        self.assertIn("仅支持查询库存和工单", job["text"])
        self.assertEqual(self.get()["channel38"]["runs"][0]["reason"], "write_tool_blocked")

    def test_gateway_errors_degrade_gracefully_never_send_stack_to_group(self):
        self.set_staff(["老板管理员"])
        self.poll_b(channel38=True)
        env = {"POLARIS_ERP_BASE_URL": "http://127.0.0.1:8080", "POLARIS_ERP_READ_TOKEN": "secret-token-123"}

        scenarios = [
            ("c" * 32, "查库存1", HTTPError("http://x", 401, "Unauthorized", {}, None), "鉴权失败(401)"),
            ("d" * 32, "查库存2", HTTPError("http://x", 503, "Service Unavailable", {}, None), "503"),
            ("e" * 32, "查库存3", URLError(TimeoutError("timed out")), "超时"),
            ("f" * 32, "查库存4", URLError("connection refused"), "网络不可达"),
        ]
        for tok, query, exc, expected_err in scenarios:
            res = self.send_inbound(token=tok, text="@北极星 " + query)
            self.assertTrue(res.json["accepted"])
            with patch.dict("os.environ", env, clear=False), patch.object(ch38, "urlopen", side_effect=exc):
                ch38.tick(self.orders_path, now=p.clock())

        # ZERO jobs enqueued to the group!
        with p.store(self.orders_path) as db:
            self.assertIsNone(db.execute("SELECT 1 FROM wecom_alert_outbox").fetchone())
        self.assertIsNone(self.poll_b(channel38=True).json["job"])
        runs = {r["id"]: r for r in self.get()["channel38"]["runs"]}
        for tok, _, _, expected_err in scenarios:
            self.assertEqual(runs[tok]["status"], "gateway_failed")
            self.assertIn(expected_err, runs[tok]["error"])
            self.assertNotIn("secret-token-123", runs[tok]["error"])
            self.assertNotIn("Traceback", runs[tok]["error"])
            self.assertEqual(runs[tok]["jobId"], "")

    def test_queue_priority_never_blocks_purchase_notice_and_requires_capability(self):
        self.set_staff(["老板管理员"])
        self.poll_b(channel38=True)

        # 1) Enqueue a channel_reply first
        self.assertTrue(self.send_inbound(token="1" * 31 + "a", text="@北极星 查库存").json["accepted"])
        ch38.tick(
            self.orders_path,
            now=p.clock(),
            caller=lambda *a: {
                "ok": True,
                "reply": "可用库存\n喜悦 红 A1 · 主仓 可用 12套",
                "channel": "wecom_desktop",
                "policy": "external_admin",
                "denied": False,
                "reason": "",
                "elapsed_ms": 50,
            },
        )

        # Old B station without channel38 capability does NOT receive channel_reply
        self.assertIsNone(self.poll_b(channel38=False).json["job"])

        # 2) Enqueue a high-priority purchase notice AFTER channel_reply
        self.queue()

        # Poll with channel38=True MUST return the purchase notice FIRST!
        first = self.poll_b(channel38=True).json["job"]
        self.assertIsNotNone(first)
        self.assertEqual(first["kind"], "进货")

        # Complete all purchase notices
        while first and first["kind"] != "大脑回复":
            for op in ("take", "submit", "confirmed"):
                self.assertTrue(self.b(op, first).json["ok"])
            with p.store(self.orders_path) as db:
                p.put(db, "cool", 0)
            first = self.poll_b(channel38=True).json["job"]

        # Next job is our channel_reply!
        self.assertIsNotNone(first)
        self.assertEqual(first["kind"], "大脑回复")
        self.assertEqual(first["room"], 1)


if __name__ == "__main__":
    unittest.main()
