import sqlite3
import time
import unittest
from io import BytesIO
from unittest.mock import Mock, patch
from urllib.error import HTTPError

import feishu_alert as alerts
import purchase as p
import test_purchase


class Incidents(unittest.TestCase):
    setUp = test_purchase.Purchases.setUp
    for method in ("post", "b", "queue"):
        locals()[method] = getattr(test_purchase.Purchases, method)

    def setup_clock(self):
        self.now = int(time.time())
        clock = patch.object(p, "clock", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.client = Mock()
        self.client.card.side_effect = ["first", "last", "new"]
        self.db = sqlite3.connect(self.path + ".orders")
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)

    def heartbeat(self):
        with test_purchase.console.transaction(self.path) as q:
            q("UPDATE polaris_device SET seen=?", self.now)
        self.assertEqual(self.b().status_code, 200)

    def tick(self, elapsed):
        return alerts.tick(self.db, self.client, self.now + elapsed)

    def levels(self):
        for t, expected in [
            (299, False),
            (300, True),
            (300, False),
            (899, False),
            (900, True),
            (900, False),
            (1799, False),
            (1800, True),
            (1800, True),
            (1800, False),
            (3600, False),
        ]:
            self.assertEqual(self.tick(t), expected, t)
        self.assertEqual([c.args[0] for c in self.client.sms.call_args_list], ["first", "last"])
        cards = self.client.card.call_args_list
        self.assertEqual([c.args[1] for c in cards], ["L1", "L3"])
        self.assertNotEqual(cards[0].args[0], cards[1].args[0])

    def test_offline_levels_and_new_period(self):
        self.setup_clock()
        self.heartbeat()
        self.levels()
        self.assertIn("离线", self.client.card.call_args.kwargs["title"])
        self.now += 3601
        self.heartbeat()
        self.assertTrue(self.db.execute("SELECT closed FROM feishu_incidents").fetchone()[0])
        self.assertFalse(self.tick(299))
        self.assertTrue(self.tick(300))
        self.assertEqual(self.db.execute("SELECT count(*) FROM feishu_incidents").fetchone()[0], 2)

    def test_recovery_during_authentication(self):
        self.setup_clock()
        self.heartbeat()

        def recover():
            self.now += 300
            self.heartbeat()

        self.client.prepare.side_effect = recover
        self.assertTrue(self.tick(300))
        self.client.card.assert_not_called()

    def timeout(self, submit):
        self.setup_clock()
        job = self.queue()
        self.assertTrue(self.b("take", job).json["ok"])
        if submit:
            self.assertTrue(self.b("submit", job).json["ok"])
        self.now += 91
        self.heartbeat()
        self.assertEqual(
            self.db.execute("SELECT state FROM jobs WHERE id=?", (job["id"],)).fetchone()[0],
            "review",
        )
        return job

    def test_submitted_review_and_offline_are_independent(self):
        job = self.timeout(True)
        self.assertTrue(self.tick(300))
        self.assertTrue(self.tick(300))
        self.assertFalse(self.tick(300))
        self.assertEqual(self.post("verified", id=job["id"]).status_code, 200)
        self.assertTrue(self.tick(900))
        self.assertFalse(self.tick(900))
        self.assertEqual(self.client.sms.call_count, 1)

    def test_duplicate_review_does_not_restart_or_duplicate_editor(self):
        job = self.timeout(False)
        with self.db:
            alerts.review_timeout(self.db, job["id"], self.now + 100)
            self.db.execute("INSERT INTO editor36(job,since) VALUES('other',100)")
            alerts.review_timeout(self.db, "other", self.now)
        self.assertEqual(
            [tuple(r) for r in self.db.execute("SELECT job,since FROM feishu_incidents")],
            [(job["id"], self.now)],
        )

    def test_recovery_before_sms(self):
        self.setup_clock()
        self.heartbeat()
        self.assertTrue(self.tick(300))
        self.now += 310
        self.heartbeat()
        for _ in range(7):
            self.now += 90
            self.heartbeat()
            self.assertFalse(self.tick(0))
        self.client.sms.assert_not_called()
        self.assertTrue(self.db.execute("SELECT closed FROM feishu_incidents").fetchone()[0])

    def test_reserved_review_levels_and_close(self):
        job = self.timeout(False)
        with self.db:
            self.db.execute("DELETE FROM config WHERE k='device'")
        self.levels()
        self.assertIn("待核对", self.client.card.call_args.kwargs["title"])
        self.assertEqual(self.post("verified", id=job["id"]).status_code, 200)
        self.assertTrue(self.db.execute("SELECT closed FROM feishu_incidents").fetchone()[0])


