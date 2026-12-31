"""Offline queue, compatibility and transaction fault injection."""
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import purchase as p
import test_purchase
import test_reminder37 as uv


class Chassis19(unittest.TestCase):
    setUp = test_purchase.Purchases.setUp
    for name in ("queue", "get", "post", "b"):
        locals()[name] = getattr(test_purchase.Purchases, name)
    orders_path = uv.Reminder37Tests.orders_path
    save_config = uv.Reminder37Tests.save_config
    poll_b = uv.Reminder37Tests.poll_b

    def poll_as(self, version):
        return self.c.post("/api/polaris-agent/purchase",
            json=dict(op="poll", worker="0.25.1", station=self.sid),
            headers={"Authorization": "Bearer " + self.key, "X-Polaris-Client": version}).json

    def test_9999_then_10000_old_and_new_client(self):
        with p.store(self.orders_path) as db:
            p.put(db, "seq", 9998)
            p.assurance.monitor(db, p.clock())
            self.assertTrue(db.execute("SELECT 1 FROM fault232 WHERE code='capacity-four'").fetchone())
        old = self.queue()
        self.assertEqual(old["ref"], "9999")
        self.assertEqual(self.poll_as("0.37.18")["job"], old)
        for action in ("take", "submit", "confirmed"):
            self.assertTrue(self.b(action, old).json["ok"])
        with p.store(self.orders_path) as db:
            p.put(db, "cool", 0)
        self.assertEqual(self.poll_as("0.37.18")["reason"], "upgrade")
        new = self.poll_as("0.37.19")["job"]
        self.assertEqual(new["ref"], "10000")
        self.assertEqual(p.render(new), new["text"])
        self.assertEqual({x["data"]["ref"] for x in self.get()["jobs"]}, {"9999","10000","10001"})

    def test_daily_rollback_independent_ticks(self):
        called = []
        def broken(db, now):
            p.put(db, "shouldRollback", True)
            raise RuntimeError("injected")
        def record(name):
            return lambda path, now: called.append(name)
        with patch.object(p.assurance, "deliver_reports", broken), \
             patch.object(p.assurance, "reconcile_period"), \
             patch.object(p.reminder, "tick", record("uv")), \
             patch.object(p.qianniu_print, "tick", record("print")), \
             patch.object(p.bag_reminder, "tick", record("bag")):
            p.assurance.run_once(self.orders_path, None, p.clock())
        self.assertCountEqual(called, ["uv", "print", "bag"])
        with p.store(self.orders_path) as db:
            self.assertIsNone(p.cfg(db, "shouldRollback"))

    def test_duplicate_multiple_and_isolation_replay(self):
        first = self.queue()
        for _ in range(2):
            self.assertTrue(self.b("multiple", first, eventId="a"*32).json["ok"])
        other = self.b().json["job"]
        self.assertNotEqual(first["id"], other["id"])
        self.assertEqual(self.b("multiple", other, eventId="a"*32).status_code, 409)
        for action in ("take", "submit"):
            self.assertTrue(self.b(action, other).json["ok"])
        for _ in range(2):
            ack = self.b("uncertain", other, failure="red_alert", eventId="b"*32)
            self.assertEqual(ack.json["isolated"], other["id"])
        self.assertEqual(self.b("submit", other).status_code, 409)
        with p.store(self.orders_path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM delivery_events").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT count(*) FROM trace WHERE op='lookup_failed'").fetchone()[0], 1)

    def test_slow_erp_releases_writer_and_rechecks_state(self):
        job = self.queue()
        with p.store(self.orders_path) as db:
            db.execute("UPDATE jobs SET ord='ERP001' WHERE id=?", (job["id"],))
        entered, release = threading.Event(), threading.Event()
        def slow(order):
            entered.set()
            if not release.wait(10):
                raise AssertionError("ERP blocked another writer")
            return p.source(None, p.DEMO), {}
        args = dict(job, op="take")
        with ThreadPoolExecutor(1) as executor:
            query = executor.submit(p.prepare_device, self.orders_path, args, slow)
            try:
                self.assertTrue(entered.wait(3))
                with p.store(self.orders_path) as db:
                    p.transition(db, db.execute("SELECT * FROM jobs WHERE id=?", (job["id"],)).fetchone(), "cancelled")
                other = self.b().json["job"]
                for action in ("take", "submit"):
                    self.assertTrue(self.b(action, other).json["ok"])
                self.assertFalse(query.done())
            finally:
                release.set()
            snapshot = query.result()
        with p.store(self.orders_path) as db:
            self.assertFalse(p.device(db, args, slow, snapshot)["ok"])
            self.assertEqual(db.execute("SELECT state FROM jobs WHERE id=?", (job["id"],)).fetchone()[0],
                             "cancelled")

    def test_stall_independent_of_device_and_capabilities(self):
        job = self.queue()
        with p.store(self.orders_path) as db:
            db.execute("UPDATE jobs SET updated=?, data=json_set(data,'$.more',1) WHERE id=?",
                       (p.clock()-181, job["id"]))
            p.assurance.monitor(db, p.clock())
            p.assurance.monitor(db, p.clock())
            self.assertEqual(db.execute("SELECT count(*) FROM fault232 WHERE code LIKE 'stall-%' AND job=?",
                                        (job["id"],)).fetchone()[0], 1)
        self.assertNotEqual(self.b().json["job"]["id"], job["id"])
        self.assertTrue(self.post("cancel", id=job["id"]).json)
        with p.store(self.orders_path) as db:
            p.assurance.monitor(db, p.clock())
            self.assertEqual(db.execute("SELECT state FROM fault232 WHERE code=?",
                                        ("stall-"+job["id"],)).fetchone()[0], "已恢复")

    def test_supplier_lock_and_uv_switch_during_fetch(self):
        now = uv.bj("2026-12-25 18:02:00")
        with patch.object(p, "clock", return_value=now):
            uv.Reminder37Tests.set_time(self, now)
            self.save_config(enabled=True)
            self.poll_b()
            def fetching(*args, **kw):
                with p.store(self.orders_path) as db:
                    p.parallel.check_supplier_change(db)
                self.assertEqual(self.save_config(target_group="北极星测试群2").status_code, 200)
                return uv.sample_summary()
            p.reminder.tick(self.orders_path, now, fetcher=fetching)
            runs = self.get()["workReminder"]["runs"]
            self.assertEqual(runs[0]["status"], "cancelled")
            self.assertIsNone(self.poll_b().json.get("job"))
            self.queue()
            with p.store(self.orders_path) as db, self.assertRaises(ValueError):
                p.parallel.check_supplier_change(db)
