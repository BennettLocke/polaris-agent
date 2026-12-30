"""Unit and integration tests for website/reminder37.py and purchase/discovery25 integration."""

from contextlib import closing
from datetime import datetime
from io import BytesIO
import json
import os
import unittest
from urllib.error import HTTPError, URLError
from unittest.mock import patch

import console
import purchase as p
import reminder37 as r37
import test_purchase


def bj(text):
    return int(datetime.strptime(text, "%Y-%m-%d %H:%M:%S").replace(tzinfo=r37.TZ).timestamp())


def sample_summary(
    *,
    date="2026-12-25",
    today_total=18,
    today_made=11,
    today_unmade=7,
    yesterday_unmade=2,
    older_unmade=1,
    today_items=None,
    yesterday_items=None,
):
    if today_items is None:
        today_items = [
            {
                "id": 100 + i,
                "workflow_no": f"WF20261225{i:03d}",
                "customer_name": f"武夷茶业{i}",
                "goods_name": "半斤岩茶盒",
                "color": "红金",
                "quantity": 500,
                "is_screen_print": i == 2,
                "remark": "局部UV+烫金" if i != 2 else "特白",
                "created_by_name": "张师傅",
                "created_at": f"{date} 10:15:00",
            }
            for i in range(1, today_unmade + 1)
        ]
    if yesterday_items is None:
        yesterday_items = [
            {
                "id": 200 + i,
                "workflow_no": f"WF20261224{i:03d}",
                "customer_name": f"岩茶客户{i}",
                "goods_name": "一斤礼盒",
                "color": "墨绿",
                "quantity": 300,
                "is_screen_print": False,
                "remark": "局部UV",
                "created_by_name": "李师傅",
                "created_at": "2026-12-24 14:00:00",
            }
            for i in range(1, yesterday_unmade + 1)
        ]
    return {
        "ok": True,
        "date": date,
        "generated_at": 1798115400,
        "scope": "all",
        "counts": {
            "today_total": today_total,
            "today_made": today_made,
            "today_unmade": today_unmade,
            "yesterday_unmade": yesterday_unmade,
            "older_unmade": older_unmade,
        },
        "today_unmade_items": today_items,
        "yesterday_unmade_items": yesterday_items,
    }


