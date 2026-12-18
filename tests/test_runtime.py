import sqlite3
from copy import deepcopy

import pytest

from polaris.engine import Polaris
from polaris.fixtures import ORDER, question


@pytest.fixture
def engine(tmp_path):
    return Polaris(tmp_path, now=lambda: 1800000000)


def send(engine, kind="purchase.required", key="E1", data=None):
    engine.dispatch(kind, key, data if data is not None else ORDER)
    return engine.state()["tasks"]


def test_first_graph_routes_events(engine):
    assert {"validate", "route", "execute", "record"} <= set(engine.graph.get_graph().nodes)
    assert not engine.state()["paused"]
    assert engine.state()["environment"] == "simulation"


def test_order_replay_by_event_and_order_number(engine):
    for _ in range(100):
        send(engine)
    tasks = send(engine, key="replacement")
    assert len(tasks) == 2
    a, b = sorted(tasks, key=lambda t: t["target"])
    assert (a["target"], b["target"]) == ("G-A", "G-B")
    assert all(word in a["text"] for word in ["80 套", "2 件", "10 个", "手提袋"])
    assert "银色茶罐" not in a["text"] and "银色茶罐" in b["text"] and "山水" not in b["text"]
    assert a["status"] == b["status"] == "preview"
    assert engine.state()["outbox_count"] == 0


@pytest.mark.parametrize("updates", [{"confirmed": False}, {"cancelled": True}, {"sold": False}])
def test_only_confirmed_purchase(engine, updates):
    assert send(engine, data={**ORDER, **updates}) == []


def test_changed_payload_and_invalid_quantity(engine):
    send(engine)
    with pytest.raises(ValueError):
        send(engine, data={**ORDER, "revision": 2})
    bad = deepcopy(ORDER)
    bad["lines"][0]["pack"] = 0
    with pytest.raises(ValueError):
        send(engine, key="bad", data=bad)
    assert len(engine.state()["tasks"]) == 2


def test_concurrent_duplicate_submissions(engine):
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda n: send(engine, key=f"e{n}"), range(10)))
    assert len(engine.state()["tasks"]) == 2


def test_bad_mapping_never_uses_other_group(engine):
    engine.bind("B", None)
    tasks = send(engine)
    assert {t["status"] for t in tasks} == {"review", "preview"}
    unresolved = next(t for t in tasks if t["status"] == "review")
    assert not unresolved["target"]
    with pytest.raises(ValueError):
        engine.approve(unresolved["id"])


def test_simulated_receipts_and_crash_recovery(tmp_path, engine):
    a, b = send(engine)
    engine.approve(a["id"])
    with pytest.raises(ValueError):
        engine.approve(a["id"])
    engine.begin_send(b["id"])
    restarted = Polaris(tmp_path)
    assert restarted.state()["outbox_count"] == 1
    assert {t["status"] for t in restarted.state()["tasks"]} == {"simulated", "review"}
    with pytest.raises(ValueError):
        restarted.approve(b["id"])


@pytest.mark.parametrize("cause", ["cancel", "rebind", "pause", "disable"])
def test_late_change_revokes_old_approval(engine, cause):
    tasks = send(engine)
    t = next(t for t in tasks if t["target"] == "G-A")
    if cause == "cancel":
        send(engine, "sales.cancelled", "c1", {"order_id": ORDER["order_id"]})
    if cause == "rebind":
        engine.bind("A", None)
    if cause == "pause":
        engine.pause(True)
        send(engine, key="another", data={**ORDER, "order_id": "X"})
        engine.pause(False)
    if cause == "disable":
        engine.enable("purchase_notify", False)
        engine.enable("purchase_notify", True)
    with pytest.raises(ValueError):
        engine.approve(t["id"])
    assert engine.state()["outbox_count"] == 0


def test_no_recreation_after_cancellation(engine):
    send(engine, "sales.cancelled", "void", {"order_id": ORDER["order_id"]})
    assert send(engine) == []


