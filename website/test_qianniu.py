"""Server-side tests for Qianniu g=4 locked notification channel in website/purchase.py."""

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

        # Older client without qianniu=True does NOT receive the qianniu job
        legacy = self.b("poll", editor36=True)
        self.assertEqual(legacy.status_code, 200)
        self.assertIsNone(legacy.json["job"])
        self.assertTrue(legacy.json["hasPending"])

        # Capable client receives the locked g=4 job
        polled = self.poll_b(qianniu=True)
        self.assertEqual(polled.status_code, 200)
        job = polled.json["job"]
        self.assertEqual(job["id"], job_id)
        self.assertEqual(job["room"], 4)
        self.assertEqual(job["kind"], "内部通知")
        self.assertEqual(job["text"], "淘宝有客户咨询 已经转入您的千牛")
        self.assertNotIn("center31", job)
        self.assertEqual(job["qianniu"], {"eventId": ev, "result": "success"})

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
        self.assertEqual(count, 1)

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

    def test_hardcoded_g4_ignores_dynamic_center_redirect_and_full_delivery_lifecycle(self):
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

        # Upload a qianniu failure alert — must STILL be hardcoded to room=4, never redirected!
        ev = "d" * 64
        res = self.b("qianniu", eventId=ev, result="unknown")
        self.assertEqual(res.status_code, 200, res.data)
        polled = self.poll_b(qianniu=True, ops31=True)
        self.assertEqual(polled.status_code, 200)
        job = polled.json["job"]
        self.assertEqual(job["room"], 4)
        self.assertNotIn("center31", job)
        self.assertEqual(job["text"], "淘宝有客户咨询，转接失败或未确认，请手动接管")

        # Complete full Lab22 device transaction: checkTake -> take -> checkSubmit -> submit -> confirmed
        for op in ("checkTake", "take", "checkSubmit", "submit", "confirmed"):
            step = self.b(op, job)
            self.assertEqual(step.status_code, 200, (op, step.data))
            self.assertTrue(step.json["ok"], (op, step.json))

        snap = self.get()
        self.assertEqual(len(snap["jobs"]), 1)
        self.assertEqual(snap["jobs"][0]["state"], "confirmed")
        self.assertEqual(snap["jobs"][0]["data"]["room"], 4)

    def test_uncertain_delivery_transitions_to_review_cleanly(self):
        self.assertEqual(self.poll_b(qianniu=True).status_code, 200)
        ev = "e" * 64
        self.assertEqual(self.b("qianniu", eventId=ev, result="success").status_code, 200)
        job = self.poll_b(qianniu=True).json["job"]
        for op in ("checkTake", "take", "checkSubmit", "submit", "uncertain"):
            step = self.b(op, job)
            self.assertEqual(step.status_code, 200, (op, step.data))
            self.assertTrue(step.json["ok"], (op, step.json))
        snap = self.get()
        self.assertEqual(snap["jobs"][0]["state"], "review")


if __name__ == "__main__":
    unittest.main()
