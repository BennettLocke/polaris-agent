"""Offline tests. No test connects to the real ERP endpoint."""
import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import purchase as p
import wecom_alert as push


class InventoryAlerts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "purchase.sqlite3")
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        push.init(self.db)

    def seed(self, key="source"):
        with self.db:
            push.enqueue(self.db, key, "进货资料异常", "厂家未绑定群", dict(vendor="甲厂", doc="PO-1"), 100)

    def records(self):
        return self.db.execute("SELECT state,attempts,due FROM wecom_alert_outbox").fetchall()

    def test_restart_and_http_contract(self):
        self.seed()
        self.db.close()
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        with patch.object(push.http.client, "HTTPConnection") as connection:
            client = connection.return_value
            client.getresponse.return_value.status = 200
            self.assertTrue(push.tick(self.db, push.DEFAULT_URL, "test-secret"))
            connection.assert_called_once_with("127.0.0.1", 8080, timeout=5)
            method, path, body, headers = client.request.call_args.args
            self.assertEqual((method, path), ("POST", "/api/internal/wecom/push-group"))
            self.assertEqual(headers, {"Content-Type": "application/json", "Authorization": "Bearer test-secret"})
            data = json.loads(body)
            self.assertEqual(set(data), {"event_id", "title", "lines", "url"})
            self.assertTrue(0 < len(data["event_id"]) <= 128)
            self.assertEqual(data["url"], "https://ai.513sjbz.com/admin/polaris")
            self.assertEqual(data["title"], "进货资料异常")
            self.assertEqual(data["lines"][:2], ["目标群/厂家：甲厂", "原因：厂家未绑定群"])
            self.assertIn("PO-1", data["lines"][2])
            client.close.assert_called_once()
            self.seed()
            with sqlite3.connect(self.path) as restarted:
                self.assertFalse(push.tick(restarted, push.DEFAULT_URL, "test-secret"))
            client.request.assert_called_once()
            self.assertEqual(self.records()[0][:2], ("sent", 1))

    def test_no_writer_lock_during_http_and_stable_event_id(self):
        self.seed()

        def post(*args):
            with sqlite3.connect(self.path, timeout=0) as other:
                other.execute("CREATE TABLE concurrent_writer(value)")
            raise TimeoutError("sensitive response")

        with patch.object(push, "post", side_effect=post), patch.object(push.time, "time", return_value=100):
            self.assertTrue(push.tick(self.db, "url", "secret"))
        self.assertEqual(self.records(), [("pending", 1, 130)])
        self.assertTrue(self.db.execute("SELECT 1 FROM sqlite_master WHERE name='concurrent_writer'").fetchone())

    def test_retry_cap_and_no_recursive_delivery(self):
        self.seed()
        with patch.object(push, "post", side_effect=[503, 504, ConnectionError(), 503]) as post, \
                patch.object(push.time, "time") as clock, self.assertLogs(push.LOG, "ERROR") as logs:
            for i, (now, due) in enumerate(((100,130), (130,220), (220,400), (400,400)), 1):
                clock.return_value = now
                self.assertTrue(push.tick(self.db, "url", "secret"))
                self.assertEqual(self.records(), [("pending" if i < 4 else "dead", i, due)])
                clock.return_value = due-1
                self.assertFalse(push.tick(self.db, "url", "secret"))
            clock.return_value = 9999
            self.assertFalse(push.tick(self.db, "url", "secret"))
            self.assertEqual(len({c.args[2] for c in post.call_args_list}), 1)
        self.assertEqual(len(logs.output), 1)
        self.assertNotIn("secret", str(logs.output))

    def test_permanent_errors(self):
        for code in (400,403,502):
            self.seed(str(code))
            with patch.object(push,"post",return_value=code), self.assertLogs(push.LOG, "ERROR"):
                self.assertTrue(push.tick(self.db, "url", "secret"))
                self.assertFalse(push.tick(self.db, "url", "secret"))
        self.assertEqual([r[:2] for r in self.records()], [("dead",1)]*3)

    def test_missing_token_and_one_daemon(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(push.threading, "Thread") as thread:
            with self.assertLogs(push.LOG, "WARNING"):
                push.start(self.path)
            thread.assert_not_called()
            os.environ["POLARIS_ERP_WECOM_PUSH_TOKEN"] = "fake"
            push.start(self.path)
            thread.assert_called_once()
            self.assertTrue(thread.call_args.kwargs["daemon"])
            thread.return_value.start.assert_called_once()

    def test_stages_transaction_and_exclusions(self):
        with p.store(self.path) as db:
            for key, attrs in (("real",{}), ("trial",dict(trial=True)), ("center",dict(room=4)),
                               ("uv",dict(kind="工作提醒")), ("channel",dict(kind="通道回复"))):
                task = dict(dict(kind="进货",room=2,ref="2201",vendor=5),**attrs)
                db.execute("INSERT INTO jobs(id,ord,state,data) VALUES(?,?,'queued',?)",
                           (key,"PO-8",p.enc(task)))
                row = db.execute("SELECT * FROM jobs WHERE id=?", (key,)).fetchone()
                for state in ("review","review","unsent","expired","failed","lookup_failed","lookup_failed"):
                    p.center.transition(db,row,state)
            self.assertFalse(self.records())
        titles = [json.loads(r[0])["title"] for r in self.db.execute("SELECT payload FROM wecom_alert_outbox")]
        self.assertCountEqual(titles, ["进货通知待人工核对","进货通知未发送成功","进货通知未找到目标群"])

    def test_each_failure_creates_an_alert_and_rolls_back_with_business(self):
        for state in ("expired", "unsent", "failed"):
            with p.store(self.path) as db:
                task = dict(kind="进货",room=2,ref="2201",vendor=5)
                db.execute("INSERT INTO jobs(id,ord,state,data) VALUES(?,?,'queued',?)",
                           (state,"PO-8",p.enc(task)))
                row = db.execute("SELECT * FROM jobs WHERE id=?", (state,)).fetchone()
                p.transition(db,row,state,"超时")
        with self.assertRaises(RuntimeError), p.store(self.path) as db:
            p.center.register(db,"item-1","未找到厂家",{"id":1})
            raise RuntimeError("rollback")
        self.assertEqual(len(self.records()), 3)
