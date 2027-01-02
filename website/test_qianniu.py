"""Server-side tests for Qianniu upload acknowledgements in website/purchase.py."""

import unittest

import purchase as p
import test_purchase


class QianniuChannelTests(unittest.TestCase):
    setUp = test_purchase.Purchases.setUp
    for method in ("get", "post", "b", "queue", "move24", "schedule24", "discover25"):
        locals()[method] = getattr(test_purchase.Purchases, method)

    def poll_b(self, *, qianniu=True, editor36=True, ops31=False):
        kw = {}
        if editor36:
            kw["editor36"] = True
        if qianniu:
            kw["qianniu"] = True
        if ops31:
            kw.update(desk="ready", current=0, cards29=True, supplier30=True, ops31=True)
        return self.b("poll", **kw)

    def test_capability_handshake_gates_upload_and_delivery(self):
        ev = "a" * 64
        # Before client advertises qianniu=True, upload is rejected (409)
        r0 = self.b("poll", editor36=True)
        self.assertEqual(r0.status_code, 200)
        self.assertTrue(r0.json.get("qianniu"))
        bad = self.b("qianniu", eventId=ev, result="success")
        self.assertEqual(bad.status_code, 409)

        # After client advertises qianniu=True, upload succeeds
        self.assertEqual(self.poll_b(qianniu=True).status_code, 200)
        ok = self.b("qianniu", eventId=ev, result="success")
        self.assertEqual(ok.status_code, 200, ok.data)
        self.assertTrue(ok.json["ok"])
        self.assertEqual(ok.json["eventId"], ev)
        job_id = ok.json["jobId"]

        self.assertEqual(len(job_id),32)
        for capable in (True, False):
            response=self.poll_b(qianniu=capable)
            self.assertIsNone(response.json["job"])
            self.assertFalse(response.json["hasPending"])

    def test_idempotency_conflict_and_schema_rejection(self):
        self.assertEqual(self.poll_b(qianniu=True).status_code, 200)
        ev = "b" * 64
        first = self.b("qianniu", eventId=ev, result="unknown")
        self.assertEqual(first.status_code, 200, first.data)
        # Re-uploading identical eventId + result is idempotent (no duplicate job)
        again = self.b("qianniu", eventId=ev, result="unknown")
        self.assertEqual(again.status_code, 200, again.data)
        self.assertEqual(again.json["jobId"], first.json["jobId"])
        with p.store(self.path + ".orders") as db:
            count = db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
            self.assertEqual(db.execute("SELECT count(*) FROM qianniu_events").fetchone()[0], 1)
        self.assertEqual(count, 0)

        # Re-uploading same eventId with a different result fails closed (409)
        conflict = self.b("qianniu", eventId=ev, result="success")
        self.assertEqual(conflict.status_code, 409)

        # Invalid eventId/result values fail closed (409)
        for payload in (
            dict(eventId="short", result="success"),
            dict(eventId=123, result="success"),
            dict(eventId="c" * 64, result="other"),
        ):
            res = self.b("qianniu", **payload)
            self.assertEqual(res.status_code, 409, payload)

        # Extra fields (attempting to override room, text, or center31) rejected at schema gate (400)
        for payload in (
            dict(eventId="c" * 64, result="success", room=5),
            dict(eventId="c" * 64, result="success", text="任意内容"),
            dict(eventId="c" * 64, result="success", center31={"room": 5, "group": "其他群", "revision": 1}),
        ):
            res = self.b("qianniu", **payload)
            self.assertEqual(res.status_code, 400, payload)

    def test_dynamic_center_cannot_reenable_delivery(self):
        self.discover25()
        self.assertEqual(self.poll_b(qianniu=True, ops31=True).status_code, 200)
        rev = self.get()["center"]["rules"]["revision"]
        change = self.post(
            "center23",
            revision=rev,
            group="研发星光群",
            sent=True,
            posted=True,
            issue=True,
            style="商品优先",
        )
        self.assertEqual(change.status_code, 200, change.data)
        # Confirm center.target is now redirected away from room 4
        with p.store(self.path + ".orders") as db:
            self.assertEqual(p.center.target(db)["room"], 5)

        res = self.b("qianniu", eventId="d"*64, result="unknown")
        self.assertEqual(res.status_code, 200, res.data)
        self.assertIsNone(self.poll_b(qianniu=True, ops31=True).json["job"])
        self.assertFalse(self.get()["jobs"])

    def test_legacy_event_conflict_and_late_receipt(self):
        self.poll_b()
        event = dict(eventId="e"*64, result="success")
        key = p.digest(["qianniu", self.sid, event["eventId"]])[:32]
        task = dict(id=key, kind="内部通知", room=4, origin="内部", vendor=0, priority=1,
                    ref="2201", config=1, qianniu=event)
        task["text"] = p.render(task)
        with p.store(self.path+".orders") as db:
            db.execute("INSERT INTO jobs(id,state,data,updated,grant_at) VALUES(?,'submitted',?,?,?)",
                       (key,p.enc(task),p.clock(),p.clock()))
        self.assertEqual(self.b("qianniu", **event).json["jobId"], key)
        self.assertEqual(self.b("qianniu",eventId=event["eventId"],result="unknown").status_code,409)
        self.assertTrue(self.b("confirmed",dict(task,tag=p.digest(task))).json["ok"])
        self.assertEqual(self.get()["jobs"][0]["state"],"confirmed")


if __name__ == "__main__":
    unittest.main()