class Failures(unittest.TestCase):
    def setUp(self):
        self.db = db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        alerts.init(db)
        db.execute("CREATE TABLE jobs(id,state,data,ord)")
        db.execute("INSERT INTO jobs VALUES('j','review','{\"room\":1}','doc')")
        db.execute("INSERT INTO editor36(job,since,step,first_id) VALUES('j',100,1,'first')")
        db.commit()
        self.client = alerts.Feishu(
            {
                "FEISHU_ALERT_SITE_URL": "https://example.invalid",
                "FEISHU_ALERT_RECEIVE_ID": "private",
            }
        )
        self.client.token = "secret"
        self.client.expires = float("inf")

    def test_http_and_business_failures_then_success(self):
        body = b'{"code":230001,"msg":"private","error":{"field_violations":[{"field":"user_id_list","description":"private"}]}}'
        error = HTTPError("private", 400, "secret", {}, BytesIO(body))
        with patch.object(
            alerts, "urlopen", side_effect=[error, BytesIO(body), BytesIO(b'{"code":0}')]
        ) as send:
            with self.assertLogs(level="ERROR") as log:
                self.assertTrue(alerts.tick(self.db, self.client, 1000))
                self.assertFalse(alerts.tick(self.db, self.client, 1059))
                self.assertTrue(alerts.tick(self.db, self.client, 1060))
            self.assertEqual(self.db.execute("SELECT step FROM editor36").fetchone()[0], 1)
            self.assertFalse(alerts.tick(self.db, self.client, 1239))
            self.assertTrue(alerts.tick(self.db, self.client, 1240))
            self.assertEqual(send.call_count, 3)
        self.assertEqual(self.db.execute("SELECT step FROM editor36").fetchone()[0], 2)
        history = [
            tuple(r)
            for r in self.db.execute("SELECT status,reason FROM feishu_attempts ORDER BY rowid")
        ]
        self.assertEqual([r[0] for r in history], ["failed", "failed", "accepted"])
        for value in ("urgent_sms", "400", "230001", "user_id_list"):
            self.assertIn(value, history[0][1])
        self.assertNotRegex(str(history) + str(log.output), "private|secret")

    def test_sms_quota_falls_back_per_message_and_reaches_l3(self):
        quota = b'{"code":230024}'
        ok = b'{"code":0}'
        replies = [HTTPError("url", 400, "", {}, BytesIO(quota)), BytesIO(ok),
                   BytesIO(b'{"code":0,"data":{"message_id":"last"}}'), BytesIO(quota), BytesIO(ok)]
        with patch.object(alerts, "urlopen", side_effect=replies) as send:
            for now in (1000, 1900, 1900):
                self.assertTrue(alerts.tick(self.db, self.client, now))
            self.assertFalse(alerts.tick(self.db, self.client, 9999))
        calls = [c.args[0] for c in send.call_args_list]
        self.assertEqual([req.full_url.split("messages")[1].split("?")[0] for req in calls],
                         ["/first/urgent_sms", "/first/urgent_app", "",
                          "/last/urgent_sms", "/last/urgent_app"])
        for sms, app in ((calls[0], calls[1]), (calls[3], calls[4])):
            self.assertEqual((app.get_method(), app.data), ("PATCH", sms.data))
            self.assertIn("user_id_type=open_id", app.full_url)
        self.assertEqual(tuple(self.db.execute(
            "SELECT step,first_id,last_id,retry FROM editor36").fetchone()), (4,"first","last",0))

    def test_quota_app_timeout_is_not_retried(self):
        with patch.object(alerts, "urlopen", side_effect=[
            BytesIO(b'{"code":230024}'), TimeoutError()
        ]) as send, self.assertLogs(level="ERROR"):
            self.assertTrue(alerts.tick(self.db, self.client, 1000))
            self.assertFalse(alerts.tick(self.db, self.client, 9999))
        self.assertEqual(send.call_count, 2)
        self.assertEqual(tuple(self.db.execute("SELECT status,reason FROM feishu_attempts").fetchone()),
                         ("unknown", "urgent_app TimeoutError"))

    def test_quota_app_rejections_share_the_attempt_cap(self):
        with patch.object(alerts, "urlopen", side_effect=lambda *a, **k:
                          BytesIO(b'{"code":230024}')) as send, self.assertLogs(level="ERROR"):
            for now in (1000, 1060, 1240):
                self.assertTrue(alerts.tick(self.db, self.client, now))
            self.assertFalse(alerts.tick(self.db, self.client, 9999))
        self.assertEqual(send.call_count, 6)
        self.assertEqual(tuple(self.db.execute("SELECT step,retry FROM editor36").fetchone()), (1,-1))

    def test_invalid_receiver_capped_without_advancement(self):
        with patch.object(
            alerts,
            "urlopen",
            side_effect=lambda *a, **kw: BytesIO(
                b'{"code":0,"data":{"invalid_user_id_list":["private"]}}'
            ),
        ) as send:
            with self.assertLogs(level="ERROR"):
                for now in (1000, 1060, 1240, 9999):
                    alerts.tick(self.db, self.client, now)
            self.assertEqual(send.call_count, 3)
        self.assertEqual(self.db.execute("SELECT step FROM editor36").fetchone()[0], 1)

    def test_timeout_without_ack_is_not_automatically_replayed(self):
        with patch.object(alerts, "urlopen", side_effect=TimeoutError("secret")) as send:
            with self.assertLogs(level="ERROR") as log:
                self.assertTrue(alerts.tick(self.db, self.client, 1000))
                self.assertFalse(alerts.tick(self.db, self.client, 9999))
            self.assertEqual(send.call_count, 1)
        self.assertNotIn("secret", str(log.output))
        self.assertEqual(
            self.db.execute("SELECT status FROM feishu_attempts").fetchone()[0], "unknown"
        )
        self.assertEqual(self.db.execute("SELECT step FROM editor36").fetchone()[0], 1)

    def test_crash_in_flight_does_not_replay_sms(self):
        self.assertIsNotNone(alerts.claim(self.db, 1000))
        with patch.object(alerts, "urlopen") as send:
            self.assertFalse(alerts.tick(self.db, self.client, 1001))
            with self.assertLogs(level="ERROR"):
                self.assertFalse(alerts.tick(self.db, self.client, 1060))
            self.assertFalse(alerts.tick(self.db, self.client, 9999))
            send.assert_not_called()
        self.assertEqual(
            self.db.execute("SELECT status FROM feishu_attempts").fetchone()[0], "unknown"
        )

    def test_l3_failure_retries_only_the_sms(self):
        with self.db:
            self.db.execute("UPDATE editor36 SET step=2")
        api = Mock()
        api.card.return_value = "last"
        api.sms.side_effect = [alerts.Rejected("code=230001"), None]
        with self.assertLogs(level="ERROR"):
            self.assertTrue(alerts.tick(self.db, api, 1900))
            self.assertTrue(alerts.tick(self.db, api, 1900))
        self.assertEqual(self.db.execute("SELECT step FROM editor36").fetchone()[0], 3)
        self.assertTrue(alerts.tick(self.db, api, 1960))
        self.assertFalse(alerts.tick(self.db, api, 9999))
        api.card.assert_called_once()
        self.assertEqual([c.args for c in api.sms.call_args_list], [("last",), ("last",)])