class Reminder37Tests(unittest.TestCase):
    setUp = test_purchase.Purchases.setUp
    for method in ("get", "post", "b", "queue"):
        locals()[method] = getattr(test_purchase.Purchases, method)

    @property
    def orders_path(self):
        return self.path + ".orders"

    def set_time(self, now):
        with console.transaction(self.path) as q:
            q("UPDATE polaris_device SET seen=?", now)

    def poll_b(self, *, reminder37=True, editor36=True, ops33=False):
        kw = {}
        if editor36:
            kw["editor36"] = True
        if reminder37:
            kw["reminderCycle"] = True
        if ops33:
            kw.update(
                desk="ready",
                current=1,
                cards29=True,
                supplier30=True,
                ops31=True,
                ops33=True,
                health33=dict(v="0.35.3", age=1, pending=0, restarts=0, uptime=120),
            )
        return self.b("poll", **kw)

    def save_config(self, **overrides):
        cur = self.get()["workReminder"]["config"]
        body = {
            "revision": cur["revision"],
            "enabled": cur["enabled"],
            "target_group": cur["target_group"],
            "scope": cur["scope"],
            "max_items": cur["max_items"],
            "day_mode": cur["day_mode"],
            "skip": cur["skip"],
            "slots": cur["slots"],
        }
        body.update(overrides)
        return self.post("reminderSave", **body)

    # 1. Defaults, auth, optimistic locking, and env readiness (no secret leak)
    def test_defaults_env_no_secret_leak_and_auth(self):
        with patch.dict(
            os.environ,
            {
                "POLARIS_ERP_BASE_URL": "https://erp.example.invalid",
                "POLARIS_ERP_READ_TOKEN": "SUPER_SECRET_SHOULD_NEVER_LEAK",
            },
            clear=False,
        ):
            snap = self.get()
        wr = snap["workReminder"]
        cfg = wr["config"]
        self.assertFalse(cfg["enabled"])
        self.assertEqual(cfg["target_group"], "北极星测试群")
        self.assertEqual(cfg["scope"], "all")
        self.assertEqual(cfg["max_items"], 15)
        self.assertEqual(cfg["day_mode"], "daily")
        self.assertEqual(cfg["slots"]["evening"]["time"], "18:00")
        self.assertEqual(cfg["slots"]["night"]["time"], "22:30")
        self.assertEqual(cfg["slots"]["morning"]["time"], "00:00")
        self.assertTrue(all(cfg["slots"][s]["skip_zero"] for s in r37.SLOTS))
        self.assertTrue(wr["env"]["ready"])
        self.assertNotIn("SUPER_SECRET_SHOULD_NEVER_LEAK", json.dumps(snap, ensure_ascii=False))

        # Optimistic lock rejects stale revision
        res = self.save_config(enabled=True)
        self.assertEqual(res.status_code, 200)
        stale = self.post("reminderSave", **dict(cfg, enabled=False))
        self.assertEqual(stale.status_code, 400)

        # Unauthenticated admin call rejected with 403
        unauth = console.create_app(self.path, lambda _: None).test_client()
        self.assertEqual(unauth.post(self.api, json={"op": "reminderSave"}, headers=self.header).status_code, 403)

    # 2. Midnight 00:00 trigger, [00:00, 00:30) grace window, cross-midnight 23:45 -> [23:45, 00:15), and no backfill
    def test_midnight_and_cross_midnight_grace_windows(self):
        # 00:00 slot
        self.assertIsNone(r37.match_window("00:00", bj("2026-12-24 23:59:59")))
        self.assertEqual(r37.match_window("00:00", bj("2026-12-25 00:00:00"))[0], "2026-12-25")
        self.assertEqual(r37.match_window("00:00", bj("2026-12-25 00:29:59"))[0], "2026-12-25")
        self.assertIsNone(r37.match_window("00:00", bj("2026-12-25 00:30:00")))

        # Cross-midnight 23:45 slot -> [23:45, 00:15) keeps biz_date=2026-12-24
        self.assertIsNone(r37.match_window("23:45", bj("2026-12-24 23:44:59")))
        self.assertEqual(r37.match_window("23:45", bj("2026-12-24 23:45:00"))[0], "2026-12-24")
        self.assertEqual(r37.match_window("23:45", bj("2026-12-25 00:14:59"))[0], "2026-12-24")
        self.assertIsNone(r37.match_window("23:45", bj("2026-12-25 00:15:00")))

        # 08:30 slot matches same biz_date as 00:00
        self.assertEqual(r37.match_window("08:30", bj("2026-12-25 08:35:00"))[0], "2026-12-25")

        # Day mode workdays & skip list (2026-12-26 is Saturday, 2026-12-25 is Friday)
        self.assertIsNone(r37.match_window("00:00", bj("2026-12-26 00:05:00"), day_mode="workdays"))
        self.assertEqual(r37.match_window("00:00", bj("2026-12-25 00:05:00"), day_mode="workdays")[0], "2026-12-25")
        self.assertIsNone(r37.match_window("00:00", bj("2026-12-25 00:05:00"), skip=["2026-12-25"]))
        # Cross-midnight skip checks biz_date (2026-12-24), not 2026-12-25
        self.assertIsNone(r37.match_window("23:45", bj("2026-12-25 00:05:00"), skip=["2026-12-24"]))

    # 3. Idempotency across restarts/repeated ticks & midnight morning reminder format
    def test_draft_review_and_explicit_resend(self):
        assert self.save_config(enabled=True).status_code == 200
        now = bj("2026-12-25 00:05:00")
        with patch.object(p, "clock", side_effect=lambda: now):
            self.set_time(now)
            self.poll_b()
            r37.tick(self.orders_path, now, fetcher=lambda *a, **kw: sample_summary(date="2026-12-25"))
            for attempt, delay in enumerate((5, 10, 0)):
                job = self.poll_b().json["job"]
                assert self.b("editorEvent", job, eventId=f"{attempt+1:032x}", kind="draft_ocr_mismatch",
                              phase="E", since=now, attempt=attempt).json["ok"]
                now += delay
                self.set_time(now)
            assert self.poll_b().json["job"] is None
            self.b(editor36=True, qianniu=True)
            assert self.b("qianniu", eventId="a"*64, result="success").json["ok"]
            next_job = self.b(editor36=True, qianniu=True).json["job"]
            assert next_job["room"] == 4 and "qianniu" in next_job
            for op in ("take", "submit", "confirmed"):
                assert self.b(op, next_job).json["ok"]
            now += 31
            self.set_time(now)
            snap = self.get()
            assert snap["workReminder"]["runs"][0]["status"] == "review"
            case = next(x for x in snap["center"]["cases"] if x["jobId"] == job["id"])
            assert case["retry"] and case["problem"]["code"] == "draft_ocr_mismatch"
            assert "北极星测试群" in case["title"] and "UV工单提醒" in case["title"]
            key = dict(id=case["id"], revision=case["revision"])
            preview = self.post("casePreview", **key).json
            assert preview["parts"][0]["text"] == job["text"]
            key["token"] = preview["token"]
            assert self.post("caseRetry", **key).json["ok"]
            assert self.post("caseRetry", **key).status_code == 400
            retry = self.poll_b().json["job"]
            assert retry["id"] != job["id"] and retry["text"] == job["text"]

    def test_idempotency_and_morning_midnight_delivery(self):
        self.assertEqual(self.save_config(enabled=True).status_code, 200)
        now = bj("2026-12-25 00:05:00")
        calls = []

        def fake_fetch(biz_date, scope, limit, **kwargs):
            calls.append((biz_date, scope, limit, kwargs))
            return sample_summary(date=biz_date, yesterday_unmade=2, older_unmade=3)

        with patch.object(p, "clock", return_value=now):
            self.set_time(now)
            self.assertTrue(self.poll_b(reminder37=True).json["ok"])
            r37.tick(self.orders_path, now, fetcher=fake_fetch)
            # Repeat tick (simulating service restart / next 20s poll) must NOT re-fetch or duplicate!
            r37.tick(self.orders_path, now + 20, fetcher=fake_fetch)
            r37.tick(self.orders_path, now + 60, fetcher=fake_fetch)
            snap = self.get()

        self.assertEqual(calls, [("2026-12-25", "all", 20, {"slot": "morning", "morning_time": "00:00"})])
        runs = snap["workReminder"]["runs"]
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]["id"], "uv:2026-12-25:morning:北极星测试群")
        self.assertEqual(runs[0]["status"], "queued")
        self.assertIn("其余 3 单请在「肆计包装」小程序查看", runs[0]["previewText"])
        self.assertIn("【UV工单提醒 · 晨间排产】2026-12-25", runs[0]["previewText"])

        # Complete delivery via B
        with patch.object(p, "clock", return_value=now):
            self.set_time(now)
            job = self.poll_b(reminder37=True).json["job"]
            self.assertEqual(job["kind"], "工作提醒")
            self.assertEqual(job["work_reminder"]["slot"], "morning")
            for op in ("take", "submit", "confirmed"):
                self.assertTrue(self.b(op, job).json["ok"])
        self.assertEqual(self.get()["workReminder"]["runs"][0]["status"], "confirmed")

    # 4. Manual test uses separate uv-test prefix and NEVER blocks formal scheduled run
    def test_manual_test_prefix_does_not_occupy_formal_key(self):
        self.assertEqual(self.save_config(enabled=True).status_code, 200)
        now = bj("2026-12-25 18:02:00")
        with patch.object(p, "clock", return_value=now), patch.object(
            r37, "fetch_summary", return_value=sample_summary(date="2026-12-25", today_unmade=5)
        ):
            self.set_time(now)
            self.poll_b(reminder37=True)
            cfg = self.get()["workReminder"]["config"]
            res = self.post("reminderTest", revision=cfg["revision"], slot="evening")
            self.assertEqual(res.status_code, 200)
            self.assertTrue(res.json["runId"].startswith("uv-test:2026-12-25:evening:北极星测试群:"))
            self.assertIn("（试发）", res.json["text"])
            # Deliver test job so queue is idle again
            job = self.poll_b(reminder37=True).json["job"]
            for op in ("take", "submit", "confirmed"):
                self.assertTrue(self.b(op, job).json["ok"])
            with p.store(self.orders_path) as db:
                p.put(db, "cool", 0)
            # Formal scheduled 18:00 tick STILL runs with its own uv: key!
            r37.tick(self.orders_path, now, fetcher=lambda d, s, l, **kw: sample_summary(date=d, today_unmade=5))

        ids = [r["id"] for r in self.get()["workReminder"]["runs"]]
        self.assertIn("uv:2026-12-25:evening:北极星测试群", ids)
        self.assertTrue(any(i.startswith("uv-test:2026-12-25:evening:北极星测试群:") for i in ids))

    # 5. discovery25 formal "工作群" classification: duty=False, exempt from night duty & daytime insights35
    def test_formal_work_group_exempt_from_duty_and_insights35_and_requires_double_confirm(self):
        now = bj("2026-12-25 10:00:00")
        with patch.object(p, "clock", return_value=now):
            self.set_time(now)
            # First discover the group as a normal customer group
            scan = dict(visible=4, dots=1, other=0, total=1, skipped=0, page=0)
            self.assertEqual(
                self.b("scan25", scan=scan, events=[["UV制作群", "群聊", True, "有未读"]]).status_code,
                200,
            )
            groups = {g["name"]: g for g in self.get()["discovery"]["groups"]}
            self.assertEqual(groups["UV制作群"]["mode"], "客户群")
            self.assertTrue(groups["UV制作群"]["duty"])

            # Bind UV制作群 as formal work reminder group
            res = self.save_config(target_group="UV制作群", enabled=True)
            self.assertEqual(res.status_code, 200)
            wr_cfg = res.json["workReminder"]["config"]
            self.assertTrue(wr_cfg["formal"])
            self.assertFalse(wr_cfg["proved"])
            self.assertEqual(self.get()["workReminder"]["binding"],"pending")
            self.assertEqual(self.get()["workReminder"]["config"]["target_group"],"UV制作群")
            token = wr_cfg["pending"]
            self.assertEqual(len(token), 16)

            # Immediately classified as 工作群, duty=False!
            groups = {g["name"]: g for g in self.get()["discovery"]["groups"]}
            uv = groups["UV制作群"]
            self.assertEqual(uv["mode"], "工作群")
            self.assertFalse(uv["duty"])

            # Duty poll includes pending binding, and UV制作群 is NOT in duty rooms
            poll = self.poll_b(reminder37=True).json
            self.assertEqual(poll["duty"]["bindings"].get("UV制作群"), token)
            self.assertNotIn(uv["room"], poll["duty"]["rooms"])

            # Daytime insights35 observation on 工作群 is rejected (409)
            obs = self.b(
                "observe35",
                room=uv["room"],
                group="UV制作群",
                revision=uv["revision"],
                config=poll["duty"]["learning35"]["revision"],
                events=[["a" * 32, "b" * 32, now, "in", "客户甲", "催单"]],
            )
            self.assertEqual(obs.status_code, 409)

            # Supplier formal bind cannot hijack a formal work reminder group
            self.assertEqual(
                self.post("bind30", base=self.get()["base"], vendor=5, group="UV制作群").status_code,
                400,
            )

            # Manual test BEFORE B proof is rejected
            self.assertEqual(
                self.post("reminderTest", revision=wr_cfg["revision"], slot="evening", confirmFormal=True).status_code,
                400,
            )

            # B verifies UV制作群 with binding token -> pending -> proved
            self.assertEqual(
                self.b("scan25", scan=scan, events=[["UV制作群", "群聊", False, "", token]]).status_code,
                200,
            )
            wr_cfg = self.get()["workReminder"]["config"]
            self.assertTrue(wr_cfg["proved"])
            self.assertEqual(self.get()["workReminder"]["binding"],"verified")
            self.assertEqual(wr_cfg["pending"], "")
            self.assertEqual(wr_cfg["room"], uv["room"])

            # Formal manual test requires confirmFormal=True
            with patch.object(r37, "fetch_summary", return_value=sample_summary(date="2026-12-25")):
                self.assertEqual(
                    self.post("reminderTest", revision=wr_cfg["revision"], slot="evening", confirmFormal=False).status_code,
                    400,
                )
                ok_res = self.post(
                    "reminderTest", revision=wr_cfg["revision"], slot="evening", confirmFormal=True
                )
                self.assertEqual(ok_res.status_code, 200)
                self.assertTrue(ok_res.json["queued"])

    def formal_job(self, now):
        self.set_time(now)
        scan = {"visible": 4, "dots": 1, "other": 0, "total": 1, "skipped": 0, "page": 0}
        self.b("scan25", scan=scan, events=[["UV制作群", "群聊", True, "有未读"]])
        cfg = self.save_config(target_group="UV制作群", enabled=True).json["workReminder"]["config"]
        self.b("scan25", scan=scan, events=[["UV制作群", "群聊", False, "", cfg["pending"]]])
        self.poll_b()
        r37.tick(self.orders_path, now, fetcher=lambda d, *a, **kw: sample_summary(date=d))
        return self.poll_b().json["job"]

    def test_formal_bounded_search(self):
        now = bj("2026-12-25 18:05:00")
        with patch.object(p, "clock", side_effect=lambda: now):
            job = self.formal_job(now)
            for op, delay in zip(("missing", "unresolved", "missing"), (30, 45, 60), strict=True):
                self.assertTrue(self.b(op, job).json["deferred"])
                now += delay - 1
                self.set_time(now)
                self.assertIsNone(self.poll_b().json["job"])
                for blocked in ("checkTake", "take", "missing"):
                    self.assertEqual(self.b(blocked, job).status_code, 409)
                now += 1
                self.assertEqual(self.poll_b().json["job"], job)
            self.assertTrue(self.b("missing", job).json["ok"])
            self.assertIsNone(self.poll_b().json["job"])
            self.assert_lookup_alert(job, now)

    def assert_lookup_alert(self, job, now):
        import sqlite3
        with closing(sqlite3.connect(self.orders_path)) as db, db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM jobs WHERE id=?", (job["id"],)).fetchone()
            self.assertEqual((row["state"], row["grant_at"]), ("lookup_failed", 0))
            self.assertEqual(p.alerts.claim(db, now)[0]["job"], job["id"])
            self.assertIsNone(p.alerts.claim(db, now))

    def test_successful_editor_preflight_disables_search_retry(self):
        now = bj("2026-12-25 18:05:00")
        with patch.object(p, "clock", return_value=now):
            job = self.formal_job(now)
            self.assertTrue(self.b("checkTake", job).json["ok"])
            self.assertTrue(self.b("missing", job).json["ok"])
            self.assert_lookup_alert(job, now)

    def test_multiple_is_terminal(self):
        now = bj("2026-12-25 18:05:00")
        with patch.object(p, "clock", return_value=now):
            job = self.formal_job(now)
            self.assertTrue(self.b("multiple", job).json["ok"])
            self.assert_lookup_alert(job, now)

    def test_search_never_retries_tests_grants_changed_config_or_editor(self):
        now = bj("2026-12-25 18:05:00")
        with patch.object(p, "clock", return_value=now):
            job = self.formal_job(now)
            with p.store(self.orders_path) as db:
                row = dict(db.execute("SELECT * FROM jobs WHERE id=?", (job["id"],)).fetchone())
                task = json.loads(row["data"])
                work = task["work_reminder"]
                for changed, data in (
                    (dict(row, grant_at=now), task), (dict(row, until=now+20), task),
                    (row, dict(task, reminder_revision=999)), (row, dict(task, config=999)), (row, dict(task, work_reminder=dict(work, is_test=True))),
                    (row, dict(task, work_reminder=dict(work, revision=999))),
                ):
                    self.assertFalse(p.assurance.retry(db, changed, data, "missing"))
                db.execute("INSERT INTO editor36(job) VALUES(?)", (job["id"],))
                self.assertFalse(p.assurance.retry(db, row, task, "unresolved"))

    # 6. Purchase notices ALWAYS have higher priority and are never preempted
    def test_purchase_priority_not_preempted(self):
        self.assertEqual(self.save_config(enabled=True).status_code, 200)
        now = bj("2026-12-25 18:05:00")
        with patch.object(p, "clock", return_value=now):
            self.set_time(now)
            self.poll_b(reminder37=True)
            # Queue purchase jobs first (self.queue() uses legacy self.b(), so re-poll with reminder37=True)
            first_purchase = self.queue()
            self.assertEqual(first_purchase["kind"], "进货")
            self.poll_b(reminder37=True)

            # Reminder tick fetches ERP but stays pending_enqueue while purchase jobs are queued
            r37.tick(self.orders_path, now, fetcher=lambda d, s, l, **kw: sample_summary(date=d, today_unmade=4))
            runs = self.get()["workReminder"]["runs"]
            self.assertEqual(runs[0]["status"], "pending_enqueue")
            self.assertEqual(runs[0]["jobId"], "")

            # Even if a work_reminder IS queued and a new purchase arrives, poll returns purchase first
            with p.store(self.orders_path) as db:
                db.execute("UPDATE jobs SET state='cancelled' WHERE state='queued'")
                r37.deliver_pending(db, now)
            self.assertEqual(self.get()["workReminder"]["runs"][0]["status"], "queued")
            # Now add a fresh purchase job while work_reminder is queued
            plan = self.post("preview", **dict(self.fixture, rev=2))
            self.assertEqual(plan.status_code, 200)
            self.assertEqual(
                self.post("create", **dict(self.fixture, rev=2, token=plan.json["token"])).status_code,
                200,
            )
            polled = self.poll_b(reminder37=True).json["job"]
            self.assertEqual(polled["kind"], "进货")

    # 7. Zero-skip, 6-item fold, older backlog line, and sanitization/truncation
    def test_zero_skip_folding_older_backlog_and_sanitization(self):
        self.assertEqual(self.save_config(enabled=True).status_code, 200)
        now = bj("2026-12-25 18:01:00")
        with patch.object(p, "clock", return_value=now):
            self.set_time(now)
            self.poll_b(reminder37=True)
            r37.tick(
                self.orders_path,
                now,
                fetcher=lambda d, s, l, **kw: sample_summary(
                    date=d, today_total=5, today_made=5, today_unmade=0, today_items=[], yesterday_unmade=0, older_unmade=0
                ),
            )
        runs = self.get()["workReminder"]["runs"]
        self.assertEqual(runs[0]["status"], "skipped_zero")
        self.assertEqual(runs[0]["jobId"], "")
        self.assertEqual(self.get()["jobs"], [])

        # Old ERP only supplies yesterday and today details. Never render remarks.
        dirty_items = [
            {
                "id": i,
                "customer_name": "武夷山超级无敌长茶业公司@所有人\n13800138000",
                "goods_name": "半斤岩茶礼盒https://evil.test\t特制版",
                "color": "红金",
                "quantity": 500,
                "is_screen_print": i == 1,
                "remark": "局部UV+烫金\r\n<script>alert(1)</script>",
            }
            for i in range(1, 10)
        ]
        with patch.object(
            r37,
            "fetch_summary",
            return_value=sample_summary(date="2026-12-25", today_unmade=9, today_items=dirty_items),
        ):
            prev = self.post("reminderPreview", slot="night", date="2026-12-25")
        self.assertEqual(prev.status_code, 200)
        text = prev.json["text"]
        lines = text.split("\n")
        self.assertEqual(prev.json["itemCount"], 12)
        self.assertIn("其余 1 单请在「肆计包装」小程序查看", lines)
        self.assertIn("（红金）×500套", lines[4])
        self.assertNotIn("丝印", text)
        for bad in ("@", "13800138000", "http", "<script>", "\r"):
            self.assertNotIn(bad, text)

        # A saved legacy cap does not shorten the 15 detail rows.
        with patch.object(
            r37,
            "fetch_summary",
            return_value=sample_summary(date="2026-12-25", yesterday_unmade=12, older_unmade=4),
        ):
            mprev = self.post("reminderPreview", slot="morning", date="2026-12-25", max_items=10)
        self.assertEqual(mprev.status_code, 200)
        mlines = mprev.json["text"].split("\n")
        self.assertEqual(len(mlines), 21)
        self.assertIn("其余 8 单请在「肆计包装」小程序查看", mlines)
        self.assertTrue(mlines[16].startswith("15. "))

    def test_cycle_preview_and_manual_isolation(self):
        slots = self.get()["workReminder"]["config"]["slots"]
        slots["morning"]["time"] = "08:30"
        self.assertEqual(self.save_config(slots=slots, scope="uv_only").status_code, 200)
        for slot, total, made in (("evening", 4, 0), ("night", 3, 1), ("morning", 1, 3)):
            data = sample_summary()
            data["reminder"] = {
                "slot": slot,
                "unmade_total": total,
                "cycle_made": made,
                "unmade_items": [
                    {
                        "customer_name": "示例客户",
                        "goods_name": "礼盒",
                        "color": "",
                        "quantity": "10.25",
                    },
                    {"customer_name": "乙", "goods_name": "茶盒", "color": "红", "quantity": "10.000"},
                    {"customer_name": "丙", "goods_name": "礼盒", "color": "", "quantity": "5"},
                ][:total],
            }
            with patch.object(r37, "fetch_summary", return_value=data) as fetch:
                prev = self.post("reminderPreview", slot=slot, date="2026-12-25")
                self.assertEqual(prev.json["itemCount"], total)
                fetch.assert_called_once_with(
                    "2026-12-25",
                    "uv_only",
                    20,
                    slot=slot,
                    morning_time="08:30",
                    as_of="2026-12-25T" + slots[slot]["time"] + ":00",
                )
                self.assertFalse(self.get()["workReminder"]["runs"])
                if slot != "evening":
                    self.assertIn("1. 示例客户｜礼盒×10.25套", prev.json["text"])
                if slot == "night":
                    self.assertIn("2. 乙｜茶盒（红）×10套", prev.json["text"])
        with patch.object(r37, "fetch_summary", return_value=data) as fetch:
            trial = self.post("reminderTest", slot="morning", date="2026-12-25", revision=1)
            self.assertTrue(trial.json["runId"].startswith("uv-test:"))
            self.assertEqual(trial.json["text"].replace("（试发）", ""), prev.json["text"])
            self.assertEqual(fetch.call_args.kwargs["morning_time"], "08:30")
            self.assertEqual(len(self.get()["workReminder"]["runs"]), 1)


    def test_cycle_truncation_and_zero_override_old_counts(self):
        for total in (0, 19):
            data = sample_summary()
            data["reminder"] = {
                "slot": "night",
                "unmade_total": total,
                "cycle_made": 3,
                "unmade_items": sample_summary(today_unmade=total)["today_unmade_items"],
            }
            with patch.object(r37, "fetch_summary", return_value=data) as fetch:
                prev = self.post("reminderPreview", slot="night", date="2026-12-25", time="21:15")
                self.assertEqual(fetch.call_args.kwargs["as_of"], "2026-12-25T21:15:00")
                self.assertEqual(prev.json["itemCount"], total)
                self.assertEqual(prev.json["wouldSkipZero"], total == 0)
                if total:
                    self.assertIn("15. 武夷茶业15｜", prev.json["text"])
                    self.assertNotIn("16. ", prev.json["text"])
                    self.assertIn("其余 4 单请在「肆计包装」小程序查看", prev.json["text"])
                else:
                    self.assertIn("当前暂无待制作未完成工单，辛苦啦！", prev.json["text"])
                    self.assertNotIn("明细", prev.json["text"])


    def test_cycle_http_precedence_and_validation(self):
        env = {"POLARIS_ERP_BASE_URL": "https://erp.example.invalid", "POLARIS_ERP_READ_TOKEN": "test"}

        def fetch(r):
            data = {"ok": True, "counts": None, "reminder": r}
            with patch.object(r37, "urlopen", return_value=BytesIO(json.dumps(data).encode())):
                return r37.fetch_summary("2026-12-25", env=env, slot="morning", morning_time="08:30")

        r = {"slot": "morning", "unmade_total": 0, "cycle_made": 3, "unmade_items": []}
        self.assertEqual(fetch(r)["reminder"], r)
        for invalid in (
            None,
            r | {"slot": "night"},
            r | {"cycle_made": True},
            r | {"unmade_total": -1},
        ):
            with self.assertRaises(ValueError):
                fetch(invalid)

    # 8. ERP failure retries twice with backoff inside 30-min window, then marks erp_failed, never sends empty msg
    def test_erp_failure_backoff_retries_twice_and_never_sends(self):
        self.assertEqual(self.save_config(enabled=True).status_code, 200)
        t0 = bj("2026-12-25 22:30:00")
        attempts = []

        def broken_fetch(biz_date, scope, limit, **kwargs):
            attempts.append((biz_date, scope))
            raise ValueError("ERP接口请求超时")

        # Attempt 1 at 22:30:00 -> erp_retrying, next_retry_at = t0 + 60
        r37.tick(self.orders_path, t0, fetcher=broken_fetch)
        run = self.get()["workReminder"]["runs"][0]
        self.assertEqual((run["status"], run["attempts"]), ("erp_retrying", 1))
        self.assertEqual(run["nextRetryAt"], t0 + 60)

        # Before backoff due (t0 + 30) -> does not retry yet
        r37.tick(self.orders_path, t0 + 30, fetcher=broken_fetch)
        self.assertEqual(len(attempts), 1)

        # Attempt 2 (retry #1) at t0 + 60 -> erp_retrying, next_retry_at = t0 + 60 + 180
        r37.tick(self.orders_path, t0 + 60, fetcher=broken_fetch)
        run = self.get()["workReminder"]["runs"][0]
        self.assertEqual((run["status"], run["attempts"]), ("erp_retrying", 2))
        self.assertEqual(run["nextRetryAt"], t0 + 240)

        # Attempt 3 (retry #2) at t0 + 240 -> erp_failed (final)
        r37.tick(self.orders_path, t0 + 240, fetcher=broken_fetch)
        run = self.get()["workReminder"]["runs"][0]
        self.assertEqual((run["status"], run["attempts"]), ("erp_failed", 3))
        self.assertIn("超时", run["error"])
        self.assertEqual(run["jobId"], "")
        self.assertEqual(self.get()["jobs"], [])

        # Subsequent ticks inside window do NOT retry further
        r37.tick(self.orders_path, t0 + 600, fetcher=broken_fetch)
        self.assertEqual(len(attempts), 3)

    # 9. fetch_summary HTTP contract, header auth, timeout, and error normalization
    def test_fetch_summary_http_contract(self):
        env = {
            "POLARIS_ERP_BASE_URL": "https://erp.example.invalid",
            "POLARIS_ERP_READ_TOKEN": "tok-abc",
        }
        seen = {}

        def fake_urlopen(req, timeout):
            seen["url"] = req.full_url
            seen["headers"] = dict(req.header_items())
            seen["timeout"] = timeout
            return BytesIO(json.dumps(sample_summary()).encode("utf-8"))

        with patch.object(r37, "urlopen", side_effect=fake_urlopen):
            out = r37.fetch_summary("2026-12-25", "all", 20, env=env, slot="night", morning_time="09:00", as_of="2026-12-25T22:30:00")
        self.assertTrue(out["ok"])
        self.assertIn("/api/workflow/orders/uv-reminder-summary?", seen["url"])
        self.assertIn("date=2026-12-25", seen["url"])
        self.assertIn("scope=all", seen["url"])
        self.assertIn("slot=night", seen["url"])
        self.assertIn("morning_time=09%3A00", seen["url"])
        self.assertIn("as_of=2026-12-25T22%3A30%3A00", seen["url"])
        self.assertEqual(seen["headers"].get("X-sj-agent-token"), "tok-abc")
        self.assertLessEqual(seen["timeout"], 5)

        # ok != true rejected
        with patch.object(r37, "urlopen", return_value=BytesIO(b'{"ok":false}')):
            with self.assertRaises(ValueError):
                r37.fetch_summary("2026-12-25", "all", 20, env=env, slot="night", morning_time="09:00", as_of="2026-12-25T22:30:00")

        # HTTP 500 / 401 / timeout normalized without leaking token
        for err in (
            HTTPError("https://erp.example.invalid", 401, "Unauthorized", {}, None),
            HTTPError("https://erp.example.invalid", 502, "Bad Gateway", {}, None),
            URLError(TimeoutError("timed out")),
        ):
            with patch.object(r37, "urlopen", side_effect=err):
                with self.assertRaises(ValueError) as ctx:
                    r37.fetch_summary("2026-12-25", "all", 20, env=env, slot="night", morning_time="09:00", as_of="2026-12-25T22:30:00")
                self.assertNotIn("tok-abc", str(ctx.exception))

    # 10. reminder37 capability negotiation: legacy B never pulls work_reminder
    def test_reminder37_capability_negotiation(self):
        self.assertEqual(self.save_config(enabled=True).status_code, 200)
        now = bj("2026-12-25 18:05:00")
        with patch.object(p, "clock", return_value=now):
            self.set_time(now)
            # The previous client can still poll, but cannot receive the new payload.
            legacy_reply = self.b("poll", editor36=True, reminder37=True).json
            self.assertTrue(legacy_reply["reminderCycle"])
            r37.tick(self.orders_path, now, fetcher=lambda d, s, l, **kw: sample_summary(date=d, today_unmade=3))
            self.assertEqual(self.get()["workReminder"]["runs"][0]["status"], "pending_enqueue")
            self.assertIsNone(self.poll_b(reminder37=False).json["job"])

            # Upgraded B polls WITH reminderCycle=True -> tick enqueues and B receives job
            self.assertTrue(self.poll_b(reminder37=True).json["ok"])
            r37.tick(self.orders_path, now, fetcher=lambda d, s, l, **kw: sample_summary(date=d, today_unmade=3))
            self.assertEqual(self.get()["workReminder"]["runs"][0]["status"], "queued")

            # Legacy B STILL cannot poll an already-queued work_reminder job!
            self.assertIsNone(self.poll_b(reminder37=False).json["job"])

            # Upgraded B receives the work_reminder job!
            job = self.poll_b(reminder37=True).json["job"]
            self.assertIsNotNone(job)
            self.assertEqual(job["kind"], "工作提醒")


if __name__ == "__main__":
    unittest.main()
