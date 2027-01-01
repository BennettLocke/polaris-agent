import json
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch
import test_purchase
import purchase as p
import feishu_alert as alerts


class Editor(unittest.TestCase):
    setUp = test_purchase.Purchases.setUp
    for method in ("get", "post", "b", "queue", "setup_pilot", "grouped29"):
        locals()[method] = getattr(test_purchase.Purchases, method)

    def busy(self, job, attempt=0, kind="editor_busy", phase="sample", **kw):
        return self.b("editorEvent", job, eventId=f"{attempt+1:032x}", kind=kind,
                      phase=phase, since=p.clock(), attempt=attempt, **kw)

    def advance(self, now):
        with test_purchase.console.transaction(self.path) as q:
            q("UPDATE polaris_device SET seen=?",now)
        self.b(editor36=True)

    def test_draft_failure_streak_skips_without_blocking_next_job(self):
        job = self.queue()
        now = p.clock()
        with patch.object(p, "clock", side_effect=lambda: now):
            for attempt, delay in enumerate((5, 10, 15, 30, 0)):
                self.advance(now)
                kind = "editor_busy" if attempt == 1 else "draft_ocr_mismatch"
                for _ in range(2):
                    assert self.busy(job, attempt, kind, "E").json["ok"]
                row = next(j for j in self.get()["jobs"] if j["id"] == job["id"])
                assert row["editorKind"] == kind
                assert row["state"] == ("queued" if delay else "review")
                now += delay
            assert row["reason"] == row["problem"]["title"] == p.DRAFT_SKIPPED
            cases = [x for x in self.get()["center"]["cases"] if x["jobId"] == job["id"]]
            assert len(cases) == 1 and cases[0]["reason"] == p.DRAFT_SKIPPED
            other = self.b(editor36=True).json["job"]
            assert other["id"] != job["id"]
            for op in ("take", "submit", "confirmed"):
                assert self.b(op, other).json["ok"]
            assert self.post("batchComplete", job_ids=[job["id"]]).json["completed"] == 1

    def test_pregrant_failures_and_ledger_conflict_release_the_queue(self):
        job = self.queue()
        now = p.clock()
        with patch.object(p, "clock", side_effect=lambda: now):
            for attempt, delay in enumerate((5, 10, 0)):
                self.advance(now)
                assert self.busy(job, attempt, "send_failed", "E").json["ok"]
                assert self.b(editor36=True).json["job"]["id"] != job["id"]
                now += delay
            conflict = self.b(editor36=True).json["job"]
            assert self.b("editorEvent", conflict, kind="ledger_conflict", phase="E", eventId="c"*32, attempt=0, since=now).json["ok"]
            other = self.b(editor36=True).json["job"]
            for bad in (job, conflict):
                self.assertNotEqual(other["id"], bad["id"])
                with p.store(self.path+".orders") as db:
                    row = db.execute("SELECT state,grant_at FROM jobs WHERE id=?", (bad["id"],)).fetchone()
                    self.assertEqual(tuple(row), ("review", 0))
            for op in ("take","submit","confirmed"):
                self.assertTrue(self.b(op,other).json["ok"])

    def test_watchdog_dedup_and_privacy(self):
        event=dict(room=4,state="busy",code="busy",duration_sec=180,failures=0,
                   summary="客户端持续停滞，请复核")
        def poll(**kw):
            return self.b(desk="busy",current=4,watchdog=dict(event,**kw))
        for bad in (dict(room=0),dict(duration_sec=179),dict(summary="private"),dict(text="private")):
            assert poll(**bad).status_code==409
        assert poll().json["watchdogAck"] and poll().json["watchdogAck"]
        assert poll(state="failed",code="draft_ocr_mismatch",failures=2,
                    summary="发送连续失败，请复核").json["watchdogAck"]
        with p.store(self.path+".orders") as db:
            history=p.assurance.snapshot(db)["watchdog"]
            assert [r["state"] for r in history]==["failed","busy"]
            assert not db.execute("SELECT * FROM jobs").fetchall()

    def test_skip_deadline_and_privacy(self):
        job=self.queue()
        self.assertEqual(self.busy(job).status_code,409)
        self.b(editor36=True)
        self.assertGreaterEqual(self.busy(job, draft="x").status_code,400)
        now=p.clock()
        # Fast backoff ladder: (5, 10, 15, 30) capped at 30s, up to 600s deadline.
        expected_delays = (5, 10, 15) + (30,) * 19
        self.assertEqual(sum(expected_delays), 600)
        with patch.object(p,"clock",side_effect=lambda:now):
            for attempt,delay in enumerate(expected_delays):
                self.advance(now)
                self.assertTrue(self.busy(job,attempt).json["ok"])
                # Duplicate eventId is idempotent.
                self.assertTrue(self.busy(job,attempt).json["ok"])
                polled=self.b(editor36=True).json
                self.assertNotEqual(polled["job"]["id"],job["id"])
                self.assertTrue(polled["hasPending"])
                self.assertEqual(self.b("take",job,attempt=attempt+1).status_code,409)
                with p.store(self.path+".orders") as db:
                    row=db.execute("SELECT * FROM editor36").fetchone()
                    self.assertEqual(row["due"],now+delay)
                    self.assertEqual(row["attempt"],attempt+1)
                    self.assertEqual(row["kind"],"editor_busy")
                now+=delay
            self.advance(now)
            snap=next(j for j in self.get()["jobs"] if j["id"]==job["id"])
            self.assertEqual(snap["state"],"review")
            self.assertEqual(snap["editorAttempt"],len(expected_delays))
            self.assertEqual(snap["editorKind"],"editor_busy")

    def test_fine_grained_fault_codes_and_snapshot(self):
        job = self.queue()
        # Cancel sibling job so we can also verify hasPending=True when job is None during backoff.
        for j in self.get()["jobs"]:
            if j["id"] != job["id"] and j["state"] == "queued":
                self.assertEqual(self.post("cancel", id=j["id"]).status_code, 200)
        self.b(editor36=True)
        now = p.clock()
        cases = (
            (0, 5, "wecom_restore_failed", "restore", "企微窗口恢复失败，等待复查"),
            (1, 10, "composer_not_visible", "restore", "未检测到输入框，等待复查"),
            (2, 15, "editor_clear_failed", "sample", "输入框清空失败，等待复查"),
        )
        with patch.object(p, "clock", side_effect=lambda: now):
            for attempt, delay, kind, phase, expected_reason in cases:
                self.advance(now)
                self.assertTrue(self.busy(job, attempt, kind=kind, phase=phase).json["ok"])
                polled = self.b(editor36=True).json
                self.assertIsNone(polled["job"])
                self.assertTrue(polled["hasPending"])
                row = next(j for j in self.get()["jobs"] if j["id"] == job["id"])
                self.assertEqual(row["state"], "queued")
                self.assertEqual(row["reason"], expected_reason)
                self.assertEqual(row["editorKind"], kind)
                self.assertEqual(row["editorAttempt"], attempt + 1)
                self.assertEqual(row["editorDue"], now + delay)
                now += delay

    def test_grant_isolated_once_and_next_job_can_send(self):
        job = self.queue()
        now = p.clock()
        with patch.object(p, "clock", side_effect=lambda: now):
            self.advance(now)
            for op in ("checkTake", "take", "checkSubmit", "submit"):
                self.assertTrue(self.b(op, job).json["ok"])
            for _ in range(2):
                self.assertTrue(self.busy(job, kind="ambiguous", phase="V").json["ok"])
                self.assertEqual(self.b("uncertain", job).json["isolated"], job["id"])
            with p.store(self.path + ".orders") as db:
                row = db.execute("SELECT * FROM jobs WHERE id=?", (job["id"],)).fetchone()
                self.assertEqual((row["state"], row["grant_at"]), ("review", now))
                # Simulate an old installation interrupted while queued with a grant.
                db.execute("UPDATE jobs SET state='queued' WHERE id=?", (job["id"],))
            now += 31
            self.advance(now)
            for op in ("checkTake", "take", "checkSubmit", "submit"):
                self.assertEqual(self.b(op, job).status_code, 409)
            other = self.b(editor36=True).json["job"]
            self.assertNotEqual(other["id"], job["id"])
            for op in ("take", "submit", "confirmed"):
                self.assertTrue(self.b(op, other).json["ok"])
            with closing(sqlite3.connect(self.path + ".orders")) as db, db:
                db.row_factory = sqlite3.Row
                api = Mock()
                api.card.return_value = "mid"
                self.assertTrue(alerts.tick(db, api, now))
                self.assertFalse(alerts.tick(db, api, now))
                api.card.assert_called_once()

    def test_verification_failures_are_distinct_and_never_resubmitted(self):
        job = self.queue()
        for op in ("take", "submit"):
            self.assertTrue(self.b(op, job).json["ok"])
        with p.store(self.path+".orders") as db:
            request = {k: job[k] for k in ("id", "room", "tag")}
            for failure, reason in p.DELIVERY_FAILURES.items():
                with self.subTest(failure=failure):
                    db.execute("SAVEPOINT submitted")
                    ack = p.device(db, dict(request, op="uncertain", failure=failure), None)
                    self.assertEqual(ack["isolated"], job["id"])
                    with self.assertRaises(ValueError):
                        p.device(db, dict(request, op="submit"), None)
                    row = db.execute("SELECT state,reason FROM jobs WHERE id=?", (job["id"],)).fetchone()
                    self.assertEqual(tuple(row), ("review", reason))
                    db.execute("ROLLBACK TO submitted")
                    db.execute("RELEASE submitted")

    def test_red_alert_immediate_review_and_dedup(self):
        job = self.queue()
        for op in ("take", "submit"):
            self.assertTrue(self.b(op, job).json["ok"])
        self.assertEqual(self.b("uncertain", job, failure="private").status_code, 409)
        for _ in range(2):
            self.assertEqual(self.b("uncertain", job, failure="red_alert").json["isolated"], job["id"])
        with closing(sqlite3.connect(self.path + ".orders")) as db, db:
            db.row_factory = sqlite3.Row
            api = Mock()
            api.card.return_value = "mid"
            self.assertTrue(alerts.tick(db, api, p.clock()))
            self.assertIn("红色发送失败", api.card.call_args.args[2])
            self.assertFalse(alerts.tick(db, api, p.clock()))

    def test_protected_poll_alert_once_until_recovery(self):
        with p.store(self.path + ".orders") as db:
            for now in (100, 105):
                alerts.protection(db, True, now)
            self.assertEqual(db.execute("SELECT count(*) FROM feishu_incidents").fetchone()[0], 1)
            alerts.protection(db, False, 106)
            self.assertEqual(db.execute("SELECT closed FROM feishu_incidents").fetchone()[0], 106)

    def test_healed_never_creates_feishu_incident(self):
        job = self.queue()
        self.b(editor36=True)
        self.assertTrue(self.busy(job, 0, kind="healed").json["ok"])
        with p.store(self.path + ".orders") as db:
            self.assertIsNone(db.execute("SELECT * FROM editor36 WHERE job=?", (job["id"],)).fetchone())

    def test_cutoff_and_review(self):
        job=self.queue()
        self.b(editor36=True)
        with p.store(self.path+".orders") as db:
            db.execute("UPDATE jobs SET until=? WHERE id=?",(p.clock()+24,job["id"]))
        self.assertTrue(self.busy(job).json["ok"])
        self.assertEqual(self.b("take",job).status_code,409)

    def test_merged_manual(self):
        job=self.grouped29()
        row=next(j for j in self.get()["jobs"] if j["id"]==job["id"])
        args={k:job[k] for k in ("id","tag","room")}
        args.update(rev=row["rev"],state="queued")
        self.assertEqual(self.post("manualSent",**dict(args,tag="bad")).status_code,400)
        self.assertEqual(self.post("manualSent",**args).status_code,200)
        self.assertEqual(self.post("manualSent",**args).status_code,400)
        self.assertEqual(self.b("take",job).status_code,409)
        with p.store(self.path+".orders") as db:
            self.assertEqual(db.execute("SELECT count(*) FROM parallel_run WHERE reason='已人工发送'").fetchone()[0],2)

    def test_concurrent_take_and_manual(self):
        job=self.queue()
        args={k:job[k] for k in ("id","room","tag")}
        def run(op):
            try:
                with p.store(self.path+".orders") as db:
                    if op=="take":
                        return p.device(db,dict(args,op=op),lambda _: (p.source(None,p.DEMO),{}))["ok"]
                    p.manual_sent(db,dict(args,rev=1,state="queued"),9)
                    return True
            except ValueError:
                return False
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(run,["take","manual"])),1)
        with p.store(self.path+".orders") as db:
            row=db.execute("SELECT * FROM jobs WHERE id=?",(job["id"],)).fetchone()
            self.assertIn(row["state"],("reserved","cancelled"))
            self.assertFalse(row["grant_at"])

    def test_freeze_and_stop(self):
        job=self.queue()
        self.b(editor36=True)
        self.assertTrue(self.b("checkTake",job).json["ok"])
        self.assertTrue(self.b("take",job).json["ok"])
        args={k:job[k] for k in ("id","room","tag")}
        self.assertEqual(self.post("manualSent",**args,rev=1,state="reserved").status_code,200)
        self.assertFalse(self.b("checkSubmit",job).json["ok"])
        self.assertEqual(self.b("submit",job).status_code,409)
        self.assertEqual(self.post("manualSent",**args,rev=1,state="review").status_code,200)

    def test_suspected_and_manual_stop(self):
        job=self.queue()
        self.b(editor36=True)
        self.assertTrue(self.busy(job,kind="suspected").json["ok"])
        self.assertEqual(self.post("verified",id=job["id"]).status_code,200)
        with p.store(self.path+".orders") as db:
            self.assertTrue(db.execute("SELECT closed FROM editor36").fetchone()[0])


