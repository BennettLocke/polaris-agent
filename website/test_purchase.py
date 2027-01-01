import os
import time
import tempfile
import unittest
from unittest.mock import patch
import hashlib
import console, purchase as p


class Purchases(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = os.path.join(d.name, "test.db")
        self.c = console.create_app(self.path, lambda c: 9 if c == "admin" else None).test_client()
        self.c.set_cookie("session", "admin")
        self.header = {"X-Polaris-Admin": "1", "Origin": console.ORIGIN}
        self.api = "/api/polaris/purchase"
        self.key = "T" * 48
        self.sid = "ec2b1005"
        with console.transaction(self.path) as q:
            q(
                "INSERT INTO polaris_device(station,digest,revision,applied,minutes,paused,seen,desktop) VALUES(?,?,1,1,5,0,?,'online')",
                self.sid,
                "fake",
                int(time.time()),
            )
        for ctx in (
            patch.object(
                p.preview,
                "settings",
                return_value={
                    "station": self.sid,
                    "digest": hashlib.sha256(self.key.encode()).hexdigest(),
                },
            ),
            patch.object(p, "suppliers", return_value={5: "测试厂家"}),
        ):
            ctx.start()
            self.addCleanup(ctx.stop)
        self.fixture = {
            "order": p.DEMO,
            "kind": "进货",
            "rev": 1,
            "lines": [[i, x[1]] for i, x in enumerate(p.SAMPLES, 1)],
            "stamp": p.digest(p.source(None, p.DEMO)),
        }

    def post(self, op, **kw):
        return self.c.post(self.api, json=dict(kw, op=op), headers=self.header)

    def get(self):
        return self.c.get(self.api).json

    def b(self, op="poll", job=None, **kw):
        body = {"worker": "0.25.1", "op": op, "station": self.sid}
        if job:
            body.update({k: job[k] for k in ("room", "id", "tag")})
        return self.c.post(
            "/api/polaris-agent/purchase",
            json=dict(body, **kw),
            headers={"Authorization": "Bearer " + self.key},
        )

    def queue(self):
        plan = self.post("preview", **self.fixture)
        assert plan.status_code == 200, plan.data
        self.fixture.update(token=plan.json["token"])
        assert self.post("create", **self.fixture).json["count"] == 3
        return self.b().json["job"]

    def schedule24(self, at="2026-12-21 20:01"):
        self.now24=int(p.duty.datetime.strptime(at,"%Y-%m-%d %H:%M").replace(tzinfo=p.duty.TZ).timestamp())
        ref=patch.object(p,"clock",side_effect=lambda:self.now24)
        ref.start()
        self.addCleanup(ref.stop)
        self.rule24=dict(revision=0,enabled=True,start="20:00",end="09:00",style="standard",rooms=[1,2,3])
        self.assertEqual(self.post("dutySave",**self.rule24).status_code,200)
        self.move24(0)
        self.body24=dict(anchor="a"*32,room=1,window=self.b().json["duty"]["window"])

    def move24(self,amount):
        self.now24+=amount
        with console.transaction(self.path) as q:q("UPDATE polaris_device SET seen=?",self.now24)

    def new24(self):
        self.schedule24()
        self.assertTrue(self.b("dutyNew",**self.body24).json["ok"])
        self.assertEqual(self.get()["duty"]["wait"],30)
        self.move24(29)
        self.assertEqual(self.b("dutyCheck",**self.body24).status_code,409)
        self.assertIsNone(self.b().json["job"])
        self.move24(1)
        self.assertTrue(self.b("dutyCheck",**self.body24).json["ok"])
        job=self.b().json["job"]
        self.assertEqual((job["room"],job["kind"]),(4,"值班提醒"))
        return job

    def discover25(self):
        self.schedule24()
        self.r25=dict(room=5,name="研发星光群",staff=["设计师小吴"],revision=1)
        self.rScan=dict(scan=dict(visible=8,dots=2,other=1,total=1,skipped=0,page=0),
            events=[["研发星光群","群聊",True,"有未读"]])
        self.assertEqual(self.b("scan25",**self.rScan).status_code,200)
        self.body25=dict(self.body24,room=5,revision=1)

    def test_notify_watchdog(self):
        event=dict(room=4,state="failed",code="draft_ocr_mismatch",duration_sec=30,
                   failures=2,summary="发送连续失败，请复核")
        self.assertTrue(self.b(desk="ready",current=4,watchdog=event).json["watchdogAck"])
        data=self.c.get(self.api+"?view=device").json["device"]
        self.assertEqual(data["incidents"][0]["problem"]["title"],"草稿回读校验未通过")
        self.assertEqual(p.watch_problem(dict(event,state="missing",code="missing"))["title"],"未找到企微窗口")

    def test_notify_versions_rules(self):
        with console.transaction(self.path) as q:
            q("UPDATE polaris_device SET version='0.37.0'")
        self.c.application.config["RELEASES"] = lambda: {"a":dict(version="0.9.0"), "b":dict(version="0.37.1")}
        with patch.dict(os.environ, POLARIS_STABLE_MANIFEST=self.path+".manifest"):
            self.assertEqual(self.get()["device"]["client_version"],"0.37.0")
            for version in ("0.37.1","0.38.2"):
                res = self.c.post("/api/polaris-agent/purchase",
                    json=dict(op="poll", worker="0.25.1", station=self.sid, editor36=True, qianniu=True),
                    headers={"Authorization":"Bearer "+self.key, "X-Polaris-Client":version})
                self.assertEqual(res.status_code,200)
                d = self.get()["device"]
                self.assertEqual(d["client_version"],version)
                self.assertEqual(d["latest_release_version"],"0.37.1")
                self.assertEqual(d["online_status"],"online")
                self.assertTrue(any(r["name"]=="千牛转接提醒" and r["state"]=="已开启" for r in d["active_rules"]))
            with open(self.path+".manifest","w") as f:
                f.write(p.enc(dict(channel="stable",version="0.40.0")))
            with console.transaction(self.path) as q:
                q("UPDATE polaris_device SET seen=1")
            d = self.get()["device"]
            self.assertEqual((d["online_status"],d["latest_release_version"]),("offline","0.40.0"))

    def test_notify_close_without_job(self):
        with p.store(self.path+".orders") as db:
            p.center.register(db,"item-88","厂家未绑定群",dict(id=88,vendor=5),alert=False)
        body=dict(job_ids=[],case_ids=["item-88","missing"])
        self.assertEqual(self.post("batchComplete",**body).json,dict(ok=True,completed=1,skipped=1))
        self.assertEqual(self.post("batchComplete",**body).json["completed"],0)
        self.assertEqual(self.get()["center"]["openCount"],0)

    def test_notify_close_and_history(self):
        self.setup_pilot()
        self.rows=self.rows[:1]
        self.run_scan()
        job=self.b().json["job"]
        self.assertTrue(self.b("unresolved",job).json["ok"])
        ids=[job["id"],job["id"],"missing"]
        self.assertEqual(self.post("batchComplete",job_ids=ids).json,dict(ok=True,completed=1,skipped=2))
        self.assertEqual(self.post("batchComplete",job_ids=ids).json["completed"],0)
        self.assertEqual(self.post("batchComplete",job_ids=[]).status_code,400)
        case=self.get()["center"]["cases"][0]
        self.assertTrue(case["history"])
        key=dict(id=case["id"],revision=case["revision"],history=True)
        token=self.post("casePreview",**key).json["token"]
        self.assertTrue(self.post("caseRetry",token=token,**key).json["ok"])
        self.assertEqual(self.post("caseRetry",token=token,**key).status_code,400)
        self.assertEqual(self.get()["today"]["sent"],0)

    def test_notify_complete_skips_active(self):
        self.queue()
        jobs=self.get()["jobs"]
        with p.store(self.path+".orders") as db:
            for j,code in zip(jobs,["draft_ocr_mismatch","editor_busy"]):
                p.transition(db,dict(j,data=p.enc(j["data"])),"review",code)
        jobs=self.get()["jobs"]
        self.assertEqual(jobs[0]["problem"]["title"],"草稿回读校验未通过")
        self.assertEqual(self.post("batchComplete",job_ids=[j["id"] for j in jobs]).json,
                         dict(ok=True,completed=2,skipped=1))
        for code in p.ERRORS:
            detail=p.explain(code)
            self.assertTrue(detail["title"] and detail["reason"] and detail["action"])

    def test351_scan_retries_are_diagnostics_only(self):
        self.discover25()
        self.assertTrue(self.poll33(v="0.35.1")["ops351"])
        nav=dict(direct=4,unknown=1,paused=2,detail=[[5,"room","structure",1770],[0,"binding","name_count",30]])
        self.assertTrue(self.b("scan25",scan=self.rScan["scan"]|dict(nav=nav),events=[]).json["ok"])
        current=self.get()
        self.assertEqual(current["discovery"]["scan"]["nav"],nav)
        self.assertEqual(current["device"]["health33"]["v"],"0.35.1")
        self.assertEqual(current["jobs"],[])
        self.assertTrue(self.poll33(v="0.35.2")["ops352"])
        self.assertEqual(self.get()["device"]["health33"]["v"],"0.35.2")
        self.assertTrue(self.poll33(v="0.35.3")["ops353"])
        self.assertEqual(self.get()["device"]["health33"]["v"],"0.35.3")
        for changes in (dict(unknown=3),dict(paused=1),dict(private="name"),
                        dict(detail=[[0,"probe","contact",10]]),dict(detail=[[0,"probe","title",1801]])):
            self.assertEqual(self.b("scan25",scan=self.rScan["scan"]|dict(nav=nav|changes),events=[]).status_code,409)
        self.assertTrue(self.b("scan25",**self.rScan).json["ok"])
        self.assertNotIn("nav",self.get()["discovery"]["scan"])

    def test34_automatic_only_china_midnight_and_pagination(self):
        self.schedule24("2026-12-22 10:00")
        first=p.assurance.midnight(p.clock())-6*86400
        with p.store(self.path+".orders") as db:
            for n in range(113):
                job=dict(kind="进货",origin="自动",vendor=7,room=2,ref=str(n))
                if n==109:job["kind"]="内部通知"
                if n==110:job["origin"]="回放"
                if n==111:job.update(supplier=dict(group="工厂"),room=5,vendor=9)
                ts=first-1 if n==112 else first+n
                state={3:"queued",4:"review",5:"expired",6:"verified",111:"queued"}.get(n,"confirmed")
                db.execute("INSERT INTO jobs(id,created,updated,state,data,until) VALUES(?,?,?,?,?,?)",
                           (str(n),ts,ts,state,p.enc(job),p.clock()+999))
        a=self.get()["week34"]
        self.assertEqual(len(a["days"]),7)
        self.assertEqual(a["summary"],dict(total=110,sent=106,review=1,waiting=2,failed=1,rate=98.1,formal=1))
        self.assertEqual(a["days"][-1]["total"],110)
        self.assertIsNone(a["vendors"][-1]["rate"])
        cur=0
        seen=[]
        while True:
            res=self.post("deliveries34",vendor=7,before=cur).json
            seen.extend(r["seq"] for r in res["rows"])
            cur=res["next"]
            if not cur:break
        self.assertEqual(len(set(seen)),109)
        self.assertEqual(len(seen),109)

    def setup35(self):
        self.discover25()
        self.move24(13*3600)
        self.assertTrue(self.b().json["duty"]["learning35"]["active"])
        self.feed=dict(room=5,group=self.r25["name"],revision=1,config=0)

    def observe35(self,*entries):
        return self.b("observe35",events=[[format(n,"032x"),"a"*32,p.clock(),d,s,t] for n,d,s,t in entries],**self.feed)

    def test35_day_pair_scoped_idempotent_retention(self):
        self.setup35()
        old=self.get()["duty"]
        self.assertTrue(self.post("learning35",revision=0,staff=["小吴（设计·部）"],enabled=True).json["ok"])
        self.assertEqual(self.post("learning35",revision=0,staff=[],enabled=True).status_code,400)
        row=(1,"in","客户甲","黄色礼盒有多少个？")
        self.assertEqual(self.observe35(row).status_code,409)
        self.feed["config"]=1
        self.assertEqual(self.observe35(row).status_code,409)
        self.feed["revision"]=2
        for _ in range(2):
            self.assertTrue(self.observe35(row,(2,"in","小吴(设计:部)","有样品。")).json["ok"])
        self.assertIsNone(self.b().json["job"])
        snap=self.get()
        self.assertEqual(snap["duty"]["config"],old["config"])
        self.assertNotIn("黄色礼盒有多少个",str(snap))
        self.assertEqual(snap["learning35"]["groups"][0]["pairs"],1)
        rows=self.post("learnPage35",room=5,before=0).json["rows"]
        self.assertEqual((len(rows),rows[0]["question"],rows[0]["state"]),(2,row[3],"候选问答"))
        self.move24(7*86400)
        self.assertFalse(self.post("learnPage35",room=5,before=0).json["rows"])
        with p.store(self.path+".orders") as db:
            p.assurance.monitor(db,p.clock())
            self.assertEqual(db.execute("SELECT COUNT(*) FROM learning35").fetchone()[0],0)

    def test35_reject_stale_unknown_or_non_customer_and_no_night(self):
        self.setup35()
        row=(1,"in","客户乙","明天能发吗？")
        self.feed["room"]=4
        self.assertEqual(self.observe35(row).status_code,409)
        self.feed["room"]=5
        self.feed["group"]="其他群"
        self.assertEqual(self.observe35(row).status_code,409)
        self.feed["group"]=self.r25["name"]
        self.assertEqual(self.post("learnPage35",room=4,before=0).status_code,400)
        self.move24(11*3600)
        self.assertFalse(self.b().json["duty"]["learning35"]["active"])
        self.assertEqual(self.observe35(row).status_code,409)
        self.assertEqual(self.get()["duty"]["wait"],30)
        self.assertTrue(self.get()["duty"]["active"])

    def test35_employee_override_gap_multiple_and_local(self):
        self.setup35()
        self.assertTrue(self.post("group25",**self.r25).json["ok"])
        self.feed["revision"]=2
        self.feed["config"]=1
        entries=[(1,"in","顾客","请问"),(2,"in","设计师小吴","你好"),
                 (3,"in","顾客","价格？"),(4,"in","顾客乙","我的呢？"),(5,"out","","稍等"),
                 (6,"in","顾客","白色"),(7,"gap","",""),(8,"out","","你好"),
                 (9,"in","顾客","还有货吗？"),(10,"out","","有货")]
        self.assertTrue(self.observe35(*entries).json["ok"])
        r=self.post("learnPage35",room=5,before=0).json["rows"][::-1]
        self.assertEqual(r[1]["kind"],"员工")
        self.assertEqual(r[4]["state"],"待核对")
        self.assertIsNone(r[7]["parent"])
        self.assertEqual(r[9]["question"],"还有货吗？")
        self.assertTrue(self.post("learning35",staff=[],enabled=False,revision=1).json["ok"])
        self.assertFalse(self.b().json["duty"]["learning35"]["active"])
        self.assertFalse(self.get()["jobs"])

    def test35_global_staff_crud_and_limits(self):
        self.setup35()
        self.assertEqual(self.get()["learning35"]["staff"],[])
        self.assertEqual(self.get()["learning35"]["revision"],0)
        # Add batch with exact and NFKC/colon duplicates -> deduplicated, first spelling kept.
        res=self.post("staff35",revision=0,add=["小吴（设计·部）","小吴(设计:部)","小林","小吴（设计·部）"])
        self.assertEqual(res.status_code,200)
        snap=self.get()["learning35"]
        self.assertEqual(snap["staff"],["小吴（设计·部）","小林"])
        self.assertEqual(snap["revision"],1)
        # Stale revision and invalid inputs rejected.
        self.assertEqual(self.post("staff35",revision=0,add=["新人"]).status_code,400)
        for bad in (dict(add=[],remove=[]),dict(add=[" "]),dict(add=[" 小张"]),
                    dict(add=["名"*61]),dict(add=["非法\n名"])):
            self.assertEqual(self.post("staff35",revision=1,**bad).status_code,400)
        # No-op add (existing NFKC variant) does not bump revision.
        self.assertTrue(self.post("staff35",revision=1,add=["小吴(设计:部)"]).json["ok"])
        self.assertEqual(self.get()["learning35"]["revision"],1)
        # Toggling daytime observation without staff field preserves global staff list.
        self.assertTrue(self.post("learning35",revision=1,enabled=False).json["ok"])
        snap=self.get()["learning35"]
        self.assertEqual((snap["enabled"],snap["revision"],snap["staff"]),(False,2,["小吴（设计·部）","小林"]))
        # Remove by NFKC variant.
        self.assertTrue(self.post("staff35",revision=2,remove=["小吴(设计:部)"]).json["ok"])
        snap=self.get()["learning35"]
        self.assertEqual((snap["revision"],snap["staff"]),(3,["小林"]))
        # Large global staff save (> 8 KiB) succeeds; non-staff op > 8 KiB gets 413.
        many=[f"内部员工昵称加长测试样本_{i:03d}_设计包装部" for i in range(200)]
        self.assertGreater(len(p.enc(dict(op="staff35",revision=3,add=many)).encode()),8192)
        self.assertEqual(self.post("staff35",revision=3,add=many).status_code,200)
        self.assertEqual(len(self.get()["learning35"]["staff"]),201)
        self.assertEqual(self.post("pause",value=True,pad="x"*9000).status_code,413)
        # Non-admin session still blocked by console auth (is_admin/role).
        self.c.set_cookie("session","guest")
        self.assertEqual(self.c.get(self.api).status_code,403)
        self.assertEqual(self.post("staff35",revision=4,add=["越权"]).status_code,403)

    def test35_staff_migration_lossless_dedup_and_expansion(self):
        self.discover25()
        self.assertTrue(self.b("scan25",**dict(self.rScan,events=[
            ["星光客户二群","群聊",True,"有未读"],
            ["星光客户三群","群成员",False,"已查看"],
        ])).json["ok"])
        # Simulate a pre-migration database with legacy per-group lists and old global list.
        legacy_global=["小吴（设计·部）"]+[f"原全局{i:02d}" for i in range(1,26)]  # 26
        g5_staff=["小吴(设计:部)","原全局01"]+[f"群五{i:02d}" for i in range(1,15)]  # 16 (14 new)
        g6_staff=["群五01"]+[f"群六{i:02d}" for i in range(1,16)]  # 16 (15 new)
        g7_staff=[f"群七{i:02d}" for i in range(1,6)]  # 5 new
        r1_staff=["原全局02","测试群员工甲","测试群员工乙"]  # 2 new -> total 62 > 40 > 16
        with p.store(self.path+".orders") as db:
            p.put(db,"staffUnified",False)
            p.put(db,"learning35",dict(revision=3,enabled=True,staff=legacy_global))
            rows=p.discovery.catalog(db)
            rows["5"].update(staff=g5_staff,revision=2)
            rows["6"].update(staff=g6_staff,revision=4)
            rows["7"].update(staff=g7_staff,revision=1)
            p.put(db,"directory25",rows)
            rms=p.rooms(db)
            rms[0]["staff"]=r1_staff
            p.put(db,"rooms",rms)
        # Trigger automatic migration on next store open.
        snap=self.get()
        merged=snap["learning35"]["staff"]
        self.assertEqual(len(merged),62)
        self.assertEqual(snap["learning35"]["revision"],4)
        self.assertIn("小吴（设计·部）",merged)
        self.assertNotIn("小吴(设计:部)",merged)
        for name in ("原全局25","群五14","群六15","群七05","测试群员工甲","测试群员工乙"):
            self.assertIn(name,merged)
        # Legacy raw storage cleared and directory revisions incremented; migration is idempotent.
        with p.store(self.path+".orders") as db:
            self.assertTrue(p.cfg(db,"staffUnified",False))
            raw_dir=p.cfg(db,"directory25",{})
            self.assertEqual((raw_dir["5"]["revision"],raw_dir["6"]["revision"],raw_dir["7"]["revision"]),(3,5,2))
            self.assertTrue(all(r["staff"]==[] for r in raw_dir.values()))
            self.assertTrue(all(r["staff"]==[] for r in p.rooms(db)))
        self.assertEqual(self.get()["learning35"]["revision"],4)
        # Capacity expansion: up to 500 allowed, 501 rejected.
        extra=[f"扩容员工{i:03d}" for i in range(62,500)]
        self.assertEqual(self.post("staff35",revision=4,add=extra).status_code,200)
        self.assertEqual(len(self.get()["learning35"]["staff"]),500)
        self.assertEqual(self.post("staff35",revision=5,add=["第501人"]).status_code,400)
        # Oversized pre-migration list (>500) migrates without truncation and allows deletion.
        with p.store(self.path+".orders") as db:
            p.put(db,"staffUnified",False)
            rows=p.discovery.catalog(db)
            rows["5"]["staff"]=[f"超限迁移{i:02d}" for i in range(10)]
            p.put(db,"directory25",rows)
        snap=self.get()
        self.assertEqual(len(snap["learning35"]["staff"]),510)
        rev=snap["learning35"]["revision"]
        self.assertEqual(self.post("staff35",revision=rev,add=["再加一人"]).status_code,400)
        self.assertEqual(self.post("staff35",revision=rev,remove=["超限迁移00"]).status_code,200)
        self.assertEqual(len(self.get()["learning35"]["staff"]),509)

    def test35_unified_day_classification_and_night_duty(self):
        self.setup35()
        self.assertTrue(self.b("scan25",**dict(self.rScan,events=[["星光客户二群","群聊",True,"有未读"]])).json["ok"])
        # Add one staff member globally; daytime classification applies to BOTH room 5 and room 6.
        self.assertTrue(self.post("staff35",revision=0,add=["统一员工（客服·组）"]).json["ok"])
        for room,name in ((5,self.r25["name"]),(6,"星光客户二群")):
            self.feed=dict(room=room,group=name,revision=2,config=1)
            self.assertTrue(self.observe35(
                (room*10+1,"in","顾客甲","礼盒有现货吗？"),
                (room*10+2,"in","统一员工(客服:组)","有现货，今天可发"),
            ).json["ok"])
            rows=self.post("learnPage35",room=room,before=0).json["rows"]
            self.assertEqual((rows[0]["kind"],rows[0]["state"],rows[0]["question"]),("员工","候选问答","礼盒有现货吗？"))
        # Removing from global list switches future daytime messages back to customer.
        self.assertTrue(self.post("staff35",revision=1,remove=["统一员工（客服·组）"]).json["ok"])
        self.feed=dict(room=5,group=self.r25["name"],revision=3,config=2)
        self.assertTrue(self.observe35((99,"in","统一员工(客服:组)","再来问一下")).json["ok"])
        self.assertEqual(self.post("learnPage35",room=5,before=0).json["rows"][0]["kind"],"客户")
        # Night duty: global staff change bumps all customer room revisions and cancels pending duty work.
        self.move24(11*3600)
        win=self.b().json["duty"]["window"]
        b5=dict(anchor="a"*32,room=5,window=win,revision=3)
        b6=dict(anchor="b"*32,room=6,window=win,revision=3)
        self.assertTrue(self.b("dutyNew",**b5).json["ok"])
        self.assertTrue(self.b("dutyNew",**b6).json["ok"])
        self.move24(30)
        self.assertTrue(self.b("dutyCheck",**b5).json["ok"])
        notice=self.b().json["job"]
        for op in ("take","submit","confirmed"):self.assertTrue(self.b(op,notice).json["ok"])
        self.move24(31)
        self.assertTrue(self.b("dutyCheck",**b5).json["ok"])
        reply=self.b().json["job"]
        self.assertEqual(reply["room"],5)
        self.assertTrue(self.post("staff35",revision=2,add=["夜班客服"]).json["ok"])
        self.assertNotEqual(self.b("take",reply).status_code,200)
        snap=self.get()
        self.assertEqual(snap["jobs"][0]["state"],"cancelled")
        self.assertEqual(snap["duty"]["rows"]["6"]["state"],"值班已结束")
        self.assertEqual({g["room"]:g["revision"] for g in snap["discovery"]["groups"] if g["room"]>4},{5:4,6:4})

    def test35_legacy_group_compat_and_projections(self):
        self.discover25()
        self.assertTrue(self.b("scan25",**dict(self.rScan,events=[["星光客户二群","群聊",True,"有未读"]])).json["ok"])
        self.assertTrue(self.post("staff35",revision=0,add=["小吴","小林"]).json["ok"])
        # Admin snapshot projects the single global list onto discovery.groups and rooms.
        snap=self.get()
        self.assertTrue(all(g["staff"]==["小吴","小林"] for g in snap["discovery"]["groups"]))
        self.assertTrue(all(r["staff"]==["小吴","小林"] for r in snap["rooms"]))
        # Legacy worker poll (no X-Global-Staff header): projected into duty.staff and policy[4].
        legacy=self.b().json["duty"]
        self.assertNotIn("globalStaff",legacy)
        self.assertEqual(legacy["staff"],{"1":["小吴","小林"],"2":["小吴","小林"],"3":["小吴","小林"]})
        self.assertEqual(legacy["directory"]["5"][4],["小吴","小林"])
        self.assertEqual(legacy["directory"]["6"][4],["小吴","小林"])
        # New worker poll (X-Global-Staff: 1): compact rows + globalStaff once.
        compact=self.c.post(
            "/api/polaris-agent/purchase",
            json={"worker":"0.25.1","op":"poll","station":self.sid},
            headers={"Authorization":"Bearer "+self.key,"X-Global-Staff":"1"},
        ).json["duty"]
        self.assertEqual(compact["globalStaff"],["小吴","小林"])
        self.assertEqual(compact["staff"],{})
        self.assertEqual(compact["directory"]["5"][4],[])
        self.assertEqual(compact["directory"]["6"][4],[])
        # Legacy op=group25 edits the global list (>16 names allowed) and projects to all groups.
        twenty=[f"兼容员工{i:02d}" for i in range(1,21)]
        self.assertEqual(self.post("group25",room=5,name=self.r25["name"],revision=2,staff=twenty).status_code,200)
        snap2=self.get()
        self.assertEqual(snap2["learning35"]["staff"],twenty)
        self.assertTrue(all(g["staff"]==twenty for g in snap2["discovery"]["groups"]))
        legacy2=self.b().json["duty"]
        self.assertEqual(legacy2["staff"]["1"],twenty)
        self.assertEqual(legacy2["directory"]["6"][4],twenty)

    def test_directory_auto_and_untrusted_labels(self):
        self.discover25()
        self.assertEqual(self.b("scan25",**self.rScan).status_code,200)
        info=self.get()["discovery"]["groups"][0]
        self.assertEqual((info["mode"],info["duty"],info["bursts"]),("客户群",True,1))
        self.assertEqual(self.b().json["duty"]["rooms"],[1,2,3,5])
        self.assertEqual(self.b("dutyNew",**self.body25).status_code,200)
        for row in [["联系人","列表",True,""],["其他@所有人","群聊",True,""],["恶意\n输入","群聊",True,""]]:
            self.assertEqual(self.b("scan25",**dict(self.rScan,events=[row])).status_code,409)
        for changes in [dict(room=1),dict(name="假群"),dict(mode="内部群"),dict(mode="供应商群"),dict(mode="忽略"),dict(mode="客户群"),dict(duty=False),dict(revision=7)]:
            self.assertEqual(self.post("group25",**dict(self.r25,**changes)).status_code,400)
        self.assertEqual(len(self.get()["discovery"]["groups"]),5)

    def test_new_room_automatic_and_staff_revalidation(self):
        self.discover25()
        self.assertEqual(self.b("dutyNew",**dict(self.body25,revision=0)).status_code,409)
        self.assertEqual(self.b("dutyNew",**self.body25).status_code,200)
        self.move24(30)
        self.assertEqual(self.b("dutyCheck",**self.body25).status_code,200)
        notice=self.b().json["job"]
        self.assertEqual(notice["room"],4)
        self.assertIn("研发星光群",notice["text"])
        for op in ("take","submit","confirmed"):self.assertTrue(self.b(op,notice).json["ok"])
        self.move24(31)
        self.b("dutyCheck",**self.body25)
        reply=self.b().json["job"]
        self.assertEqual(reply["room"],5)
        self.assertIn("明天",reply["text"])
        self.assertTrue(self.post("group25",**self.r25).json["ok"])
        self.assertNotEqual(self.b("take",reply).status_code,200)
        self.assertEqual(self.get()["jobs"][0]["state"],"cancelled")
        self.assertEqual(self.b("dutyNew",**self.body24).status_code,200)

    def test_new_group_shift_without_setup_and_staff_takeover(self):
        self.discover25()
        others=[["跟进组B","群成员",True,"有未读"],["未发话C","群聊",False,"已查看"]]
        self.assertTrue(self.b("scan25",**dict(self.rScan,events=others)).json["ok"])
        for room,name in [(5,"研发星光群"),(6,"跟进组B")]:
            self.assertTrue(self.b("dutyNew",**dict(self.body25,room=room)).json["ok"])
        self.assertEqual(self.b().json["duty"]["rooms"],[1,2,3,5,6,7])
        self.move24(29)
        self.assertTrue(self.b("dutyStop",**dict(self.body25,room=6)).json["ok"])
        self.move24(1)
        self.assertTrue(self.b("dutyCheck",**self.body25).json["ok"])
        for room in (4,5):
            job=self.b(current=room,desk="ready").json["job"]
            self.assertEqual(job["room"],room)
            for op in ("take","submit","confirmed"):
                self.assertTrue(self.b(op,job).json["ok"])
            self.move24(31)
            if room==4:self.assertTrue(self.b("dutyCheck",**self.body25).json["ok"])
        self.move24(5*3600)
        self.assertTrue(self.b("dutyNew",**dict(self.body25,anchor="b"*32)).json["ok"])
        rows=self.get()["duty"]["rows"]
        self.assertEqual(rows["5"]["state"],"已回复")
        self.assertNotIn("7",rows)
        self.assertEqual(len(self.get()["jobs"]),2)
        self.assertIsNone(self.b().json["job"])

    def test_directory_refresh_keeps_customer_and_staff(self):
        self.discover25()
        self.assertTrue(self.post("group25",**self.r25).json["ok"])
        self.assertTrue(self.b("scan25",**self.rScan).json["ok"])
        d=self.b().json["duty"]
        self.assertEqual(d["directory"]["5"][1:],["客户群",2,True,["设计师小吴"]])
        self.assertIn(5,d["rooms"])
        self.assertTrue(self.b("scan25",**dict(self.rScan,events=[["青竹包装","群成员",False,"已查看"]])).json["ok"])
        self.assertTrue(self.get()["discovery"]["groups"][0]["duty"])
        self.assertEqual(self.b("dutyNew",**dict(self.body24,room=4)).status_code,409)

    def test_auto_discovery_honours_clock_and_trial(self):
        self.discover25()
        self.move24(-180)
        self.assertFalse(self.b().json["duty"]["active"])
        self.assertEqual(self.b("dutyNew",**self.body25).status_code,409)
        self.assertTrue(self.post("dutyTrial",revision=1,room=2,value=True).json["ok"])
        trial=self.b().json["duty"]
        self.assertEqual(trial["rooms"],[2])
        self.assertEqual(self.b("dutyNew",**dict(self.body25,window=trial["window"])).status_code,409)

    def test_existing_proved_rooms_no_manual_approval(self):
        self.discover25()
        with p.store(self.path+".orders") as db:
            rows=p.discovery.catalog(db)
            rows["5"].update(mode="只观察",revision=0,duty=False)
            p.put(db,"directory25",rows)
        self.assertEqual(self.b().json["duty"]["directory"]["5"][1:4],["客户群",1,True])
        self.assertTrue(self.b("dutyNew",**self.body25).json["ok"])
        self.assertEqual(self.b("scan25",**dict(self.rScan,events=[["青竹包装","列表",True,"有未读"]])).status_code,409)

    def test_duty_handoff_and_one_only(self):
        job=self.new24()
        self.assertTrue(self.b("dutyCheck",**self.body24).json["ok"])
        self.assertEqual(len(self.get()["jobs"]),1)
        for op in ("take","submit","confirmed"):self.assertTrue(self.b(op,job).json["ok"])
        self.move24(31)
        self.assertIsNone(self.b().json["job"])
        self.assertTrue(self.b("dutyCheck",**self.body24).json["ok"])
        reply=self.b().json["job"]
        self.assertEqual(reply["room"],1)
        self.assertIn("明天",reply["text"])
        for op in ("take","submit","confirmed"):self.assertTrue(self.b(op,reply).json["ok"])
        self.move24(15000)
        self.assertTrue(self.b("dutyNew",**dict(self.body24,anchor="b"*32)).json["ok"])
        self.assertEqual(self.get()["duty"]["rows"]["1"]["state"],"已回复")
        self.assertEqual(len(self.get()["jobs"]),2)

    def test_duty_time_boundary(self):
        self.schedule24("2026-12-21 19:59")
        self.assertFalse(self.get()["duty"]["active"])
        self.move24(60)
        slot=self.get()["duty"]["window"]
        self.assertTrue(slot)
        for hours,phase in [(4,"dawn"),(6,"morning")]:
            self.move24(hours*3600)
            info=self.get()["duty"]
            self.assertEqual((info["phase"],info["window"]),(phase,slot))
        self.move24(3*3600)
        self.assertFalse(self.get()["duty"]["active"])

    def test_duty_stop_beats_send(self):
        job=self.new24()
        self.assertTrue(self.b("dutyStop",**self.body24).json["ok"])
        self.assertEqual(self.b("take",job).status_code,409)
        self.assertIsNone(self.b().json["job"])
        self.assertEqual(self.get()["jobs"][0]["state"],"cancelled")

    def test_duty_internal_uncertain(self):
        job=self.new24()
        for op in ("take","submit","uncertain"):self.b(op,job)
        self.assertEqual(self.get()["duty"]["rows"]["1"]["state"],"待人工核对")
        self.post("verified",id=job["id"])
        self.b("dutyCheck",**self.body24)
        self.assertEqual(len(self.get()["jobs"]),1)

    def test_duty_simulation_scope_expiry(self):
        self.schedule24("2026-12-21 12:01")
        self.assertEqual(self.post("dutyTrial",revision=1,room=4,value=True).status_code,400)
        self.assertTrue(self.post("dutyTrial",revision=1,room=1,value=True).json["ok"])
        window=self.b().json["duty"]["window"]
        self.assertTrue(window)
        for g in (2,3,4):
            self.assertEqual(self.b("dutyNew",room=g,window=window,anchor="a"*32).status_code,409)
        self.move24(1801)
        self.assertFalse(self.get()["duty"]["active"])

    def test_duty_disable_preserves_queue(self):
        self.new24()
        self.post("dutySave",**dict(self.rule24,revision=1,enabled=False))
        s=self.get()
        self.assertFalse(s["paused"])
        self.assertFalse(s["duty"]["active"])
        self.assertEqual(s["jobs"][0]["state"],"cancelled")

    def test_duty_closed_date_and_bad_input(self):
        self.schedule24()
        self.assertTrue(self.post("dutySave",**dict(self.rule24,revision=1,skip=["2026-12-21"])).json["ok"])
        self.move24(36000)
        self.assertFalse(self.get()["duty"]["active"])
        for delta in ({"rooms":[4]},{"start":"25:11"},{"style":"custom"},{"rooms":[True]}):
            self.assertEqual(self.post("dutySave",**(self.rule24|dict(revision=2)|delta)).status_code,400)

    def test_permissions(self):
        self.assertEqual(self.b(worker="old").status_code, 400)
        self.assertEqual(self.b(text="自定义").status_code, 400)
        self.assertEqual(self.c.post(self.api, json={"op": "pause"}).status_code, 403)
        with console.transaction(self.path) as q:
            q("UPDATE polaris_device SET revoked=1")
        self.assertEqual(self.b().status_code, 403)
        self.c.set_cookie("session", "guest")
        self.assertEqual(self.c.get(self.api).status_code, 403)

    def test_send_and_double_submission(self):
        job = self.queue()
        self.assertEqual(job["room"], 1)
        self.assertNotIn("vendor", job)
        self.assertEqual(self.post("create", **self.fixture).status_code, 400)
        self.assertEqual(self.b("submit", job).status_code, 409)
        self.assertEqual(self.b("take", job, room=4).status_code, 409)
        self.assertTrue(self.b("take", job).json["ok"])
        self.assertFalse(self.b("take", job).json["ok"])
        self.assertTrue(self.b("submit", job).json["ok"])
        self.assertEqual(self.b("submit", job).status_code, 409)
        for _ in range(2):
            self.assertTrue(self.b("confirmed", job).json["ok"])
        self.assertFalse(self.b().json["ok"])
        with patch.object(p, "clock", return_value=int(time.time()) + 31):
            self.assertEqual(self.b().json["job"]["room"], 2)

    def test_pause_and_disconnect(self):
        job = self.queue()
        self.b("take", job)
        self.post("pause", value=True)
        self.assertFalse(self.b("submit", job).json["ok"])
        with patch.object(p, "clock", return_value=int(time.time()) + 1900):
            self.assertCountEqual(
                ["review", "expired", "expired"], [j["state"] for j in self.get()["jobs"]]
            )
        self.post("pause", value=False)
        self.assertIsNone(self.b().json["job"])
        self.assertEqual(self.post("unsent", id=job["id"]).status_code, 200)

    def test_config(self):
        self.queue()
        rooms = self.get()["rooms"]
        rooms[0]["name"] = "其他群"
        self.assertEqual(self.post("config", rooms=rooms, base=1).status_code, 400)
        rooms = p.defaults()
        rooms[1]["vendors"] = rooms[0]["vendors"] = [5]
        self.assertEqual(self.post("config", rooms=rooms, base=1).status_code, 400)
        rooms[0]["vendors"] = []
        rooms[2]["role"] = "只读"
        self.assertEqual(self.post("config", rooms=rooms, base=1).status_code, 200)
        self.assertTrue(all(j["state"] == "cancelled" for j in self.get()["jobs"]))
        self.assertEqual(self.post("preview", **dict(self.fixture, rev=2)).status_code, 400)
        self.assertEqual(self.post("config", rooms=rooms, base=1).status_code, 400)

    def test_erp_plan(self):
        items = [dict(x, vendor=5) for x in p.source(None, p.DEMO)]
        b = dict(self.fixture, order="XS001", stamp=p.digest(items))
        with patch.object(p, "source", return_value=items):
            self.assertEqual(self.post("preview", **b).status_code, 400)
            groups = p.defaults()
            groups[2]["vendors"] = [5]
            self.post("config", rooms=groups, base=1)
            self.assertEqual(self.post("read", order="XS001").json["rev"], 1)
            plan = self.post("preview", **b).json
            self.assertLess(len(plan["parts"]), 3)
            self.assertEqual({j["room"] for j in plan["parts"]}, {3})
            self.assertEqual(self.post("create", **b, token=plan["token"]).status_code, 200)
            job = self.b().json["job"]
            self.assertTrue(self.b("take", job).json["ok"])
            items[0]["qty"] = "666"
            self.assertFalse(self.b("submit", job).json["ok"])
            self.assertIn("review", [j["state"] for j in self.get()["jobs"]])

    def test_invalid(self):
        self.assertEqual(self.post("create", **self.fixture).status_code, 400)
        for lines in ([], [[4, "7"]], [[1, "-1"]], [[1, "2@北极星"]], [[1, "300"], [1, "300"]]):
            self.assertEqual(
                self.post("preview", **dict(self.fixture, lines=lines)).status_code, 400
            )
        self.assertEqual(len(self.get()["jobs"]), 0)

    def test_supersede(self):
        self.fixture["lines"] = self.fixture["lines"][:1]
        plan = self.post("preview", **self.fixture).json
        self.post("create", token=plan["token"], **self.fixture)
        job = self.b().json["job"]
        for op in ("take", "submit", "confirmed"):
            self.assertTrue(self.b(op, job).json["ok"])
        for kind in ["取消", "追加", "更正"]:
            res = self.post("preview", **dict(self.fixture, rev=2, kind=kind))
            self.assertEqual(res.status_code, 200)
            if kind != "追加":
                self.assertIn(job["ref"], res.json["parts"][0]["text"])
        self.assertEqual(self.post("preview", **dict(self.fixture, rev=2)).status_code, 400)

    def test_priority_and_cancellation(self):
        groups = p.defaults()
        groups[2]["priority"] = 1
        self.assertEqual(self.post("config", rooms=groups, base=1).status_code, 200)
        job = self.queue()
        self.assertEqual(job["room"], 3)
        self.assertEqual(self.post("cancel", id=job["id"]).status_code, 200)
        self.assertEqual(self.b("take", job).status_code, 409)
        self.assertEqual(self.b().json["job"]["room"], 1)

    def test_confirm_after_restart_not_replayed(self):
        job = self.queue()
        for action in ["take", "submit"]:
            self.assertTrue(self.b(action, job).json["ok"])
        # Open the same queue through a fresh application, as after a server restart.
        self.c = console.create_app(
            self.path, lambda value: 9 if value == "admin" else None
        ).test_client()
        self.c.set_cookie("session", "admin")
        then = int(time.time()) + 95
        with patch.object(p, "clock", return_value=then):
            self.assertEqual(self.get()["jobs"][-1]["state"], "review")
            with console.transaction(self.path) as q:
                q("UPDATE polaris_device SET seen=?", then)
            self.assertTrue(self.b("confirmed", job).json["review"])
            self.assertEqual(self.get()["jobs"][-1]["state"], "review")
            self.assertEqual(self.b("submit", job).status_code, 409)
            self.assertEqual(self.post("verified", id=job["id"]).status_code, 200)
            self.assertEqual(self.post("unsent", id=job["id"]).status_code, 400)

    def test_lost_device_authority_after_take(self):
        job = self.queue()
        self.assertTrue(self.b("take", job).json["ok"])
        for change in ("paused=1", "local_pause=1", "applied=0", "desktop='closed'", "seen=0"):
            with console.transaction(self.path) as q:
                q(
                    "UPDATE polaris_device SET paused=0,local_pause=0,applied=1,desktop='online',seen=?",
                    int(time.time()),
                )
                q("UPDATE polaris_device SET " + change)
            self.assertEqual(self.b("submit", job).status_code, 403)
        self.assertEqual(self.get()["jobs"][-1]["grant_at"], 0)

    def test_change_routing_before_submission_requires_new_preview(self):
        plan = self.post("preview", **self.fixture).json
        groups = p.defaults()
        groups[1]["format"] = "核对"
        self.assertEqual(self.post("config", rooms=groups, base=1).status_code, 200)
        self.assertEqual(self.post("create", **self.fixture, token=plan["token"]).status_code, 400)
        self.assertEqual(self.get()["jobs"], [])

    def setup_pilot(self, mode="all"):
        m = p.parallel
        for name, result in [("watermark", 10)]:
            ctx = patch.object(m, name, return_value=result)
            ctx.start()
            self.addCleanup(ctx.stop)
        self.rows = [
            dict(
                m.example(),
                id=i,
                ts=p.clock(),
                origin=origin,
                doc="IN" + "0" * 16 + str(i % 10),
                vendor=5,
            )
            for i, origin in [(11, "单独进货"), (12, "开单补货")]
        ]

        def query(tr, *, ids=None, floor=None):
            return [
                x
                for x in self.rows
                if (ids is None or x["id"] in ids) and (floor is None or x["id"] > floor)
            ]

        ctx = patch.object(m, "read", side_effect=query)
        ctx.start()
        self.addCleanup(ctx.stop)
        self.setting = dict(
            vendor=5,
            group="北极星测试群2",
            future="真实群名",
            name="测试厂家",
            inherit=False,
            mode=mode,
            base=1,
            **m.BASE,
        )
        saved = self.post("route", **self.setting)
        self.assertEqual(saved.status_code, 200, saved.data)
        self.assertNotIn("真实群名", saved.json["text"])
        self.run_scan = lambda: m.scan(self.path + ".orders", None)
        # Start the test scanner before the new receipts exist. The route
        # and fault watermarks can otherwise fall in a later wall-clock second.
        rows,self.rows=self.rows,[]
        self.run_scan()
        self.rows=[dict(row,ts=p.clock()) for row in rows]

    def begin_trial(self):
        self.setup_pilot()
        self.assertTrue(self.post("pause",value=True).json["paused"])
        self.assertTrue(self.post("center23",revision=0,sent=True,posted=False,issue=False,style="厂家优先").json["ok"])
        self.b()
        proof=self.post("trialProof23",revision=1,vendor=5).json
        self.assertEqual(proof["room"],"北极星测试群2")
        self.assertIn("请勿备货",proof["supplier"])
        self.assertEqual(self.post("trial23",vendor=5,revision=1,token="bad").status_code,400)
        self.assertTrue(self.post("trial23",vendor=5,revision=1,token=proof["token"]).json["ok"])
        self.assertEqual(self.post("trial23",vendor=5,revision=1,token=proof["token"]).status_code,400)
        return self.b().json["job"]

    def test_trial_receipt_and_isolation(self):
        job=self.begin_trial()
        self.assertTrue(job["trial"])
        self.assertEqual(job["room"],2)
        self.assertEqual(self.post("pause",value=False).status_code,400)
        for op in ("take","submit"):
            self.assertTrue(self.b(op,job).json["ok"])
        self.assertEqual(len(self.get()["jobs"]),1)
        for _ in range(2):
            self.assertTrue(self.b("confirmed",job).json["ok"])
        self.assertEqual(len(self.get()["jobs"]),2)
        self.assertFalse(self.b().json["ok"])
        with patch.object(p,"clock",return_value=p.clock()+31):
            child=self.b().json["job"]
            self.assertEqual(child["room"],4)
            self.assertEqual(child["event"]["source"],job["ref"])
            self.assertEqual(self.b("take",child,room=1).status_code,409)
            for op in ("take","submit","confirmed"):
                self.assertTrue(self.b(op,child).json["ok"])
            self.assertFalse(self.get()["center"]["trial"])
            self.assertEqual(len(self.get()["jobs"]),2)
            self.assertEqual(self.b().json["reason"],"paused")

    def test_trial_cancel_and_ordinary_queue(self):
        self.begin_trial()
        self.post("pause",value=True)
        self.assertFalse(self.get()["center"]["trial"])
        self.assertEqual(self.get()["jobs"][0]["state"],"cancelled")
        self.post("pause",value=False)
        self.assertIsNone(self.b().json["job"])

    def test_trial_expiry_closes_without_release(self):
        self.begin_trial()
        with patch.object(p,"clock",return_value=p.clock()+601):
            with console.transaction(self.path) as q:
                q("UPDATE polaris_device SET seen=?",p.clock())
            self.assertEqual(self.b().json["reason"],"paused")
            self.assertFalse(self.get()["center"]["trial"])
            self.assertEqual(self.get()["jobs"][0]["state"],"expired")

    def test_internal_issue_and_late_confirmation(self):
        self.setup_pilot()
        self.assertTrue(self.post("center23",revision=0,sent=True,posted=False,issue=True,style="厂家优先").json["ok"])
        self.rows=self.rows[:1]
        self.run_scan()
        item=self.b().json["job"]
        for op in ("take","submit","uncertain","uncertain"):
            self.assertTrue(self.b(op,item).json["ok"])
        self.assertEqual(len(self.get()["jobs"]),2)
        self.assertEqual(self.get()["jobs"][0]["data"]["event"]["type"],"review")
        self.assertTrue(self.b("confirmed",item).json["review"])
        self.assertEqual(self.get()["jobs"][0]["data"]["event"]["type"],"review")
        self.assertEqual(self.post("verified", id=item["id"]).status_code, 200)
        self.assertEqual(self.get()["jobs"][0]["data"]["event"]["type"],"sent")
        with patch.object(p,"clock",return_value=p.clock()+31):
            self.assertFalse(self.b().json["ok"])
            self.assertEqual(self.b().json["job"]["event"]["type"],"sent")

    def test_trial_unknown_does_not_report_success(self):
        job=self.begin_trial()
        for op in ("take","submit","uncertain"):
            self.assertTrue(self.b(op,job).json["ok"])
        self.assertFalse(self.get()["center"]["trial"])
        self.assertEqual(len(self.get()["jobs"]),1)

    def test_posted_events_are_not_recursive(self):
        self.setup_pilot()
        self.assertTrue(self.post("center23",revision=0,sent=False,posted=True,issue=True,style="商品优先").json["ok"])
        self.run_scan()
        self.run_scan()
        jobs=self.get()["jobs"]
        self.assertEqual(len(jobs),4)
        self.assertEqual([x["data"]["event"]["type"] for x in jobs if x["data"]["room"]==4],["posted","posted"])
        self.assertEqual(self.post("route",**dict(self.setting,group="北极星通知中心",base=2)).status_code,400)


    def manual(self,mode="fault",room=4,**kw):
        self.setup_pilot()
        self.post("pause",value=True)
        self.b()
        body=dict(dict(mode=mode,count=1,gap=30,room=room,vendor=5,title="刻度半斤",color="红色",
                  qty="3",unit="件",warehouse="百鑫",note="",reason="未找到厂家"),**kw)
        preview=self.post("manualPreview",**body)
        self.assertEqual(preview.status_code,200,preview.data)
        body["token"]=preview.json["token"]
        self.assertEqual(self.post("manualStart",**body).status_code,200)
        self.assertEqual(self.post("manualStart",**body).status_code,400)
        return self.b().json["job"]

    def test_search_never_submits(self):
        task=self.manual("search",2)
        self.assertEqual(self.b("take",task).status_code,409)
        self.assertEqual(self.b("found",task,room=4).status_code,409)
        self.assertTrue(self.b("found",task).json["ok"])
        self.assertEqual(self.get()["jobs"][0]["state"],"located")
        self.assertFalse(self.get()["center"]["trial"])

    def test_search_failure_stops(self):
        task=self.manual("search",3,count=4)
        self.assertTrue(self.b("missing",task).json["ok"])
        self.assertEqual(self.get()["center"]["cases"][0]["reason"],"群聊未找到")
        self.assertEqual([r["state"] for r in self.get()["jobs"]].count("cancelled"),3)

    def test_manual_batch_gap(self):
        task=self.manual("custom",2,count=2,gap=90,note="样例")
        self.assertIn("样例（测试",task["text"])
        self.assertEqual(self.b("found",task).status_code,409)
        for op in ("take","submit","confirmed"):self.assertTrue(self.b(op,task).json["ok"])
        self.assertEqual(len(self.get()["jobs"]),2)
        with patch.object(p,"clock",return_value=p.clock()+60):
            self.assertFalse(self.b().json["ok"])
        with patch.object(p,"clock",return_value=p.clock()+91):
            with console.transaction(self.path) as q:q("UPDATE polaris_device SET seen=?",p.clock())
            self.assertNotEqual(self.b().json["job"]["ref"],task["ref"])
        self.post("pause",value=True)
        self.assertEqual(self.b().json["reason"],"paused")

    def test_manual_bounds(self):
        self.setup_pilot()
        body=dict(mode="custom",count=1,gap=30,room=2,vendor=5,title="商品",color="红色",qty="3",unit="件",warehouse="百鑫")
        for bad in (dict(room=4),dict(room=3),dict(room=5),dict(count=6),dict(gap=10),
                    dict(qty="0"),dict(note="@人"),dict(warehouse="仓\n备注"),dict(mode="fault"),dict(title="备货")):
            self.assertEqual(self.post("manualPreview",**(body|bad)).status_code,400,bad)
        for reason in p.center.FAULTS:
            r=self.post("manualPreview",mode="fault",reason=reason,count=1,gap=30,room=4)
            self.assertIn(reason,r.json["parts"][0]["text"])
        self.assertFalse(self.get()["jobs"])

    def test_manual_internal(self):
        job=self.manual("internal")
        for op in ("take","submit","confirmed"):self.assertTrue(self.b(op,job).json["ok"])
        self.assertEqual(len(self.get()["jobs"]),1)

    def test_demo_and_resolve(self):
        job=self.manual()
        self.assertEqual(job["room"],4)
        for op in ("take","submit","confirmed"):self.assertTrue(self.b(op,job).json["ok"])
        c=self.get()["center"]["cases"][0]
        self.assertEqual(c["delivery"],"confirmed")
        for i,status in enumerate((200,400)):
            self.assertEqual(self.post("caseAction",id=c["id"],revision=1,state="已处理").status_code,status)
        self.assertEqual(self.get()["center"]["openCount"],0)

    def test_unbound_and_repair(self):
        self.setup_pilot()
        self.rows=[dict(self.rows[0],vendor=0,issue="厂家归属有冲突或缺失")]
        self.post("center23",revision=0,sent=True,issue=True,posted=False,style="厂家优先")
        self.run_scan()
        self.run_scan()
        self.assertEqual(len(self.get()["jobs"]),1)
        c=self.get()["center"]["cases"][0]
        self.assertEqual(c["reason"],"未找到厂家")
        task=self.b().json["job"]
        self.assertEqual(task["room"],4)
        for op in ("take","submit","confirmed"):self.assertTrue(self.b(op,task).json["ok"])
        body=dict(id=c["id"],revision=c["revision"])
        self.assertEqual(self.post("casePreview",**body).status_code,400)
        self.rows[0].update(vendor=5,issue="")
        proof=self.post("casePreview",**body).json
        self.assertEqual(proof["parts"][0]["room"],2)
        self.assertEqual(self.post("caseRetry",token=proof["token"],**body).status_code,200)
        self.run_scan()
        self.assertEqual(self.post("caseRetry",token=proof["token"],**body).status_code,400)
        self.assertEqual(len(self.get()["jobs"]),2)

    def test_missed_duplicate_and_offline(self):
        self.setup_pilot()
        self.post("center23",revision=0,sent=False,issue=True,posted=False,style="厂家优先")
        self.rows=[dict(self.rows[0],vendor=6),dict(self.rows[1],issue="厂家归属有冲突或缺失")]
        p.suppliers.return_value={5:"测试厂家",6:"未配厂家"}
        self.b()
        self.run_scan()
        self.run_scan()
        self.assertEqual({x["reason"] for x in self.get()["center"]["cases"]},{"厂家未绑定群","厂家归属冲突"})
        with p.store(self.path+".orders") as db:
            p.put(db,"device",dict(at=p.clock()-100))
            p.center.check_connection(db)
            p.center.check_connection(db)
        self.b()
        self.b()
        self.assertEqual(len(self.get()["jobs"]),3)
        self.assertEqual(self.get()["center"]["openCount"],3)

    def test_unverified_grant_not_retryable(self):
        self.setup_pilot()
        self.run_scan()
        job=self.b().json["job"]
        for op in ("take","submit","uncertain"):self.assertTrue(self.b(op,job).json["ok"])
        c=self.get()["center"]["cases"][0]
        self.assertFalse(c["retry"])
        self.assertEqual(self.post("batchComplete",job_ids=[job["id"]]).json["skipped"],1)
        self.assertEqual(self.post("casePreview",id=c["id"],revision=c["revision"]).status_code,400)
        self.assertEqual(self.post("caseAction",id=c["id"],revision=c["revision"],state="已忽略").status_code,400)

    def test_prior_receipts_and_unbound_history_not_alerted(self):
        self.setup_pilot()
        self.post("center23",revision=0,sent=True,issue=True,posted=False,style="厂家优先")
        self.rows=[dict(self.rows[0],ts=p.clock()-60),dict(self.rows[1],id=10,vendor=0)]
        self.run_scan()
        self.assertFalse(self.get()["jobs"])
        self.assertFalse(self.get()["center"]["cases"])

    def test_manual_stale_token_and_device(self):
        self.setup_pilot()
        self.post("pause",value=True)
        args=dict(mode="search",room=1,count=1,gap=30)
        args["token"]=self.post("manualPreview",**args).json["token"]
        self.assertEqual(self.post("manualStart",**args).status_code,400)
        self.b()
        for delta in (dict(room=2),dict(count=2),dict(gap=55),dict(mode="custom")):
            self.assertEqual(self.post("manualStart",**(args|delta)).status_code,400)
        with patch.object(p,"clock",return_value=p.clock()+23):
            self.assertEqual(self.post("manualStart",**args).status_code,400)
        self.assertFalse(self.get()["jobs"])

    def test_lookup_failure_retry_rechecks_live_data(self):
        self.setup_pilot()
        self.rows=self.rows[:1]
        self.post("center23",revision=0,sent=True,issue=True,posted=False,style="厂家优先")
        self.run_scan()
        job=self.b().json["job"]
        self.assertTrue(self.b("unresolved",job).json["ok"])
        self.assertEqual(self.b("take",job).status_code,409)
        self.assertEqual(self.b("unresolved",job).status_code,409)
        case=self.get()["center"]["cases"][0]
        self.assertEqual(case["reason"],"搜索结果不确定")
        self.assertTrue(case["retry"])
        self.assertEqual(self.b().json["job"]["room"],4)
        key=dict(id=case["id"],revision=case["revision"])
        preview=self.post("casePreview",**key).json
        self.rows[0]["color"]="黄色"
        self.assertEqual(self.post("caseRetry",token=preview["token"],**key).status_code,400)
        proof=self.post("casePreview",**key).json
        self.assertIn("黄色",proof["parts"][0]["text"])
        self.assertTrue(self.post("caseRetry",token=proof["token"],**key).json["ok"])
        self.run_scan()
        self.assertEqual([j["state"] for j in self.get()["jobs"]],["queued","cancelled","lookup_failed"])
        self.assertEqual(self.get()["center"]["openCount"],0)
        new=self.b().json["job"]
        self.assertNotEqual(job["id"],new["id"])
        self.assertEqual(new["room"],2)
        for op in ("take","submit","confirmed"):self.assertTrue(self.b(op,new).json["ok"])

    def test_ignore_no_autosend_after_vendor_repair(self):
        self.setup_pilot()
        self.rows=[dict(self.rows[0],vendor=0)]
        self.post("center23",revision=0,sent=True,issue=True,posted=False,style="厂家优先")
        self.run_scan()
        c=self.get()["center"]["cases"][0]
        args=dict(id=c["id"],revision=c["revision"])
        self.assertTrue(self.post("caseAction",state="已忽略",**args).json["ok"])
        self.rows[0]["vendor"]=5
        self.run_scan()
        self.assertEqual(self.post("casePreview",**args).status_code,400)
        self.assertEqual([j["state"] for j in self.get()["jobs"]],["cancelled"])
        self.assertIsNone(self.b().json["job"])

    def test_simulated_alert_never_escalates_to_live_alert(self):
        job=self.manual(count=3)
        self.assertTrue(self.b("missing",job).json["ok"])
        s=self.get()
        self.assertEqual(len(s["jobs"]),3)
        self.assertTrue(all(t["data"]["room"]==4 and t["data"]["trial"] for t in s["jobs"]))
        self.assertFalse(s["center"]["trial"])
        self.assertFalse(any(c["retry"] for c in s["center"]["cases"]))
        self.assertTrue(s["paused"])

    def grouped29(self,warehouse="百鑫仓库"):
        self.setup_pilot()
        self.assertTrue(self.post("center23",revision=0,sent=True,issue=True,posted=False,style="厂家优先").json["ok"])
        self.rows=[dict(row,origin="开单补货",code="SJ112"+str(i+1),title="【茶礼】半斤",color=color,qty="20",
                        warehouse=warehouse if i else "百鑫仓库")
                   for i,(row,color) in enumerate(zip(self.rows,("红色","黄色")))]
        self.poll29=lambda:self.b(desk="ready",current=2,cards29=True).json
        self.assertTrue(self.poll29()["ok"])
        self.run_scan()
        self.run_scan()
        return self.poll29()["job"]

    def bind30(self):
        self.discover25()
        self.setup_pilot()
        self.assertTrue(self.post("center23",revision=0,sent=True,issue=True,posted=False,style="厂家优先").json["ok"])
        self.poll30=lambda:self.b(desk="ready",current=2,cards29=True,supplier30=True).json
        self.assertEqual(self.poll30()["duty"]["bindings"],{})
        self.assertTrue(self.b("dutyNew",**self.body25).json["ok"])
        self.assertTrue(self.post("bind30",base=2,vendor=5,group="研发星光群").json["pending"])
        cfg=self.poll30()["duty"]
        self.assertEqual(cfg["directory"]["5"][:4],["研发星光群","进货群",2,False])
        self.assertNotIn(5,cfg["rooms"])
        self.assertEqual(cfg["rows"]["5"]["state"],"值班已结束")
        self.assertNotIn(5,self.get()["rooms"][1]["vendors"])
        return cfg["bindings"]["研发星光群"]

    def confirm30(self,token):
        data=dict(self.rScan,events=[["研发星光群","群聊",False,"",token]])
        self.assertTrue(self.b("scan25",**data).json["ok"])

    def test_supplier_revision_alignment_and_inflight_card(self):
        self.confirm30(self.bind30())
        self.rows=self.rows[:1]
        self.run_scan()
        job=self.b(desk="ready",current=2,cards29=True,supplier30=True,editor36=True).json["job"]
        self.assertEqual(job["supplier"]["revision"],2)
        self.move24(1)
        with p.store(self.path+".orders") as db:
            directory=p.discovery.catalog(db)
            directory["5"].update(revision=3)
            p.put(db,"directory25",directory)
            self.assertEqual(p.parallel.profiles(db)["5"]["revision"],3)
            self.assertEqual(p.assurance.history(db,p.assurance.midnight(p.clock()))[0][1]["5"]["revision"],3)
        refreshed=self.b(desk="ready",current=2,cards29=True,supplier30=True,editor36=True).json
        self.assertEqual(refreshed["job"]["supplier"]["revision"],refreshed["duty"]["directory"]["5"][2])
        self.assertEqual(refreshed["job"]["tag"],job["tag"])
        for op in ("checkTake","take","submit","confirmed"):
            self.assertTrue(self.b(op,job).json["ok"])
        self.assertEqual(self.audit33()["sent"],1)
        self.rows.append(dict(self.rows[0],id=13,ts=p.clock()))
        self.run_scan()
        with p.store(self.path+".orders") as db:
            self.assertEqual(db.execute("""SELECT json_extract(data,'$.supplier.revision') FROM jobs
                WHERE id=(SELECT job FROM parallel_run WHERE item=13)""").fetchone()[0],3)

    def test_supplier_changed_target_and_late_resend(self):
        self.confirm30(self.bind30())
        self.rows=[dict(self.rows[0],id=1000747)]
        with p.store(self.path+".orders") as db:
            directory=p.discovery.catalog(db)
            for change in (dict(room=6),dict(proof="列表"),dict(revision=1),dict(name="其他厂家群")):
                bad=dict(directory)
                bad["5"]=dict(directory["5"],**change)
                p.put(db,"directory25",bad)
                with self.assertRaisesRegex(ValueError,"厂家群待核实"):
                    p.parallel.destination(db,5)
        self.run_scan()
        case=self.get()["center"]["cases"][0]
        self.assertEqual(case["reason"],"厂家群待核实")
        self.assertIn("厂家群待核实",self.poll30()["job"]["text"])
        key=dict(id="item-1000747",revision=case["revision"])
        self.assertEqual(self.post("casePreview",**key).json["error"],"厂家群待核实")
        self.move24(3601)
        with p.store(self.path+".orders") as db:
            self.assertIsNone(db.execute("SELECT job FROM parallel_run WHERE item=1000747").fetchone()[0])
            directory["5"]["revision"]=3
            # Simulate a pre-upgrade database with an already stale route.
            db.execute("UPDATE config SET v=? WHERE k='directory25'",(p.enc(directory),))
        self.rows[0]["vendor"]=0
        self.assertIn("厂家",self.post("casePreview",**key).json["error"])
        self.rows[0]["vendor"]=5
        preview=self.post("casePreview",**key).json
        self.assertEqual(preview["parts"][0]["supplier"],dict(group="研发星光群",revision=3))
        self.rows[0]["color"]="蓝色"
        self.assertEqual(self.post("caseRetry",token=preview["token"],**key).status_code,400)
        token=self.post("casePreview",**key).json["token"]
        result=self.post("caseRetry",token=token,**key).json
        self.assertTrue(result["ok"])
        self.assertEqual(self.post("caseRetry",token=token,**key).status_code,400)
        with p.store(self.path+".orders") as db:
            run=db.execute("SELECT * FROM parallel_run WHERE item=1000747").fetchone()
            self.assertEqual((run["job"],run["reason"]),(result["job"],""))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM jobs WHERE state='queued'").fetchone()[0],1)
            fault=db.execute("SELECT * FROM fault232 WHERE code=?",(key["id"],)).fetchone()
            self.assertEqual((fault["state"],fault["job"]),("已重新提交",result["job"]))
        job=self.poll30()["job"]
        self.assertEqual(job["id"],result["job"])
        for op in ("take","submit","confirmed"):
            self.assertTrue(self.b(op,job).json["ok"])
        self.assertEqual(self.audit33()["sent"],1)

    def test_recover_route_hold_without_alert_and_resend_next_day(self):
        self.confirm30(self.bind30())
        self.rows=self.rows[:1]
        row=self.rows[0]
        day=p.assurance.midnight(p.clock())
        with p.store(self.path+".orders") as db:
            p.parallel.insert(db,row,None,"自动",0,"old","厂家群待核实")
            p.put(db,"routeCasesRecovered",False)
        self.move24(86400)
        snapshot=self.get()
        self.assertEqual(snapshot["jobs"],[])
        case=snapshot["center"]["cases"][0]
        self.assertTrue(case["retry"])
        self.assertEqual(case["reason"],"厂家群待核实")
        key=dict(id=case["id"],revision=case["revision"])
        with p.store(self.path+".orders") as db:
            routes=p.parallel.profiles(db)
            p.put(db,"routes22",{})
        self.assertIn("尚未配置进货群",self.post("casePreview",**key).json["error"])
        with p.store(self.path+".orders") as db:
            routes["5"].update(since=p.clock(),floor=row["id"])
            p.put(db,"routes22",routes)
        self.assertEqual(self.post("simulate",ids=[row["id"]]).status_code,400)
        preview=self.post("casePreview",**key).json
        self.assertTrue(self.post("caseRetry",token=preview["token"],**key).json["ok"])
        job=self.poll30()["job"]
        for op in ("take","submit","confirmed"):
            self.assertTrue(self.b(op,job).json["ok"])
        with p.store(self.path+".orders") as db:
            self.assertEqual(p.assurance.reconcile(db,day,self.rows,p.clock())["sent"],1)
            next_day=p.assurance.reconcile(db,day+86400,[],p.clock())
            self.assertEqual(sum(next_day[k] for k in p.assurance.COUNTERS),0)

    def test_resend_refuses_orphaned_and_merged_jobs(self):
        self.confirm30(self.bind30())
        self.rows[1].update(origin=self.rows[0]["origin"],color="黄色")
        self.run_scan()
        for state in ("queued","submitted","confirmed"):
            with p.store(self.path+".orders") as db:
                db.execute("UPDATE jobs SET state=?",(state,))
                db.execute("UPDATE parallel_run SET job=NULL")
                for row in self.rows:
                    p.center.register(db,"item-"+str(row["id"]),"厂家群待核实",row,alert=False)
            for row in self.rows:
                result=self.post("casePreview",id="item-"+str(row["id"]),revision=1)
                self.assertEqual(result.status_code,400)
                self.assertRegex(result.json["error"],"合并|重复")

    def test_real_group_fresh_proof_and_new_receipts_only(self):
        token=self.bind30()
        self.b("scan25",**self.rScan)
        self.confirm30("x"*16)
        self.run_scan()
        self.assertIsNone(self.poll30()["job"])
        self.assertEqual(self.post("simulate",ids=[11]).status_code,400)
        p.parallel.watermark.return_value=12
        self.confirm30(token)
        self.assertFalse(self.poll30()["duty"]["bindings"])
        self.run_scan()
        self.assertIsNone(self.poll30()["job"])
        self.rows += [dict(self.rows[0],id=i,code="SJ111"+str(i-12),color=c) for i,c in [(13,"红色"),(14,"黄色")]]
        self.run_scan()
        self.run_scan()
        self.assertEqual(self.b().json["reason"],"upgrade")
        job=self.poll30()["job"]
        self.assertEqual(job["supplier"],dict(group="研发星光群",revision=2))
        from contract22 import from_queue, matches_stored, validate
        old=dict(job,text=job["text"]+"（单号"+job["ref"]+"）")
        self.assertTrue(matches_stored(old))
        self.assertEqual(from_queue(old),job)
        with self.assertRaises(ValueError):
            validate(old)
        wrong=dict(old,ref="9999")
        self.assertFalse(matches_stored(wrong))
        with self.assertRaises(ValueError):
            from_queue(wrong)
        self.assertEqual(job["text"],"商品：刻度半斤\n颜色：红色、黄色\n进货：红色3件、黄色3件\n备注：送至百鑫")
        self.assertEqual(self.post("bind30",base=3,vendor=5,group="其他群").status_code,400)
        for op in ("take","submit","confirmed","confirmed"):self.assertTrue(self.b(op,job).json["ok"])
        self.move24(31)
        card=self.poll30()["job"]
        self.assertEqual(card["room"],4)
        for op in ("take","submit","confirmed"):self.assertTrue(self.b(op,card).json["ok"])
        self.run_scan()
        self.assertEqual(len(self.get()["jobs"]),2)
        self.assertEqual([x["group"] for x in self.post("report",date="2026-12-21").json["rows"]],["研发星光群"]*2)
        self.assertEqual(self.post("simulate",ids=[11]).status_code,400)
        self.assertTrue(self.post("bind30",base=3,vendor=5,group="").json["ok"])
        self.assertIn(5,self.poll30()["duty"]["rooms"])

    def poll33(self,desk="ready",**changes):
        h=dict(v="0.33.0",age=2,pending=0,restarts=0,uptime=200)
        return self.b(desk=desk,current=2,cards29=True,supplier30=True,ops31=True,ops33=True,health33=h|changes).json

    def audit33(self):
        day=p.assurance.midnight(p.clock())
        with p.store(self.path+".orders") as db:
            if not p.cfg(db,"start33"):p.put(db,"start33",p.clock()-200)
            return p.assurance.reconcile(db,day,self.rows,p.clock())

    def test33_merged_rows_have_a_single_notice_and_no_replay(self):
        self.schedule24("2026-12-22 12:30")
        job=self.grouped29()
        self.poll33()
        self.assertEqual(self.audit33()["waiting"],2)
        for op in ("take","submit","confirmed","confirmed"):
            self.assertTrue(self.b(op,job).json["ok"])
        self.assertEqual(self.audit33()["sent"],2)
        data=self.get()["assurance"]["reports"][0]
        self.assertEqual((data["total"],data["notices"]),(2,1))
        self.rows[1]["qty"]="44"
        self.assertEqual(self.audit33()["mismatch"],1)
        self.rows.pop()
        self.assertEqual(self.audit33()["waiting"],1)  # concurrent ERP snapshot grace
        self.move24(90)
        self.assertEqual(self.audit33()["mismatch"],1)
        self.run_scan()
        self.assertEqual(self.get()["center"]["openCount"],1)
        self.assertEqual(sum(x["data"]["kind"]=="进货" for x in self.get()["jobs"]),1)

    def test33_first_boot_keeps_early_receipt_when_supplier_is_rebound(self):
        self.schedule24("2026-12-22 12:30")
        self.setup_pilot()
        self.poll33()
        self.rows=self.rows[:1]
        self.run_scan()
        job=self.poll33()["job"]
        for op in ("take","submit","confirmed"):self.assertTrue(self.b(op,job).json["ok"])
        self.move24(900)
        self.assertTrue(self.post("supplier31",base=2,vendor=5,group="新正式厂家群",
            enabled=True,inherit=True,note="",arrival="").json["ok"])
        with p.store(self.path+".orders") as db:
            db.execute("DELETE FROM routes33")
            p.assurance.bootstrap(db,p.clock())
        self.assertEqual(self.audit33()["sent"],1)
        self.assertEqual(self.audit33()["mismatch"],0)
        self.assertEqual(len(self.get()["jobs"]),1)

    def test33_missing_and_repeated_line_check(self):
        self.schedule24("2026-12-22 12:30")
        self.setup_pilot()
        self.assertEqual(self.audit33()["missing"],0)
        self.move24(100)
        self.assertEqual(self.audit33()["missing"],2)
        self.audit33()
        self.assertEqual(self.get()["center"]["openCount"],2)
        self.assertFalse(self.get()["jobs"])
        self.run_scan()
        with p.store(self.path+".orders") as db:
            db.execute("""INSERT INTO jobs(id,data,state,created,updated,until)
                SELECT 'dup',data,state,created,updated,until FROM jobs LIMIT 1""")
        self.assertEqual(self.audit33()["duplicate"],1)

    def test33_late_confirm_suppresses_pending_alert_without_replaying(self):
        self.schedule24("2026-12-22 12:30")
        self.setup_pilot()
        self.post("center23",revision=0,sent=False,issue=True,posted=False,style="厂家优先")
        self.poll33()
        self.rows=self.rows[:1]
        self.move24(93)
        self.assertEqual(self.audit33()["missing"],1)
        self.poll33()
        self.run_scan()
        task=self.poll33()["job"]
        for op in ("take","submit","confirmed"):self.assertTrue(self.b(op,task).json["ok"])
        self.assertEqual(self.audit33()["sent"],1)
        with p.store(self.path+".orders") as db:
            p.assurance.deliver_reports(db,p.clock())
        self.assertEqual(self.get()["center"]["openCount"],0)
        self.assertEqual(len(self.get()["jobs"]),1)

    def test33_safe_search_backoff_and_no_repeat(self):
        self.schedule24("2026-12-22 12:30")
        self.setup_pilot()
        self.rows=self.rows[:1]
        self.poll33()
        self.run_scan()
        task=self.poll33()["job"]
        for seconds in (45,120):
            self.assertTrue(self.b("unresolved",task).json["deferred"])
            self.assertEqual(self.b("take",task).status_code,409)
            self.assertEqual(self.b("missing",task).status_code,409)
            self.move24(seconds-1)
            self.assertIsNone(self.poll33()["job"])
            self.move24(1)
            self.assertEqual(task,self.poll33()["job"])
        self.assertTrue(self.b("missing",task).json["ok"])
        self.assertEqual(self.get()["jobs"][-1]["state"],"lookup_failed")
        self.assertEqual(self.b("take",task).status_code,409)

    def test33_pending_search_does_not_block_other_jobs(self):
        self.schedule24("2026-12-22 12:30")
        self.setup_pilot()
        self.poll33()
        self.run_scan()
        task=self.poll33()["job"]
        self.assertTrue(self.b("missing",task).json["deferred"])
        other=self.poll33()["job"]
        self.assertNotEqual(task["id"],other["id"])
        self.assertTrue(self.b("multiple",other).json["ok"])
        self.assertEqual(self.get()["assurance"]["retry"],1)
        self.move24(45)
        self.assertTrue(self.b("take",task).json["ok"])
        self.assertEqual(self.b("unresolved",task).status_code,409)
        self.assertTrue(self.b("submit",task).json["ok"])
        self.assertTrue(self.b("uncertain",task).json["ok"])
        self.move24(200)
        self.assertIsNone(self.poll33()["job"])
        self.assertEqual(self.get()["jobs"][-1]["state"],"review")

    def test33_journal_catches_changed_destination_and_duplicate_task_before_entry(self):
        self.schedule24("2026-12-22 12:30")
        self.setup_pilot()
        self.poll33()
        self.run_scan()
        task=self.poll33()["job"]
        with p.store(self.path+".orders") as db:
            db.execute("UPDATE parallel_run SET job=NULL WHERE job=?",(task["id"],))
        self.assertFalse(self.b("take",task).json["ok"])
        self.assertEqual(self.get()["jobs"][-1]["state"],"review")

    def test33_daily_is_once_in_internal_group_and_never_before_install(self):
        self.schedule24("2026-12-22 08:59")
        self.setup_pilot()
        self.rows=[]
        self.poll33()
        def tick():
            with patch.object(p.parallel,"read",return_value=[]):
                p.assurance.run_once(self.path+".orders",None,p.clock())
        tick()
        self.move24(61)
        tick()
        self.assertFalse(self.get()["jobs"])
        self.move24(86400-61)
        self.poll33()
        tick()
        self.assertFalse(self.get()["jobs"])
        self.move24(60)
        tick()
        self.assertFalse(self.get()["jobs"])  # stale desktop heartbeat
        self.poll33()
        tick()
        self.assertEqual(len(self.get()["jobs"]),1)
        self.assertIsNone(self.poll31()["job"])
        job=self.poll33()["job"]
        self.assertEqual((job["room"],job["kind"],job["report33"]["day"]),(4,"进货日报","2026-12-22"))
        self.assertNotIn("测试",job["text"])
        for op in ("take","submit","confirmed","confirmed"):
            self.assertTrue(self.b(op,job).json["ok"])
        tick()
        self.assertEqual(self.get()["assurance"]["last"]["state"],"confirmed")
        self.assertEqual(len(self.get()["jobs"]),1)

    def test33_daily_lookup_retries_are_independent_and_alert_once(self):
        from unittest.mock import Mock
        self.schedule24("2026-12-22 12:30")
        self.setup_pilot()
        self.poll33()
        report=dict(day="2026-12-21",sent=2,waiting=0,failed=0,missing=0,mismatch=0,duplicate=0)
        with p.store(self.path+".orders") as db:
            p.assurance.queue_report(db,"daily-1","进货日报",report,p.clock())
            p.assurance.deliver_reports(db,p.clock())
        job=self.poll33()["job"]
        for i, delay in enumerate((45,120)):
            event=str(i)*32
            for _ in range(2):
                self.assertTrue(self.b("missing",job,eventId=event).json.get("deferred"))
            self.assertIsNone(self.poll33()["job"])
            self.assertEqual(self.b("take",job).status_code,409)
            with p.store(self.path+".orders") as db:
                self.assertFalse(db.execute("SELECT * FROM feishu_incidents WHERE job=?",(job["id"],)).fetchone())
                row=db.execute("SELECT * FROM retries33 WHERE id=?",(job["id"],)).fetchone()
                self.assertEqual((row["attempts"],row["due"]),(i+1,p.clock()+delay))
            self.move24(delay)
            self.assertEqual(self.poll33()["job"]["id"],job["id"])
        for _ in range(2):
            self.assertTrue(self.b("missing",job,eventId="f"*32).json["ok"])
        with p.store(self.path+".orders") as db:
            self.assertEqual(db.execute("SELECT state FROM jobs WHERE id=?",(job["id"],)).fetchone()[0],"lookup_failed")
            self.assertEqual(db.execute("SELECT count(*) FROM trace WHERE op='defer-missing'").fetchone()[0],2)
            self.assertEqual(db.execute("SELECT count(*) FROM feishu_incidents WHERE kind='lookup'").fetchone()[0],1)
            self.assertIsNone(db.execute("SELECT alert FROM fault232 WHERE job=?",(job["id"],)).fetchone()[0])
        import sqlite3
        with sqlite3.connect(self.path+".orders") as db:
            db.row_factory=sqlite3.Row
            client=Mock()
            client.card.return_value="ack"
            self.assertTrue(p.alerts.tick(db,client,p.clock()))
            self.assertFalse(p.alerts.tick(db,client,p.clock()))
            self.assertIn("进货日报",client.card.call_args.kwargs["title"])
            self.assertEqual(client.card.call_count,1)

    def test33_reports_disabled_and_invalid_counts_blocked(self):
        self.setup_pilot()
        self.poll33()
        self.assertTrue(self.post("center23",revision=0,sent=True,posted=False,issue=True,
            style="厂家优先",group="北极星通知中心",daily=False).json["ok"])
        report=dict(day="2026-12-22",sent=2,waiting=0,failed=0,missing=0,mismatch=0,duplicate=0)
        with p.store(self.path+".orders") as db:
            p.assurance.queue_report(db,"daily-1","进货日报",report,p.clock())
            p.assurance.deliver_reports(db,p.clock())
            self.assertIsNone(db.execute("SELECT * FROM jobs").fetchone())
            card=dict(room=4,items=[],ref="2201",kind="进货日报",center31=p.center.target(db),report33=report)
            p.render(card)
            for bad in [dict(room=2),dict(report33=report|{"sent":-1}),dict(report33=report|{"extra":"text"})]:
                with self.assertRaises(ValueError):p.render(card|bad)

    def test33_layout_diagnosis_and_breaker_recovery(self):
        self.schedule24("2026-12-22 12:30")
        self.setup_pilot()
        for desk,reason,count,title,action in [
            ("layout","window",0,"外框","一键平铺"),
            ("composer_not_visible","composer",2,"输入框缺失","可发言"),
            ("composer_not_visible","tripped",3,"3 次","自动解除"),
        ]:
            detail=dict(reason=reason,mask=3,failures=count)
            self.assertTrue(self.poll33(desk,layout=detail)["layoutDiagnostics"])
            with p.store(self.path+".orders") as db:
                self.assertEqual(p.cfg(db,"desk24")["layout"],detail)
                p.assurance.monitor(db,p.clock())
            current=self.get()
            self.assertEqual(current["device"]["health33"]["layout"],detail)
            problem=current["assurance"]["layoutProblem"]
            self.assertIn(title,problem["title"])
            self.assertIn(action,problem["action"])
            self.move24(2)
        self.assertIn("熔断",current["assurance"]["alert"])
        self.assertIn("风控",problem["reason"])
        self.assertEqual(current["center"]["openCount"],1)
        self.poll33()
        with p.store(self.path+".orders") as db:
            p.assurance.monitor(db,p.clock())
            self.assertNotIn("layout",p.cfg(db,"desk24"))
        self.assertIsNone(self.get()["assurance"]["layoutProblem"])
        self.assertEqual(self.get()["center"]["openCount"],0)
        self.assertFalse(self.get()["jobs"])
        for desk,title in [("layout","企微布局异常"),("composer_not_visible","输入框缺失")]:
            self.poll33(desk)
            with p.store(self.path+".orders") as db:
                self.assertIn(title,p.assurance.diagnose(db,p.clock()))

    def test33_reject_invalid_layout_diagnostics(self):
        detail=dict(reason="tripped",mask=3,failures=3)
        for change in [dict(mask=True),dict(mask=16),dict(reason="other"),dict(failures=2),
                       dict(failures=4),dict(text="unexpected")]:
            with self.assertRaises(ValueError):
                p.assurance.telemetries(dict(health33=dict(v="0.35.3",age=1,pending=0,
                    restarts=0,uptime=1,layout=detail|change)))

    def test33_offline_dedup_and_recovery(self):
        self.schedule24("2026-12-22 12:30")
        self.setup_pilot()
        self.poll33()
        def monitor():
            with p.store(self.path+".orders") as db:
                p.put(db,"scan22",dict(ok=True,at=p.clock()))
                p.assurance.monitor(db,p.clock())
            return self.get()["assurance"]["alert"]
        self.move24(91)
        self.assertEqual(monitor(),"设备离线")
        monitor()
        self.assertEqual(self.get()["center"]["openCount"],1)
        self.poll33("missing")
        self.assertEqual(monitor(),"")
        self.move24(95)
        self.poll33("missing")
        self.assertIn("企微",monitor())
        monitor()
        self.assertEqual(self.get()["center"]["openCount"],1)
        self.poll33()
        self.assertEqual(monitor(),"")
        self.assertEqual(self.get()["center"]["openCount"],0)
        self.assertFalse(self.get()["jobs"])

    def poll31(self):
        return self.b(desk="ready",current=2,cards29=True,supplier30=True,ops31=True).json

    def test_pending_group_can_pause_and_excludes_old_orders(self):
        self.discover25()
        self.setup_pilot()
        post=lambda base,enabled:self.post("supplier31",base=base,group="研发星光群",vendor=5,
            enabled=enabled,inherit=False,note="送仓前联系",arrival="")
        self.assertTrue(post(2,True).json["pending"])
        token=self.poll31()["duty"]["bindings"]["研发星光群"]
        self.assertTrue(post(3,False).json["pending"])
        self.confirm30(token)
        self.assertEqual(self.get()["parallel"]["routes"]["5"]["mode"],"off")
        self.run_scan()
        self.assertIsNone(self.poll31()["job"])
        p.parallel.watermark.return_value=12
        self.assertEqual(post(4,True).status_code,200)
        self.rows.append(dict(self.rows[0],id=13))
        self.run_scan()
        card=self.poll31()["job"]
        self.assertTrue(card["text"].endswith("送至百鑫，送仓前联系"))
        self.assertEqual(self.get()["today"]["waiting"],1)
        self.assertEqual(post(5,False).status_code,400)

    def test_ops31_internal_card_duty_and_role_exclusion(self):
        self.discover25()
        self.setup_pilot()
        self.poll31()
        save=lambda group:self.post("center23",revision=0,sent=True,posted=False,issue=True,style="厂家优先",group=group)
        self.assertEqual(save("不是已核实群").status_code,400)
        self.assertEqual(save("北极星测试群").status_code,400)
        self.assertTrue(save("研发星光群").json["ok"])
        self.assertEqual(self.poll31()["duty"]["directory"]["5"][1:4],["内部群",2,False])
        self.assertEqual(self.post("bind30",base=2,vendor=5,group="研发星光群").status_code,400)
        self.assertTrue(self.b("dutyNew",**self.body24).json["ok"])
        self.move24(30)
        self.assertTrue(self.b("dutyCheck",**self.body24).json["ok"])
        self.assertEqual(self.b().json["reason"],"upgrade")
        card=self.poll31()["job"]
        self.assertEqual(card["center31"]["room"],5)
        self.assertIn("编号",card["text"])
        for op in ("take","submit","confirmed"):self.assertTrue(self.b(op,card).json["ok"])
        self.assertEqual(self.poll31()["duty"]["rows"]["1"]["state"],"待回群复核")
        self.assertEqual(self.get()["today"]["sent"],1)

    def test_ops31_exception_cannot_follow_group_change_or_leave_center(self):
        self.discover25()
        self.setup_pilot()
        self.poll31()
        rules=dict(sent=True,posted=False,issue=True,style="厂家优先")
        self.assertTrue(self.post("center23",revision=0,group="研发星光群",**rules).json["ok"])
        with p.store(self.path+".orders") as db:
            p.center.register(db,"no-route","未找到厂家",dict(title="刻度半斤"))
        job=self.poll31()["job"]
        self.assertEqual(job["center31"]["group"],"研发星光群")
        self.assertEqual(job["kind"],"异常提醒")
        self.assertTrue(job["text"].endswith("编号"+job["ref"]+"请核对"))
        self.assertEqual(self.post("center23",revision=1,group="北极星通知中心",**rules).status_code,400)
        for stage in ("take","submit","confirmed"):
            self.assertTrue(self.b(stage,job).json["ok"])
        self.assertTrue(self.post("center23",revision=1,group="北极星通知中心",**rules).json["ok"])
        self.assertEqual(self.get()["jobs"][0]["data"]["center31"]["group"],"研发星光群")
        self.assertEqual(self.poll31()["duty"]["directory"]["5"][1],"客户群")

    def test_ops31_old_binding_unchanged_and_internal_receipt(self):
        self.discover25()
        self.setup_pilot()
        self.poll31()
        self.assertTrue(self.post("center23",revision=0,sent=True,posted=False,issue=True,style="商品优先",group="研发星光群").json["ok"])
        self.assertTrue(self.post("supplier31",base=2,vendor=0,note="到货请联系",arrival="").json["ok"])
        self.assertTrue(self.post("supplier31",base=3,vendor=5,group="北极星测试群2",enabled=True,inherit=True,note="",arrival="").json["ok"])
        self.rows=self.rows[:1]
        self.run_scan()
        job=self.poll31()["job"]
        self.assertIn("到货请联系",job["text"])
        self.assertIn("请勿备货",job["text"])
        for op in ("take","submit","confirmed"):self.assertTrue(self.b(op,job).json["ok"])
        self.move24(31)
        internal=self.poll31()["job"]
        self.assertEqual(internal["center31"]["group"],"研发星光群")
        self.assertIn("编号",internal["text"])
        for op in ("take","submit","confirmed"):self.assertTrue(self.b(op,internal).json["ok"])

    def test_supplier30_unknown_stale_or_reserved(self):
        self.setup_pilot()
        for name in ["北极星通知中心","北极星测试群2","1234","名字\n另起","    ","x"*25]:
            self.assertEqual(self.post("bind30",base=2,vendor=5,group=name).status_code,400)
        self.assertTrue(self.post("bind30",base=2,vendor=5,group="新供应群").json["pending"])
        self.assertEqual(self.post("bind30",base=2,vendor=5,group="旧群").status_code,400)
        self.assertEqual(self.post("route",**dict(self.setting,base=3)).status_code,400)
        cfg=self.b(desk="ready",current=2,cards29=True,supplier30=True).json["duty"]
        self.assertIn("新供应群",cfg["bindings"])
        scan=dict(visible=2,dots=0,other=0,total=0,skipped=0,page=0)
        self.assertEqual(self.b("scan25",scan=scan,events=[["新供应群","列表",False,""]]).status_code,409)
        self.assertTrue(self.b("scan25",scan=scan,events=[["新供应群","群聊",False,"",cfg["bindings"]["新供应群"]]]).json["ok"])
        self.assertEqual(self.b().json["duty"]["directory"]["5"][1],"进货群")

    def test_same_supplier_one_receipt_each_line(self):
        job=self.grouped29()
        self.assertEqual(len(self.get()["jobs"]),1)
        self.assertEqual(job["text"],"商品：茶礼半斤\n颜色：红色、黄色\n进货：红色1件、黄色1件\n备注：送至百鑫（测试2201，请勿备货）")
        self.assertEqual(self.b().json["reason"],"upgrade")
        for op in ("take","submit","confirmed","confirmed"):self.assertTrue(self.b(op,job).json["ok"])
        self.run_scan()
        self.assertEqual([r["state"] for r in self.post("report").json["rows"]],["confirmed","confirmed"])
        self.assertEqual(self.post("simulate",ids=[12]).status_code,400)
        jobs=self.get()["jobs"]
        self.assertEqual(len(jobs),2)
        self.assertIn("茶礼半斤红色1件、黄色1件",jobs[0]["data"]["text"])
        with patch.object(p,"clock",return_value=p.clock()+35):
            card=self.poll29()["job"]
            self.assertEqual(card["room"],4)
            for op in ("take","submit","confirmed"):self.assertTrue(self.b(op,card).json["ok"])
        self.assertEqual(len(self.get()["jobs"]),2)

    def test_changed_secondary_line_blocks_entire_card(self):
        job=self.grouped29()
        self.assertTrue(self.b("take",job).json["ok"])
        self.rows[-1]["color"]="蓝色"
        self.assertFalse(self.b("submit",job).json["ok"])
        self.assertNotIn("通知已发送",str(self.get()["jobs"]))
        self.assertEqual(self.get()["jobs"][-1]["grant_at"],0)

    def test_multiple_rooms_or_warehouses_complete_together(self):
        job=self.grouped29("北区仓库")
        self.assertNotIn("more",job)
        for op in ("take","submit","confirmed"):self.assertTrue(self.b(op,job).json["ok"])
        self.assertEqual(len(self.get()["jobs"]),2)
        with patch.object(p,"clock",return_value=p.clock()+35):
            job2=self.poll29()["job"]
            for op in ("take","submit","confirmed","confirmed"):self.assertTrue(self.b(op,job2).json["ok"])
        self.assertEqual(len(self.get()["jobs"]),3)
        self.assertIn("厂家通知2条",self.get()["jobs"][0]["data"]["text"])
        with patch.object(p,"clock",return_value=p.clock()+70):
            self.assertEqual(self.poll29()["job"]["room"],4)

    def test_no_half_written_job_close_to_expiry(self):
        job=self.grouped29()
        near=self.rows[0]["ts"]+1797
        with console.transaction(self.path) as q:
            q("UPDATE polaris_device SET seen=? WHERE station=?",near,self.sid)
        with patch.object(p,"clock",return_value=near):
            self.assertEqual(self.b("take",job).json["reason"],"expired")
            self.assertEqual(self.get()["jobs"][-1]["state"],"expired")
            self.assertEqual(self.get()["jobs"][-1]["grant_at"],0)

    def test_gifts_skipped_even_if_read_returns_them(self):
        self.setup_pilot()
        row = self.rows[0]
        self.rows = [
            dict(row, id=11, doc="GP-1", gift_request_id=None),
            dict(row, id=12, doc="GP-2", gift_request_id=123),
            dict(row, id=13, doc="PO-20261230-001", gift_request_id=123),
            dict(row, id=14, DOC_NO="gP-4"),
            dict(row, id=15, GIFT_REQUEST_ID=""),
            dict(row, id=16, doc="PO-6", gift_request_id=None),
        ]
        self.run_scan()
        self.run_scan()
        self.assertEqual(len(self.get()["jobs"]), 1)
        with p.store(self.path + ".orders") as db:
            self.assertEqual([r["item"] for r in db.execute("SELECT item FROM parallel_run")], [16])
        job = self.b().json["job"]
        self.assertTrue(self.b("take", job).json["ok"])
        self.assertTrue(self.b("submit", job).json["ok"])

    def test_gift_blocked_before_submit(self):
        self.setup_pilot("sales")
        self.run_scan()
        job = self.b().json["job"]
        self.assertTrue(self.b("take", job).json["ok"])
        self.rows[-1]["gift_request_id"] = 123
        with p.store(self.path + ".orders") as db:
            with self.assertRaisesRegex(ValueError, "礼盒"):
                p.parallel.make(db, self.rows[-1], {5: "测试厂家"}, 2201, "自动")
        self.assertFalse(self.b("submit", job).json["ok"])
        self.assertEqual(self.get()["jobs"][0]["grant_at"], 0)

    def test_parallel_scan_once_per_receipt(self):
        self.setup_pilot()
        self.rows.append(dict(self.rows[0], id=10))
        self.rows.append(dict(self.rows[0], id=13, vendor=8))
        self.rows.append(dict(self.rows[0], id=14, issue="厂家冲突"))
        self.run_scan()
        self.run_scan()
        self.assertEqual(len(self.get()["jobs"]), 2)
        report = self.post("report").json["rows"]
        self.assertEqual(len(report), 3)
        self.assertEqual(report[0]["state"], "skipped")
        self.assertEqual(report[0]["reason"], "厂家冲突")
        job = self.b().json["job"]
        self.assertEqual(job["room"], 2)
        self.assertEqual(job["text"], "商品：刻度半斤\n颜色：红色\n进货：3件\n备注：送至百鑫（测试2201，请勿备货）")
        self.assertNotIn("doc", job)
        for op in ["take", "submit", "confirmed"]:
            self.assertTrue(self.b(op, job).json["ok"])
        self.assertEqual(self.post("mark", item=11, was="未核对", mark="正确").status_code, 200)
        self.assertEqual(self.post("mark", item=11, was="未核对", mark="遗漏").status_code, 400)
        self.assertEqual(self.post("report").json["rows"][-1]["mark"], "正确")
        self.assertEqual(self.post("simulate", ids=[11]).status_code, 400)
        self.assertEqual(len(self.get()["jobs"]), 2)

    def test_four_line_template_amount_and_warehouse(self):
        self.setup_pilot()
        self.rows[0].update(title="【岩味】半斤", color="黄色", qty="20")
        self.rows[1].update(warehouse="北区仓库", qty="27", pack=0)
        plan=self.post("simulate",ids=[11,12]).json["parts"]
        self.assertEqual(plan[0]["text"], "商品：岩味半斤\n颜色：黄色\n进货：1件\n备注：送至百鑫（测试2201，请勿备货）")
        self.assertIn("进货：27套\n备注：送至北区",plan[1]["text"])
        cfg=self.setting | dict(base=2,template=p.parallel.DEFAULT_TEMPLATE.replace("\n","\r\n")+"，{进货备注}",note="上午")
        self.assertIn("备注：送至百鑫，上午", self.post("proof",**cfg).json["text"])
        for invalid in ["\n额外","@全体","{数量}","\r","，{进货备注}，{进货备注}"]:
            self.assertEqual(self.post("proof",**(cfg|dict(template=p.parallel.DEFAULT_TEMPLATE+invalid))).status_code,400)
        self.assertFalse(self.get()["jobs"])

    def test_receipt_cancelled_before_submit(self):
        self.setup_pilot("sales")
        self.run_scan()
        self.assertEqual(len(self.get()["jobs"]), 1)
        job = self.b().json["job"]
        self.assertTrue(self.b("take", job).json["ok"])
        self.rows.pop()
        self.assertFalse(self.b("submit", job).json["ok"])
        self.assertEqual(self.get()["jobs"][0]["state"], "review")
        self.assertEqual(self.get()["jobs"][0]["grant_at"], 0)

    def test_template_versions(self):
        self.setup_pilot("observe")
        self.run_scan()
        self.assertFalse(self.get()["jobs"])
        for patchdata in [
            dict(group="北极星测试群23"),
            dict(group="北极星测试群2 "),
            dict(group="其它"),
            dict(template="{客户}"),
            dict(template="{商品明细}"),
            dict(template="{商品明细}{仓库}@员工"),
            dict(template="{商品明细}{仓库}123456789"),
        ]:
            self.assertEqual(
                self.post("route", **(self.setting | dict(base=2) | patchdata)).status_code, 400
            )
        rule = self.setting | dict(base=2, template="{商品明细}至{仓库}{进货备注}", note="核对")
        self.assertIn("至百鑫核对", self.post("proof", **rule).json["text"])
        self.assertEqual(self.post("route", **rule).status_code, 200)
        self.assertEqual(self.post("route", **rule).status_code, 400)
        self.assertEqual(len(self.get()["parallel"]["history"]), 2)

    def test_manual_replay_does_not_resend_on_scan(self):
        self.setup_pilot()
        ids = [12, 11]
        plan = self.post("simulate", ids=ids).json
        self.assertEqual(len(plan["parts"]), 2)
        self.assertEqual(self.post("replay", ids=ids, token="stale").status_code, 400)
        self.assertEqual(self.post("replay", ids=ids, token=plan["token"]).status_code, 200)
        self.assertEqual(self.post("replay", ids=ids, token=plan["token"]).status_code, 400)
        self.run_scan()
        self.assertEqual(len(self.get()["jobs"]), 2)
        self.assertEqual({x["mode"] for x in self.post("report").json["rows"]}, {"回放"})

    def test_cannot_dispatch_for_changed_receipt(self):
        self.setup_pilot()
        self.run_scan()
        job = self.b().json["job"]
        self.rows[0]["color"] = "绿色"
        self.assertFalse(self.b("take", job).json["ok"])

    def test_enabled_route_stops_on_detach(self):
        self.setup_pilot()
        self.assertEqual(self.post("config", rooms=p.defaults(), base=2).status_code, 200)
        self.run_scan()
        self.assertEqual(self.get()["parallel"]["routes"]["5"]["mode"], "off")
        self.assertFalse(self.get()["jobs"])
