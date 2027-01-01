"""Offline notification-center and worker integration with a synthetic ERP."""
from io import BytesIO
import json
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import purchase as p
import bag_reminder as bag
import test_reminder37 as uv
from contract22 import ROOMS, validate


def summary(slot="night", total=2):
    rows = [dict(customer_name="示例茶庄", goods_name="礼盒", color="墨绿", quantity="120"),
            dict(customer_name="山水茶行", quantity="60只", delivery="待配送")]
    return dict(ok=True, date="2026-12-25", scope="bag_only",
                reminder=dict(slot=slot, unmade_total=total, cycle_made=3,
                              unmade_items=(rows * 10)[:total]))


class BagReminder(unittest.TestCase):
    for method in ("setUp", "get", "post", "b", "orders_path", "set_time", "save_config", "poll_b"):
        locals()[method] = getattr(uv.Reminder37Tests, method)

    def save(self, **changes):
        cfg = self.get()["bagReminder"]["config"]
        return self.post("bagReminderSave", **dict(cfg, **changes))

    def test_defaults_preview_and_template(self):
        self.assertEqual(bag.format_item(dict(quantity="30.00 PCS"))["qty"], "30PCS")
        before = self.get()["workReminder"]
        cfg = self.get()["bagReminder"]["config"]
        self.assertEqual((cfg["enabled"], cfg["target_group"], cfg["scope"]), (False, "", "bag_only"))
        self.assertEqual(self.save(enabled=True).status_code, 400)
        self.assertEqual(self.save(scope="all").status_code, 400)
        self.assertEqual(self.post("bagReminderTest", revision=0).status_code, 400)
        fetch = Mock()
        bag.tick(self.orders_path, fetcher=fetch)
        fetch.assert_not_called()
        for slot, title in zip(("evening", "night", "morning"), ("傍晚", "晚间清单", "晨间排产")):
            with patch.object(bag, "fetch_summary", return_value=summary(slot, 18)) as fetch:
                result = self.post("bagReminderPreview", slot=slot, date="2026-12-25").json
            fetch.assert_called_once_with("2026-12-25", "bag_only", slot=slot, morning_time="00:00",
                                          as_of="2026-12-25T" + cfg["slots"][slot]["time"] + ":00")
            self.assertEqual(result["itemCount"], 18)
            text = result["text"]
            self.assertTrue(text.startswith(f"【提袋丝印工单提醒 · {title}】2026-12-25"))
            self.assertIn("「肆计包装」小程序", text)
            self.assertNotRegex(text, "配送|礼盒|（）|只个|16\\. ")
            if slot == "evening":
                self.assertIn("本轮已完成 3 单", text)
                self.assertNotIn("示例茶庄", text)
            else:
                self.assertIn("1. 示例茶庄（墨绿）×120个\n2. 山水茶行×60只", text)
                self.assertIn("15. 示例茶庄（墨绿）×120个\n其余 3 单", text)
            if slot == "morning":
                self.assertIn("早上好！上一轮共已完成 3 单", text)
                self.assertIn("请按排期安排提袋丝印", text)
        self.assertEqual(self.get()["workReminder"], before)
        self.assertFalse(self.get()["bagReminder"]["runs"])

    def test_schedule_capability_and_isolation(self):
        now = uv.bj("2026-12-25 22:31:00")
        with patch.object(p, "clock", return_value=now):
            self.set_time(now)
            self.assertEqual(self.save(enabled=True, target_group=ROOMS[0]).status_code, 200)
            legacy = self.b(reminderCycle=True).json
            self.assertTrue(legacy["bagSilkscreenReminder"])
            fetch = Mock(return_value=summary())
            bag.tick(self.orders_path, now, fetch)
            self.assertEqual(self.get()["bagReminder"]["runs"][0]["status"], "pending_enqueue")
            self.b(bagSilkscreenReminder=True)
            bag.tick(self.orders_path, now, fetch)
            fetch.assert_called_once_with("2026-12-25", "bag_only", slot="night", morning_time="00:00")
            self.assertEqual(self.get()["bagReminder"]["runs"][0]["status"], "queued")
            self.assertIsNone(self.b(reminderCycle=True).json["job"])
            self.assertEqual(self.save_config(target_group=ROOMS[1]).status_code, 200)
            job = self.b(bagSilkscreenReminder=True).json["job"]
            self.assertTrue(validate(job)["work_reminder"]["bag_silkscreen"])
            with self.assertRaises(ValueError):
                validate(dict(job, text=job["text"] + "附言"))
            with p.store(self.orders_path) as db:
                row = db.execute("SELECT * FROM jobs WHERE id=?", (job["id"],)).fetchone()
                p.transition(db, row, "confirmed")
            self.assertEqual(self.get()["bagReminder"]["runs"][0]["status"], "confirmed")
            self.assertFalse(self.get()["workReminder"]["runs"])

    def test_backoff_does_not_block_silkscreen_or_daily(self):
        now = uv.bj("2026-12-25 22:31:00")
        with patch.object(p, "clock", side_effect=lambda: now):
            self.set_time(now)
            self.assertEqual(self.save(enabled=True, target_group=ROOMS[1]).status_code, 200)
            a = uv.Reminder37Tests.formal_job(self, now)
            self.assertTrue(self.b("unresolved", a).json["deferred"])
            self.poll_b(ops33=True)
            with p.store(self.orders_path) as db:
                counts = dict(day="2026-12-25", sent=2, waiting=0, failed=0, missing=0, mismatch=0, duplicate=0)
                p.assurance.queue_report(db, "daily-1", "进货日报", counts, now)
                for _ in range(2):
                    p.assurance.deliver_reports(db, now)
                self.assertEqual(db.execute("SELECT count(*) FROM jobs WHERE ord='daily-1'").fetchone()[0], 1)
            daily = self.poll_b(ops33=True).json["job"]
            self.assertEqual(daily["kind"], "进货日报")
            self.assertTrue(self.b("missing", daily).json["deferred"])
            caps = dict(editor36=True, bagSilkscreenReminder=True, reminderCycle=True)
            self.b(**caps)
            fetch = Mock(return_value=summary())
            for _ in range(2):
                bag.tick(self.orders_path, now, fetch)
            self.assertEqual(fetch.call_count, 1)
            b = self.b(**caps).json["job"]
            self.assertNotEqual(a["room"], b["room"])
            self.assertTrue(b["work_reminder"]["bag_silkscreen"])
            for op in ("checkTake", "take", "checkSubmit", "submit", "confirmed"):
                self.assertTrue(self.b(op, b).json["ok"], op)
                if op == "take":
                    self.assertEqual(self.b(**caps).json["reason"], "busy")
            self.assertEqual(self.get()["bagReminder"]["runs"][0]["status"], "confirmed")
            with p.store(self.orders_path) as db:
                self.assertEqual(db.execute("SELECT grant_at FROM jobs WHERE id=?", (a["id"],)).fetchone()[0], 0)
            now += 31
            self.set_time(now)
            self.assertEqual(self.b(**caps).json["job"]["id"], a["id"])

    def test_test_keys_and_uv_queue(self):
        self.b(reminderCycle=True)
        with patch.object(p.reminder, "fetch_summary", return_value=uv.sample_summary()):
            uv_test = self.post("reminderTest", revision=0, slot="night").json
        self.assertTrue(uv_test["runId"].startswith("uv-test:"))
        self.assertEqual(self.save(target_group=ROOMS[0]).status_code, 200)
        self.assertEqual(self.b(reminderCycle=True).json["job"]["id"], uv_test["jobId"])
        with patch.object(bag, "fetch_summary", return_value=summary()):
            result = self.post("bagReminderTest", revision=1, slot="night").json
        self.assertTrue(result["runId"].startswith("bag-silkscreen-test:"))
        self.assertIn("（试发）", result["text"])
        self.assertFalse(result["queued"])
        self.assertEqual(len(self.get()["workReminder"]["runs"]), 1)

    def test_rebind_cancels_only_bag_and_records_bad_quantity(self):
        self.save(target_group=ROOMS[0])
        self.b(bagSilkscreenReminder=True)
        bad = summary()
        bad["reminder"]["unmade_items"][0]["quantity"] = "120个\n@所有人"
        with patch.object(bag, "fetch_summary", return_value=bad):
            self.assertEqual(self.post("bagReminderTest", revision=1, slot="night").status_code, 400)
        self.assertEqual(self.get()["bagReminder"]["runs"][0]["status"], "erp_failed")
        with patch.object(bag, "fetch_summary", return_value=summary()):
            result = self.post("bagReminderTest", revision=1, slot="night").json
        self.assertTrue(result["queued"])
        self.save(target_group=ROOMS[1])
        self.assertIsNone(self.b(bagSilkscreenReminder=True).json["job"])
        self.assertEqual(self.get()["bagReminder"]["runs"][0]["status"], "cancelled")

    def test_binding(self):
        name = "提袋丝印制作群"
        cfg = self.save(target_group=name).json["bagReminder"]["config"]
        token = self.b().json["duty"]["bindings"][name]
        self.assertEqual(cfg["pending"], token)
        self.assertEqual(self.post("bagReminderTest", revision=1, confirmFormal=True).status_code, 400)
        scan = dict(visible=4, dots=1, other=0, total=1, skipped=0, page=0)
        self.b("scan25", scan=scan, events=[[name, "群聊", False, "", token]])
        self.assertEqual(self.get()["bagReminder"]["binding"], "verified")
        self.assertEqual(self.post("bagReminderTest", revision=1).status_code, 400)
        self.assertEqual(self.post("bind30", base=self.get()["base"], vendor=5, group=name).status_code, 400)

    def test_zero_and_retry(self):
        self.save(enabled=True, target_group=ROOMS[0])
        for slot, time in (("evening", "18:01"), ("night", "22:31"), ("morning", "00:01")):
            now = uv.bj("2026-12-25 " + time + ":00")
            bag.tick(self.orders_path, now, Mock(return_value=summary(slot, 0)))
        runs = self.get()["bagReminder"]["runs"]
        self.assertEqual(len(runs), 3)
        self.assertTrue(all(r["status"] == "skipped_zero" and not r["jobId"] for r in runs))
        now = uv.bj("2026-12-26 18:01:00")
        fetch = Mock(side_effect=ValueError("ERP鉴权失败(401)"))
        for delay in (0, 20, 60, 240):
            bag.tick(self.orders_path, now + delay, fetch)
        self.assertEqual(fetch.call_count, 3)
        self.assertEqual(self.get()["bagReminder"]["runs"][0]["status"], "erp_failed")

    def test_erp(self):
        env = dict(POLARIS_ERP_BASE_URL="https://example.invalid", SJAGENT_AGENT_READ_TOKEN="secret")
        def fetch(**kw):
            return bag.fetch_summary("2026-12-25", env=env, slot="night", morning_time="08:30", **kw)
        for cutoff in (None, "2026-12-25T22:30:00"):
            with patch.object(bag, "urlopen", return_value=BytesIO(json.dumps(summary()).encode())) as call:
                self.assertEqual(fetch(as_of=cutoff), summary())
            req = call.call_args.args[0]
            url = urlsplit(req.full_url)
            self.assertEqual(url.path, "/api/workflow/orders/bag-silkscreen-reminder-summary")
            self.assertEqual(req.get_header("X-sj-agent-token"), "secret")
            params = dict(scope=["bag_only"], slot=["night"], morning_time=["08:30"])
            if cutoff:
                params.update(as_of=[cutoff], date=["2026-12-25"])
            self.assertEqual(parse_qs(url.query), params)
        for code in (400, 401, 500):
            with patch.object(bag, "urlopen", side_effect=HTTPError("", code, "secret", {}, None)):
                with self.assertRaisesRegex(ValueError, str(code)) as err:
                    fetch()
                self.assertNotIn("secret", str(err.exception))
        for data in (dict(ok=False), dict(summary(), scope="all"), summary("morning"), summary(total=True)):
            with patch.object(bag, "urlopen", return_value=BytesIO(json.dumps(data).encode())):
                with self.assertRaises(ValueError):
                    fetch()
