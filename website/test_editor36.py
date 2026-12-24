import json
import sqlite3
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch
import test_purchase
import purchase as p
import feishu_alert as alerts


class Editor(unittest.TestCase):
    setUp = test_purchase.Purchases.setUp
    for method in ("get", "post", "b", "queue", "setup_pilot", "grouped29"):
        locals()[method] = getattr(test_purchase.Purchases, method)

    def busy(self, job, attempt=0, kind="editor_busy", **kw):
        return self.b("editorEvent", job, eventId=f"{attempt+1:032x}", kind=kind,
                      phase="sample", since=p.clock(), attempt=attempt, **kw)

    def advance(self, now):
        with test_purchase.console.transaction(self.path) as q:
            q("UPDATE polaris_device SET seen=?",now)
        self.b(editor36=True)

    def test_skip_deadline_and_privacy(self):
        job=self.queue()
        self.assertEqual(self.busy(job).status_code,409)
        self.b(editor36=True)
        self.assertGreaterEqual(self.busy(job, draft="x").status_code,400)
        now=p.clock()
        with patch.object(p,"clock",side_effect=lambda:now):
            for attempt,delay in enumerate((15,30,60,120,120,120,120,15)):
                self.advance(now)
                self.assertTrue(self.busy(job,attempt).json["ok"])
                self.assertTrue(self.busy(job,attempt).json["ok"])
                self.assertNotEqual(self.b(editor36=True).json["job"]["id"],job["id"])
                self.assertEqual(self.b("take",job,attempt=attempt+1).status_code,409)
                with p.store(self.path+".orders") as db:
                    row=db.execute("SELECT * FROM editor36").fetchone()
                    self.assertEqual(row["due"],now+delay)
                now+=delay
            self.advance(now)
            self.assertEqual(next(j["state"] for j in self.get()["jobs"] if j["id"]==job["id"]),"review")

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
        db.execute("INSERT INTO editor36(job,since,station) VALUES('j',100,'site')")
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
        self.assertEqual(level,"L1")
        for part in ("疑似已人工发送","站点：site","群：1","doc / 42","持续：5 分钟"):
            self.assertIn(part,summary)
        self.assertEqual(self.api.card.call_args_list[1].args[1],"L3")
        self.assertNotIn("草稿正文",summary)
        self.assertEqual([c.args[0] for c in self.api.sms.call_args_list],["first","last"])
        row=self.db.execute("SELECT * FROM editor36").fetchone()
        self.assertEqual((row["first_id"],row["last_id"]),("first","last"))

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
            api.sms(api.card("key","L1","summary"))
        self.assertTrue(calls[0][1].endswith("/auth/v3/tenant_access_token/internal"))
        self.assertIn("batch_get_id",calls[1][1])
        self.assertEqual(calls[2][2]["receive_id"],"user")
        self.assertEqual(json.loads(calls[2][2]["content"])["header"]["template"],"red")
        self.assertEqual(calls[3][0],"PATCH")
        self.assertTrue(calls[3][1].endswith("/im/v1/messages/m/urgent_sms?user_id_type=open_id"))
        self.assertEqual(calls[3][2],dict(user_id_list=["user"]))
        self.assertEqual(calls[3][3]["Authorization"],"Bearer mock")