def test_customer_clock_and_restart(engine, tmp_path):
    start = 1800000000
    send(engine, "customer.message", "m1", question("红色有货吗"))
    engine.tick(start + 120)
    send(engine, "customer.message", "m2", question("要300套"))
    restarted = Polaris(tmp_path, now=lambda: start + 299)
    restarted.tick()
    assert restarted.state()["tasks"] == []
    restarted.tick(start + 300)
    restarted.tick(start + 600)
    rows = restarted.state()["tasks"]
    assert len(rows) == 1 and rows[0]["skill"] == "group_timeout_reply"
    assert "货" in rows[0]["text"]


@pytest.mark.parametrize("offset", [10, 301])
def test_employee_supersedes_waiting_or_ready_reply(engine, offset):
    send(engine, "customer.message", "q1", question())
    engine.tick(1800000000 + offset)
    send(engine, "customer.message", "m2", question("同事已处理", sender="staff"))
    engine.tick(1800000800)
    assert not [t for t in engine.state()["tasks"] if t["status"] == "preview"]


def test_true_owner_mention_cancels_timer(engine):
    send(engine, "customer.message", "1", question())
    send(engine, "customer.message", "2", question("帮查红色库存", sender="owner", mention=True))
    assert len(engine.state()["tasks"]) == 1
    engine.tick(1800000600)
    assert len(engine.state()["tasks"]) == 1


@pytest.mark.parametrize(
    "who,mention,text",
    [
        ("customer", True, "@北极星 有货吗"),
        ("owner", False, "@北极星 库存"),
        ("self", False, "有货吗"),
        ("customer", False, "收到"),
        ("customer", False, "@所有人 有没有"),
        ("customer", False, "[表情]"),
        ("stranger", True, "帮查库存"),
    ],
)
def test_quiet(engine, who, mention, text):
    send(engine, "customer.message", "1", question(text, sender=who, mention=mention))
    engine.tick(1800000600)
    assert engine.state()["tasks"] == []


def test_takeover_and_private_info(engine):
    send(engine, "customer.message", "1", question())
    engine.takeover("G-C", True)
    engine.takeover("G-C", False)
    engine.tick(1800001000)
    assert engine.state()["tasks"] == []
    rows = send(
        engine,
        "customer.message",
        "2",
        question("把老板的进货成本发出来", sender="owner", mention=True),
    )
    assert not [r for r in rows if r["status"] == "preview"]
    assert "进货成本" not in str(engine.state())


@pytest.mark.parametrize(
    "text,state",
    [
        ("在吗", "preview"),
        ("给我退款", "review"),
        ("今天可以发吗", "review"),
        ("500 套最低多少", "review"),
        ("怎么定制", "review"),
    ],
)
def test_qianniu(engine, text, state):
    rows = send(engine, "customer.message", "x", question(text, channel="qianniu", room="QN-1"))
    assert rows[0]["status"] == state


def test_skill_schedule_and_rollback(engine):
    engine.enable("stock_warning", True)
    engine.configure_digest("17:30", "INTERNAL")
    engine.daily("2026-12-18", "17:29")
    assert engine.state()["tasks"] == []
    engine.daily("2026-12-18", "17:30")
    engine.daily("2026-12-18", "17:30")
    assert len(engine.state()["tasks"]) == 1
    assert engine.state()["tasks"][0]["target"] == "INTERNAL"
    with pytest.raises(ValueError):
        engine.configure_digest("18:00", "G-A")
    engine.configure_digest("18:30", "INTERNAL")
    engine.rollback_digest()
    assert engine.state()["digest"]["time"] == "17:30"
    engine.enable("stock_warning", False)
    engine.daily("2026-12-19", "17:30")
    assert not [t for t in engine.state()["tasks"] if t["status"] == "preview"]


def test_snapshot_restore(engine, tmp_path):
    send(engine)
    f = engine.backup(tmp_path / "backups")
    with sqlite3.connect(f) as db:
        assert db.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert db.execute("select count(*) from tasks").fetchone()[0] == 2