class Escalation(unittest.TestCase):
    def setUp(self):
        self.db=db=sqlite3.connect(":memory:")
        db.row_factory=sqlite3.Row
        self.addCleanup(db.close)
        alerts.init(db)
        db.execute("CREATE TABLE jobs(id,state,data,ord)")
        db.execute("""INSERT INTO jobs VALUES('j','review','{"room":1,"ref":"42"}','doc')""")
        db.execute("INSERT INTO editor36(job,since,station,kind) VALUES('j',100,'site','suspected')")
        db.execute("INSERT INTO editor_events36 VALUES('e','j','suspected','E',100)")
        db.commit()
        self.api=Mock()
        self.api.card.side_effect=["first","last"]

    def tick(self,t):
        return alerts.tick(self.db,self.api,100+t)

    def test_levels(self):
        for t,expected in ((299,False),(300,True),(301,False),(899,False),(900,True),
                           (1799,False),(1800,True),(1800,True),(3600,False)):
            self.assertEqual(self.tick(t),expected)
        self.assertEqual(self.api.card.call_count,2)
        level,summary=self.api.card.call_args_list[0].args[1:]
        title=self.api.card.call_args_list[0].kwargs["title"]
        self.assertEqual(level,"L1")
        self.assertEqual(title,"L1 · 进货通知异常待核对")
        for part in ("任务：进货通知","疑似已人工发送","站点：site","群：1","doc / 42","持续：5 分钟"):
            self.assertIn(part,summary)
        self.assertEqual(self.api.card.call_args_list[1].args[1],"L3")
        self.assertEqual(self.api.card.call_args_list[1].kwargs["title"],"L3 · 进货通知异常待核对")
        self.assertNotIn("草稿正文",summary)
        self.assertEqual([c.args[0] for c in self.api.sms.call_args_list],["first","last"])
        row=self.db.execute("SELECT * FROM editor36").fetchone()
        self.assertEqual((row["first_id"],row["last_id"]),("first","last"))

    def test_work_reminder_title_and_specific_fault_reasons(self):
        for kind, expected_desc in (
            ("wecom_restore_failed", "企微窗口恢复失败"),
            ("composer_not_visible", "未检测到输入框"),
            ("editor_clear_failed", "输入框连续清空与切群刷新均失败"),
        ):
            db = sqlite3.connect(":memory:")
            db.row_factory = sqlite3.Row
            alerts.init(db)
            db.execute("CREATE TABLE jobs(id,state,data,ord)")
            data = json.dumps(
                {
                    "room": 5,
                    "kind": "工作提醒",
                    "ref": "2288",
                    "work_reminder": {"group": "UV制作群", "slot": "night"},
                },
                ensure_ascii=False,
            )
            db.execute("INSERT INTO jobs VALUES('w','queued',?,'uv:2026-12-25:night:UV制作群')", (data,))
            db.execute("INSERT INTO editor36(job,since,station,kind) VALUES('w',100,'site',?)", (kind,))
            db.execute("INSERT INTO editor_events36 VALUES('e1','w',?,'restore',100)", (kind,))
            db.commit()
            api = Mock()
            api.card.return_value = "mid-w"
            self.assertFalse(alerts.tick(db, api, 399))
            self.assertTrue(alerts.tick(db, api, 400))
            title = api.card.call_args.kwargs["title"]
            summary = api.card.call_args.args[2]
            self.assertEqual(title, "L1 · 工作提醒异常待核对")
            self.assertIn("任务：工作提醒", summary)
            self.assertIn(expected_desc, summary)
            self.assertIn("群：UV制作群", summary)
            db.close()

    def test_recovery(self):
        self.tick(300)
        with self.db:
            alerts.close(self.db,"j",405)
        self.assertFalse(self.tick(1800))
        self.api.sms.assert_not_called()

    def test_recovery_during_auth(self):
        self.api.prepare.side_effect=lambda:alerts.close(self.db,"j",400)
        self.tick(300)
        self.api.card.assert_not_called()

    def test_contract(self):
        env={"FEISHU_ALERT_SITE_URL":"https://example.invalid/orders",
             "FEISHU_ALERT_APP_ID":"placeholder","FEISHU_ALERT_APP_SECRET":"placeholder",
             "FEISHU_ALERT_MOBILE":"placeholder"}
        api=alerts.Feishu(env)
        calls=[]
        def request(req,timeout):
            from io import BytesIO
            calls.append((req.method,req.full_url,json.loads(req.data),req.headers))
            response=[dict(tenant_access_token="mock",expire=7200),
                      dict(data=dict(user_list=[dict(user_id="user")])),
                      dict(data=dict(message_id="m")),dict(data={})][len(calls)-1]
            return BytesIO(json.dumps(dict(response,code=0)).encode())
        with patch.object(alerts,"urlopen",request):
            api.prepare()
            api.prepare()
            api.sms(api.card("key","L1","summary",title="L1 · 工作提醒异常待核对"))
        self.assertTrue(calls[0][1].endswith("/auth/v3/tenant_access_token/internal"))
        self.assertIn("batch_get_id",calls[1][1])
        self.assertEqual(calls[2][2]["receive_id"],"user")
        card_json = json.loads(calls[2][2]["content"])
        self.assertEqual(card_json["header"]["template"],"red")
        self.assertEqual(card_json["header"]["title"]["content"],"L1 · 工作提醒异常待核对")
        self.assertEqual(calls[3][0],"PATCH")
        self.assertTrue(calls[3][1].endswith("/im/v1/messages/m/urgent_sms?user_id_type=open_id"))
        self.assertEqual(calls[3][2],dict(user_id_list=["user"]))
        self.assertEqual(calls[3][3]["Authorization"],"Bearer mock")

    def test_frontend_purchase_page_displays_fault_attempt_and_countdown(self):
        tsx = (Path(__file__).resolve().with_name("PurchasePage.tsx")).read_text("utf8")
        for needle in (
            "editorAttempt?:number;",
            "editorKind?:string;",
            'wecom_restore_failed:"企微窗口恢复失败"',
            'composer_not_visible:"未检测到输入框"',
            'editor_clear_failed:"输入框清空失败"',
            "第 {attempt} 次复查",
            "剩余 ${leftSec} 秒",
            "即将复查",
        ):
            self.assertIn(needle, tsx)
        self.assertNotIn("自 {short(j.editorSince)} 占用", tsx)
