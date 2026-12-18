import json
import sqlite3

import pytest

from polaris.engine import Polaris
from polaris.fixtures import ORDER, question


@pytest.fixture
def app(tmp_path):
    a = Polaris(tmp_path, now=lambda: 1000)
    yield a
    a.close()


def test_queued_order_resumes_once_after_restart(tmp_path):
    a = Polaris(tmp_path, now=lambda: 1000)
    a.enqueue("purchase.required", "ev", ORDER)
    assert not a.state()["tasks"]
    a.close()
    b = Polaris(tmp_path, now=lambda: 1001)
    b.tick()
    b.tick()
    assert len(b.state()["tasks"]) == 2
    assert b.state()["jobs"][0]["status"] == "done"
    assert len({t["trace_id"] for t in b.state()["tasks"]}) == 1
    b.close()


def test_retry_respects_backoff_and_recovers(app, monkeypatch):
    original = app.tools.inventory

    def delayed(_):
        raise TimeoutError("客户电话不应外传")

    monkeypatch.setattr(app.tools, "inventory", delayed)
    app.dispatch("customer.message", "x", question("帮查红色库存", "owner", True))
    app.tick(1001)
    j = app.state()["jobs"][0]
    assert j["attempts"] == 1 and j["status"] == "retry"
    assert "客户电话" not in str(app.state())
    monkeypatch.setattr(app.tools, "inventory", original)
    app.tick(1010)
    assert len(app.state()["tasks"]) == 1
    assert app.state()["jobs"][0]["attempts"] == 2


def test_exhausted_retry_manual_and_isolated(app, monkeypatch):
    def fail(_):
        raise TimeoutError

    monkeypatch.setattr(app.tools, "inventory", fail)
    app.dispatch("customer.message", "x", question("帮查红色库存", "owner", True))
    app.dispatch("purchase.required", "p", ORDER)
    for t in (1010, 1050, 1300):
        app.tick(t)
    rows = app.state()["tasks"]
    assert len(rows) == 3 and rows[0]["status"] == "review" and not rows[0]["text"]
    assert not app.state()["outbox_count"]
    assert app.state()["jobs"][-1]["attempts"] == 3


def test_no_retry_after_employee_answers(app, monkeypatch):
    def fail(_):
        raise TimeoutError

    monkeypatch.setattr(app.tools, "inventory", fail)
    app.dispatch("customer.message", "x", question("帮查红色库存", "owner", True))
    app.dispatch("customer.message", "reply", question("已处理", "staff"))
    app.tick(1200)
    assert not app.state()["tasks"]
    assert app.state()["jobs"][-1]["status"] == "stopped"


def test_absent_permission_never_later_replays(app):
    app.enqueue("purchase.required", "x", ORDER)
    app.pause(True)
    app.pause(False)
    app.tick()
    assert not app.state()["tasks"]


def test_messages_are_minimized_on_disk(app):
    app.dispatch("customer.message", "x", question("进货成本 18001345678", "owner", True))
    assert "18001345678" not in "".join(app.db.iterdump())


def test_backup_manifest_legacy_import_and_integrity(app, tmp_path):
    app.dispatch("purchase.required", "x", ORDER)
    snap = app.backup(tmp_path / "backup")
    manifest = json.loads(snap.with_suffix(".json").read_text("utf-8"))
    assert manifest["tasks"] == 2 and manifest["schema"] == 2
    with snap.open("ab") as out:
        out.write(b"corrupt")
    with pytest.raises(ValueError, match="校验"):
        Polaris.restore(snap, tmp_path / "bad")
    assert not (tmp_path / "bad").exists()


def test_upgrade_saves_v1_snapshot(tmp_path):
    a = Polaris(tmp_path)
    a.dispatch("purchase.required", "x", ORDER)
    a.sql("PRAGMA user_version=1")
    a.close()
    b = Polaris(tmp_path)
    assert b.sql("PRAGMA user_version").fetchone()[0] == 2
    backup = next((tmp_path / "backups").glob("*.sqlite3"))
    with sqlite3.connect(backup) as old:
        assert old.execute("PRAGMA user_version").fetchone()[0] == 1
    assert len(b.state()["tasks"]) == 2
    b.close()


def test_no_implicit_weekend_digest(app):
    app.enable("stock_warning", True)
    app.scheduled("2026-12-20", "17:30")
    assert not app.state()["tasks"]


def test_after_click_reconcile_without_resend(tmp_path):
    a = Polaris(tmp_path)
    a.dispatch("purchase.required", "x", ORDER)
    t = a.state()["tasks"][0]["id"]
    a.begin_send(t)
    a.record_click(t)
    a.close()
    b = Polaris(tmp_path)
    assert b.state()["tasks"][0]["status"] == "review"
    b.reconcile(t)
    assert b.state()["outbox_count"] == 1
    with pytest.raises(ValueError):
        b.approve(t)
    assert b.sql("SELECT count(*) FROM clicks").fetchone()[0] == 1
    b.close()


def test_changed_content_invalidates_approval(app):
    app.dispatch("purchase.required", "x", ORDER)
    t = app.state()["tasks"][0]["id"]
    app.begin_send(t)
    app.sql("UPDATE tasks SET text='变更' WHERE id=?", (t,))
    with pytest.raises(ValueError):
        app.finish(t)
    assert not app.state()["outbox_count"]


def test_bad_worker_does_not_block_other_jobs(app, monkeypatch):
    def fail(_):
        raise RuntimeError("secret raw data")

    monkeypatch.setattr(app.tools, "inventory", fail)
    app.enqueue("customer.message", "a", question("帮查红色库存", "owner", True))
    app.enqueue("purchase.required", "b", ORDER)
    app.tick()
    assert app.state()["jobs"][-1]["status"] == "failed"
    assert len(app.state()["tasks"]) == 3
    assert "secret raw data" not in str(app.state())


def test_closing_verification_does_not_forget_possible_send(app):
    app.dispatch("purchase.required", "a", ORDER)
    app.begin_send(1)
    app.record_click(1)
    app.pause(True)
    app.pause(False)
    app.dismiss(1)
    app.dispatch("purchase.required", "b", {**ORDER, "revision": 2})
    task = next(t for t in app.state()["tasks"] if t["event"] == "b" and t["target"] == "G-A")
    assert task["status"] == "review"


def test_manual_reply_supersedes_queued_message(app):
    app.enqueue("customer.message", "a", question("帮查红色库存", "owner", True))
    app.dispatch("customer.message", "b", question("同事已处理", "staff"))
    app.tick()
    assert not app.state()["tasks"]


def test_cancel_during_pause_never_returns_to_queue(app):
    app.enqueue("purchase.required", "a", ORDER)
    app.pause(True)
    app.dispatch("sales.cancelled", "cancel", {"order_id": ORDER["order_id"]})
    app.pause(False)
    app.dispatch("purchase.required", "b", ORDER)
    assert not app.state()["tasks"]
