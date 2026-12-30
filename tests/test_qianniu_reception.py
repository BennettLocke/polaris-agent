"""Unit tests for Stage 1 Qianniu auto-reception, transfer, outbox, and WeCom g=4 contract."""

import ast
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from desktop.lab22.contract22 import QIANNIU_TEXT, VERSION, from_queue, render, validate
from desktop.qianniu.reception import (
    AGENT,
    REPLY,
    SHOP,
    Reception,
    acknowledged,
    confirmed,
    eligible,
    flush,
)
from desktop.qianniu.safety import Config, Ledger

ROOT = Path(__file__).resolve().parents[1]
FLOW_SOURCE = (ROOT / "desktop/lab22/flow22.py").read_text("utf8")


def _load_flow22_classes():
    tree = ast.parse(FLOW_SOURCE)
    tree.body = [
        n
        for n in tree.body
        if getattr(n, "name", "") in ("Outbox", "PurchaseRooms", "actual_room")
    ]
    scope = {
        "json": json,
        "Path": Path,
        "time": time,
        "VERSION": VERSION,
        "from_queue": from_queue,
        "validate": validate,
        "flow21": NS(KnowledgeRooms=object),
        "TARGETS": ("北极星测试群", "北极星测试群2", "北极星测试群3", "北极星通知中心"),
    }
    exec(compile(tree, "flow22.py", "exec"), scope)
    return scope["Outbox"], scope["PurchaseRooms"]


def make_frame(rows=(), **overrides):
    data = {
        "layout": "separate",
        "anyOverlap": False,
        "matched": 1,
        "shop": SHOP,
        "agent": AGENT,
        "idle": True,
        "rows": [{"x": 111, "y": 280 + i * 50, "buyer": b} for i, b in enumerate(rows)],
    }
    data.update(overrides)
    return data


def make_chat(buyer="茶沁茗苑", **overrides):
    data = {
        "nickname": buyer,
        "chatNick": buyer,
        "single": True,
        "served": False,
        "fresh": True,
        "round": "20261226-14:30",
        "message": "你好在吗",
        "text": "你好在吗",
        "draft": "",
        "bubbles": 0,
        "red": False,
        "last": "buyer",
        "systems": ["14:30"],
        "listed": True,
        "gone": False,
        "listReadable": True,
    }
    data.update(overrides)
    return data


def active_config(**overrides):
    data = dict(
        enabled=True,
        dry_run=False,
        allow_buyers=("茶沁茗苑",),
        transfer_target="肆计包装()",
    )
    data.update(overrides)
    return Config(**data)


def read_receptions(folder):
    path = folder / "reception.sqlite"
    if not path.exists():
        return []
    with sqlite3.connect(path) as db:
        return db.execute(
            "SELECT id, started, result, delivered FROM receptions ORDER BY started"
        ).fetchall()


def test_example_config_is_safely_disabled():
    data = json.loads((ROOT / "desktop/qianniu/config.example.json").read_text("utf-8-sig"))
    assert data["enabled"] is False
    assert data["dry_run"] is True
    assert data["allow_buyers"] == []
    assert data["transfer_target"] == ""
    cfg = Config(**data)
    assert cfg.enabled is False and cfg.dry_run is True and cfg.allow_buyers == () and cfg.transfer_target == ""


@pytest.mark.parametrize(
    "cfg_kwargs",
    [
        {"enabled": False, "dry_run": False, "allow_buyers": ("茶沁茗苑",), "transfer_target": "肆计包装()"},
        {"enabled": True, "dry_run": True, "allow_buyers": ("茶沁茗苑",), "transfer_target": "肆计包装()"},
        {"enabled": True, "dry_run": False, "allow_buyers": (), "transfer_target": "肆计包装()"},
        {"enabled": True, "dry_run": False, "allow_buyers": ("茶沁茗苑",), "transfer_target": ""},
        {"enabled": True, "dry_run": False, "allow_buyers": ("茶沁茗苑",), "transfer_target": " 肆计包装() "},
    ],
)
def test_reception_gates_reject_unsafe_or_disabled_config(tmp_path, cfg_kwargs):
    called = []
    worker = Reception(tmp_path, Config(**cfg_kwargs), lambda op, **kw: called.append(op))
    worker.tick()
    assert called == []
    assert not (tmp_path / "reception.sqlite").exists()


def test_config_rejects_non_string_transfer_target():
    with pytest.raises(ValueError):
        Config(transfer_target=123)


def test_eligible_and_acknowledged_and_confirmed_helpers():
    before = make_chat()
    assert eligible(before, "茶沁茗苑")
    for bad in (
        {"nickname": "其他买家"},
        {"chatNick": "其他买家"},
        {"single": False},
        {"served": True},
        {"fresh": False},
        {"round": ""},
        {"message": ""},
        {"draft": "草稿"},
        {"last": "right"},
        {"last": "other"},
    ):
        assert not eligible(make_chat(**bad), "茶沁茗苑"), bad

    after = make_chat(last="right", text=REPLY, message=REPLY, bubbles=1, draft="", red=False)
    assert acknowledged(after, before, "茶沁茗苑")
    for bad in (
        {"nickname": "其他"},
        {"chatNick": "其他"},
        {"draft": "在的亲亲"},
        {"last": "buyer"},
        {"text": "你好"},
        {"bubbles": 0},
        {"bubbles": 2},
        {"red": True},
    ):
        assert not acknowledged(dict(after, **bad), before, "茶沁茗苑"), bad

    receipt_ok = dict(
        after,
        systems=["14:30", "由北极星转交给肆计包装"],
        listed=False,
        gone=True,
        listReadable=True,
    )
    assert confirmed(receipt_ok, after, "肆计包装()")
    assert confirmed(receipt_ok, after, "肆计包装")
    # Must fail without receipt, without exit from list, or with unreadable list
    assert not confirmed(dict(receipt_ok, systems=["14:30"]), after, "肆计包装()")
    assert not confirmed(dict(receipt_ok, gone=False), after, "肆计包装()")
    assert not confirmed(dict(receipt_ok, listReadable=False), after, "肆计包装()")
    assert not confirmed(receipt_ok, dict(after, listed=False), "肆计包装()")
    # Pre-existing receipt does not count unless a new receipt appears
    prior = dict(after, systems=["14:30", "由北极星转交给肆计包装"])
    assert not confirmed(receipt_ok, prior, "肆计包装()")
    assert confirmed(
        dict(receipt_ok, systems=["14:30", "由北极星转交给肆计包装", "由北极星转交给肆计包装"]),
        prior,
        "肆计包装()",
    )


def test_reserve_round_idempotency_cooldown_and_concurrency(tmp_path):
    now = [1000.0]
    path = tmp_path / "reception.sqlite"
    ledger = Ledger(path, lambda: now[0])

    token1 = ledger.reserve_round(SHOP, "茶沁茗苑", "20261226-14:30", 7200)
    assert token1 and len(token1) == 64
    # Same round rejected immediately
    assert ledger.reserve_round(SHOP, "茶沁茗苑", "20261226-14:30", 7200) is None
    # Different round same buyer blocked during 2h cooldown
    now[0] += 7199
    assert ledger.reserve_round(SHOP, "茶沁茗苑", "20261226-16:29", 7200) is None
    # After 2h cooldown expires: same old round is STILL permanently rejected (unique key)
    now[0] += 1
    assert ledger.reserve_round(SHOP, "茶沁茗苑", "20261226-14:30", 7200) is None
    # New round after 2h cooldown succeeds
    token2 = ledger.reserve_round(SHOP, "茶沁茗苑", "20261226-16:30", 7200)
    assert token2 and token2 != token1

    # Concurrent reservation allows strictly one winner
    def claim(_):
        return Ledger(path, lambda: now[0]).reserve_round(SHOP, "并发买家", "20261226-16:30", 7200)

    with ThreadPoolExecutor(max_workers=6) as pool:
        winners = [r for r in pool.map(claim, range(6)) if r is not None]
    assert len(winners) == 1
    # No raw buyer name persisted in sqlite
    raw = path.read_bytes()
    assert "茶沁茗苑".encode("utf-8") not in raw
    assert "并发买家".encode("utf-8") not in raw


def test_happy_path_reply_and_transfer_with_strong_receipt(tmp_path):
    ops = []
    before = make_chat()
    after = make_chat(last="right", text=REPLY, message=REPLY, bubbles=1)
    # Split-frame confirmation: first receipt poll sees system receipt, second sees session gone
    receipt_polls = [
        dict(after, systems=["14:30", "由北极星转交给肆计包装"], listed=True, gone=False, listReadable=True),
        dict(after, systems=[], listed=False, gone=True, listReadable=True),
    ]
    frames = [
        make_frame(rows=["已有旧买家"]),  # baseline tick
        make_frame(rows=["已有旧买家", "茶沁茗苑"]),  # new allowed buyer
    ]
    chats = [before, after]

    def probe(op, **kw):
        ops.append((op, kw))
        if op == "frame":
            return frames.pop(0)
        if op == "chat":
            return chats.pop(0)
        if op == "popup":
            return {"matches": 1, "online": True}
        if op == "receipt":
            return receipt_polls.pop(0)
        return {"blocked": False}

    worker = Reception(tmp_path, active_config(), probe)
    worker.tick()  # baseline only
    assert [op for op, _ in ops] == ["frame"]
    assert not (tmp_path / "reception.sqlite").exists()

    worker.tick()
    assert [op for op, _ in ops] == [
        "frame",
        "frame",
        "select",
        "chat",
        "reply",
        "chat",
        "open",
        "popup",
        "transfer",
        "receipt",
        "receipt",
    ]
    assert not worker.engine.halted and worker.engine.failures == 0
    rows = read_receptions(tmp_path)
    assert len(rows) == 1 and rows[0][2] == "success" and rows[0][3] == 0
    events = [json.loads(line) for line in (tmp_path / "qianniu-events.jsonl").read_text().splitlines()]
    assert [e["event"] for e in events] == ["hit", "reply", "transfer"]
    assert "茶沁茗苑" not in str(events) and before["message"] not in str(events)


def test_human_idle_yield_and_multi_candidate_queuing(tmp_path):
    frames = [
        make_frame(rows=[]),
        make_frame(rows=["茶沁茗苑"], idle=False),  # user active -> yield
        make_frame(rows=["茶沁茗苑", "测试二号", "测试三号"], idle=True),
        make_frame(rows=["茶沁茗苑", "测试二号", "测试三号"], idle=True),
    ]
    selected = []

    def probe(op, **kw):
        if op == "frame":
            return frames.pop(0)
        if op == "select":
            selected.append(kw["buyer"])
            return {"blocked": False}
        if op == "chat":
            # Not eligible so tick stops cleanly after select
            return make_chat(kw["buyer"], served=True)
        return {"blocked": False}

    cfg = active_config(allow_buyers=("茶沁茗苑", "测试二号", "测试三号"))
    worker = Reception(tmp_path, cfg, probe)
    worker.tick()  # baseline []
    worker.tick()  # idle=False updates baseline with 茶沁茗苑 and yields
    assert selected == []
    worker.tick()  # processes 测试二号, leaves 测试三号 pending
    assert selected == ["测试二号"]
    worker.tick()  # next turn picks up pending 测试三号
    assert selected == ["测试二号", "测试三号"]


@pytest.mark.parametrize(
    "popup_resp",
    [
        {"matches": 1, "online": False},
        {"matches": 0, "online": False},
        {"matches": 2, "online": True},
    ],
)
def test_transfer_offline_or_ambiguous_cancels_and_alerts_without_retrying_reply(tmp_path, popup_resp):
    ops = []
    before = make_chat()
    after = make_chat(last="right", text=REPLY, message=REPLY, bubbles=1)
    frames = [make_frame([]), make_frame(["茶沁茗苑"]), make_frame([]), make_frame(["茶沁茗苑"])]
    chats = [before, after]

    def probe(op, **kw):
        ops.append(op)
        if op == "frame":
            return frames.pop(0)
        if op == "chat":
            return chats.pop(0)
        if op == "popup":
            return popup_resp
        return {"blocked": False}

    worker = Reception(tmp_path, active_config(), probe)
    worker.tick()
    worker.tick()
    assert "cancel" in ops and "transfer" not in ops
    assert ops.count("reply") == 1
    assert worker.engine.failures == 1 and not worker.engine.halted
    rows = read_receptions(tmp_path)
    assert len(rows) == 1 and rows[0][2] == "unknown" and rows[0][3] == 0

    # Same buyer reappearing within 2h cooldown will NEVER receive a second reply
    ops.clear()
    chats.append(make_chat(round="20261226-14:31"))
    worker.tick()
    worker.tick()
    assert "reply" not in ops


def test_missing_receipt_or_reply_readback_failure_marks_unknown_and_halts_after_3_errors(tmp_path):
    buyers = ["买家一", "买家二", "买家三"]
    cfg = active_config(allow_buyers=tuple(buyers))
    ops_per_buyer = []

    def run_case(buyer, *, fail_ack=False, missing_receipt=False):
        before = make_chat(buyer)
        after = make_chat(
            buyer,
            last="right",
            text=REPLY,
            message=REPLY,
            bubbles=1,
            red=fail_ack,
        )
        frames = [make_frame([]), make_frame([buyer])]
        chats = [before, after]

        def probe(op, **kw):
            ops_per_buyer.append((buyer, op))
            if op == "frame":
                return frames.pop(0)
            if op == "chat":
                return chats.pop(0)
            if op == "popup":
                return {"matches": 1, "online": True}
            if op == "receipt":
                if missing_receipt:
                    return dict(after, systems=["14:30"], listed=False, gone=True, listReadable=True)
                return dict(after, systems=["14:30", "由北极星转交给肆计包装"], listed=True, gone=False, listReadable=True)
            return {"blocked": False}

        return probe

    worker = Reception(tmp_path, cfg, lambda op, **kw: None)
    # Error 1: red mark on reply readback -> does not even open transfer
    worker.probe = run_case("买家一", fail_ack=True)
    worker.previous = None
    worker.tick()
    worker.tick()
    assert ("买家一", "open") not in ops_per_buyer
    assert worker.engine.failures == 1 and not worker.engine.halted

    # Error 2: transfer clicked but no system receipt -> unknown
    worker.probe = run_case("买家二", missing_receipt=True)
    worker.previous = None
    worker.tick()
    worker.tick()
    assert worker.engine.failures == 2 and not worker.engine.halted

    # Error 3: receipt seen but buyer never left reception list -> unknown & trips circuit breaker!
    worker.probe = run_case("买家三", missing_receipt=False)
    worker.previous = None
    worker.tick()
    worker.tick()
    assert worker.engine.failures == 3 and worker.engine.halted

    rows = read_receptions(tmp_path)
    assert len(rows) == 3 and all(r[2] == "unknown" for r in rows)

    # Once halted, further ticks do not invoke probe at all
    worker.probe = lambda op, **kw: pytest.fail("halted qianniu must not probe")
    worker.tick()


@pytest.mark.parametrize("reason", ["slider", "security_popup", "offline"])
def test_risk_signal_immediately_halts_and_preserves_unknown_escalation(tmp_path, reason):
    frames = [make_frame([]), make_frame(["茶沁茗苑"])]

    def probe(op, **kw):
        if op == "frame":
            return frames.pop(0)
        if op == "chat":
            return make_chat()
        if op == "reply":
            return {"reason": reason}
        return {"blocked": False}

    worker = Reception(tmp_path, active_config(), probe)
    worker.tick()
    worker.tick()
    assert worker.engine.halted
    rows = read_receptions(tmp_path)
    assert len(rows) == 1 and rows[0][2] == "unknown"


def test_flush_offline_retry_and_crash_escalation(tmp_path):
    now = [1000.0]
    ledger = Ledger(tmp_path / "reception.sqlite", lambda: now[0])
    ev_done = ledger.reserve_round(SHOP, "买家甲", "20261226-14:00")
    ev_crash = ledger.reserve_round(SHOP, "买家乙", "20261226-14:01")
    with sqlite3.connect(tmp_path / "reception.sqlite") as db, db:
        db.execute("UPDATE receptions SET result='success' WHERE id=?", (ev_done,))
        # ev_crash leaves result=NULL (simulating killed helper after Return)

    sent = []

    def fail_call(op, payload):
        sent.append((op, payload))
        return {"ok": False}

    # Offline / failed upload leaves delivered=0 for later retry
    flush(tmp_path, fail_call, clock=lambda: now[0])
    assert sent == [("qianniu", {"eventId": ev_done, "result": "success"})]
    assert read_receptions(tmp_path)[0][3] == 0

    # Successful upload marks ev_done delivered=1
    sent.clear()
    flush(tmp_path, lambda op, payload: (sent.append((op, payload)), {"ok": True, "eventId": payload["eventId"]})[1],
          clock=lambda: now[0])
    assert sent == [("qianniu", {"eventId": ev_done, "result": "success"})]
    assert [r[3] for r in read_receptions(tmp_path)] == [1, 0]

    # Crashed (result IS NULL) row is NOT escalated before 90s
    sent.clear()
    now[0] += 89
    flush(tmp_path, lambda op, payload: sent.append((op, payload)) or {"ok": True, "eventId": payload["eventId"]},
          clock=lambda: now[0])
    assert sent == []

    # After >90s, crashed row escalates as 'unknown' (never replaying reply)
    now[0] += 2
    flush(tmp_path, lambda op, payload: (sent.append((op, payload)), {"ok": True, "eventId": payload["eventId"]})[1],
          clock=lambda: now[0])
    assert sent == [("qianniu", {"eventId": ev_crash, "result": "unknown"})]
    assert [r[3] for r in read_receptions(tmp_path)] == [1, 1]


def test_contract22_qianniu_render_validate_and_g4_lock():
    ev_id = "a" * 64
    for result, expected in QIANNIU_TEXT.items():
        task = {
            "id": "b" * 32,
            "kind": "内部通知",
            "room": 4,
            "ref": "1234",
            "origin": "内部",
            "vendor": 0,
            "priority": 1,
            "qianniu": {"eventId": ev_id, "result": result},
            "text": expected,
        }
        assert render(task) == expected
        assert validate(task)["text"] == expected

    base = {
        "id": "b" * 32,
        "kind": "内部通知",
        "room": 4,
        "qianniu": {"eventId": ev_id, "result": "success"},
        "text": QIANNIU_TEXT["success"],
    }
    # Reject non-room-4, dynamic center31 redirection, tampered text, bad eventId/result, extra keys
    for bad in (
        dict(base, room=1),
        dict(base, room=5),
        dict(base, kind="大脑回复"),
        dict(base, center31={"room": 5, "group": "其他内部群", "revision": 1}),
        dict(base, qianniu={"eventId": "short", "result": "success"}),
        dict(base, qianniu={"eventId": 12345, "result": "success"}),
        dict(base, qianniu={"eventId": ev_id, "result": "other"}),
        dict(base, qianniu={"eventId": ev_id, "result": "success", "summary": "买家消息"}),
        dict(base, extra=1),
    ):
        with pytest.raises(ValueError):
            render(bad)
    with pytest.raises(ValueError):
        validate(dict(base, text="被篡改的文案"))


@pytest.mark.skipif(os.name != "nt", reason="Windows C# compiler required")
def test_csharp_purchase_format_qianniu_strict_g4_and_copy(tmp_path):
    driver = tmp_path / "CheckQianniuFormat.cs"
    driver.write_text(
        r'''
using System;
class CheckQianniuFormat {
    static void Require(bool ok, string msg){ if(!ok) throw new Exception(msg); }
    public static void Main(){
        string okText = "淘宝有客户咨询 已经转入您的千牛";
        string failText = "淘宝有客户咨询，转接失败或未确认，请手动接管";
        Require(PurchaseFormat.Qianniu(okText, 4), "success room 4");
        Require(PurchaseFormat.Qianniu(failText, 4), "unknown room 4");
        foreach(int g in new[]{0, 1, 2, 3, 5, 204}) {
            Require(!PurchaseFormat.Qianniu(okText, g), "non-g4 blocked " + g);
            Require(!PurchaseFormat.Qianniu(failText, g), "non-g4 fail blocked " + g);
        }
        Require(!PurchaseFormat.Qianniu(okText + " 买家A", 4), "extra summary blocked");
        Require(!PurchaseFormat.Qianniu("在的亲亲", 4), "other copy blocked");
        Require(!PurchaseFormat.Qianniu("", 4), "empty blocked");
        Require(!PurchaseFormat.Qianniu(null, 4), "null blocked");
        Console.WriteLine("OK");
    }
}
''',
        encoding="utf-8",
    )
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    exe = tmp_path / "CheckQianniuFormat.exe"
    subprocess.run(
        [
            str(compiler),
            "/nologo",
            "/codepage:65001",
            f"/out:{exe}",
            str(ROOT / "desktop/lab22/PurchaseFormat.cs"),
            str(driver),
        ],
        check=True,
    )
    res = subprocess.run([str(exe)], check=True, capture_output=True, text=True)
    assert res.stdout.strip() == "OK"


def test_outbox_capability_handshake_flushes_and_isolates_corrupt_sqlite(tmp_path):
    Outbox, _ = _load_flow22_classes()
    # Prepare one ready event in reception.sqlite
    ledger = Ledger(tmp_path / "reception.sqlite", lambda: 1000.0)
    ev = ledger.reserve_round(SHOP, "茶沁茗苑", "20261226-14:30")
    with sqlite3.connect(tmp_path / "reception.sqlite") as db, db:
        db.execute("UPDATE receptions SET result='success' WHERE id=?", (ev,))

    outbox = object.__new__(Outbox)
    outbox.folder = tmp_path
    outbox.closed = Mock()
    outbox.closed.is_set.side_effect = [False, False, True]
    outbox.closed.wait = Mock()
    outbox.proc = Mock()
    outbox.proc.poll.return_value = None
    outbox.report = Mock()
    outbox.report.batch.return_value = None
    outbox.upload = None
    outbox.learner = None
    outbox.next = None
    outbox.schedule = {}
    outbox.epoch = 0

    calls = []

    def fake_call(op, task=None):
        calls.append((op, task))
        if op == "poll":
            return {"ok": True, "qianniu": True, "editor36": True, "job": None, "duty": {}}
        if op == "qianniu":
            return {"ok": True, "eventId": task["eventId"]}
        return {"ok": True}

    outbox.call = fake_call
    outbox.loop()

    # First poll negotiates capability; second poll flushes the qianniu event
    assert [op for op, _ in calls] == ["poll", "poll", "qianniu"]
    assert calls[2][1] == {"eventId": ev, "result": "success"}
    assert read_receptions(tmp_path)[0][3] == 1

    # Corrupt sqlite must never crash Outbox.loop (WeCom unaffected)
    (tmp_path / "reception.sqlite").write_bytes(b"corrupt")
    outbox.closed.is_set.side_effect = [False, True]
    outbox.loop()
    assert outbox.qianniu is True


def test_purchase_rooms_assigns_source_10_for_qianniu_job():
    _, PurchaseRooms = _load_flow22_classes()
    task = {
        "id": "c" * 32,
        "kind": "内部通知",
        "room": 4,
        "ref": "5678",
        "qianniu": {"eventId": "f" * 64, "result": "unknown"},
        "text": QIANNIU_TEXT["unknown"],
    }
    rooms = object.__new__(PurchaseRooms)
    rooms.finder = None
    rooms.watch = Mock()
    rooms.watch.observe.return_value = False
    rooms.outbox = Mock()
    rooms.outbox.current.return_value = task
    rooms.checked = None
    rooms.offer = None
    rooms.purchase = None
    rooms.stage = ""

    assert "ticket" not in rooms.commit({"group": 4})
    rooms.search_state = dict(stage="selected", binding=rooms.binding(task, 4))
    v = rooms.commit({"group": 4, "notice": task["id"]})
    assert v["source"] == 10
    assert v["dest"] == 4
    assert v["ticket"] == task["id"]
    assert v["reply"] == QIANNIU_TEXT["unknown"]


@pytest.mark.parametrize("skip", [
    {"skip_reason": "occluded"}, {"skip_reason": "focus"}, {"skip_reason": "lock_busy"},
    {"blocked": True}, make_frame(layout="unknown"), make_frame(anyOverlap=True),
])
def test_transient_frames_preserve_edge_without_errors(tmp_path, skip):
    frames = iter([make_frame(), *([skip] * 7), make_frame(["茶沁茗苑"])])
    ops = []

    def probe(op, **kw):
        ops.append(op)
        if op == "frame":
            return next(frames)
        if op == "chat":
            return make_chat(served=True, last="right")
        return {}

    worker = Reception(tmp_path, active_config(), probe)
    for _ in range(9):
        worker.tick()
    assert ops == ["frame"] * 9 + ["select", "chat"]
    assert not worker.engine.halted and worker.engine.failures == 0
    events = [json.loads(line) for line in (tmp_path / "qianniu-events.jsonl").read_text().splitlines()]
    assert len(events) == 2 and events[-1]["skip_reason"] == "served"
    assert all(e["at"] and e["event"] == "skip" for e in events)


def test_frame_risk_wins_over_soft_skip(tmp_path):
    worker = Reception(tmp_path, active_config(),
                       lambda op: dict(skip_reason="focus", reason="slider", blocked=True))
    worker.tick()
    assert worker.engine.halted
    event = json.loads((tmp_path / "qianniu-events.jsonl").read_text())
    assert event["event"] == "halted" and event["reason"] == "slider"


def test_live_reload_resets_edges_and_waits_for_valid_config(tmp_path, monkeypatch, capsys):
    from desktop.qianniu import reception

    (tmp_path / "armed").write_text("private-token")
    path = tmp_path / "qianniu.json"
    calls = []
    frames = iter([make_frame(), make_frame(["茶沁茗苑"]), make_frame(), make_frame(["茶沁茗苑"])])

    def run(*args, input, **kwargs):
        op = json.loads(input)["op"]
        calls.append(op)
        if op == "select":
            path.write_text('{"enabled":false}')
            return NS(stdout=b"{}")
        return NS(stdout=json.dumps(next(frames)).encode())

    def ticks():
        for content in (json.dumps(vars(active_config())), "{", '{"enabled":false}',
                        json.dumps(vars(active_config(transfer_target="private-target")))):
            path.write_text(content)
            yield "tick"
        yield "tick"
        yield "tick"
        yield "tick"

    monkeypatch.setattr(sys, "stdin", ticks())
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 0, raising=False)
    monkeypatch.setattr(subprocess, "run", run)
    reception.serve(tmp_path)
    assert capsys.readouterr().out.splitlines() == ["done"] * 7
    assert calls == ["frame"] * 4 + ["select"]
    data = (tmp_path / "qianniu-events.jsonl").read_text()
    events = [json.loads(line) for line in data.splitlines()]
    assert [e["event"] for e in events] == [
        "startup", "config_reload", "config_invalid", "config_reload",
        "config_reload", "skip", "config_reload"]
    assert events[-2]["skip_reason"] == "config_changed"
    assert not events[-1]["enabled"]
    assert "private" not in data and "茶沁茗苑" not in str(events)


@pytest.mark.skipif(os.name != "nt", reason="Windows C# compiler required")
def test_worker_captures_child_exception_without_secrets(tmp_path):
    source = (ROOT / "desktop/lab18/Worker.cs").read_text("utf8")
    start = source.index("    Process reception;")
    end = source.index("#else", start)
    driver = tmp_path / "Driver.cs"
    driver.write_text(r"""
using System;
using System.IO;
using System.Diagnostics;
using System.Web.Script.Serialization;
class Driver {
    static string Home=Environment.CurrentDirectory, Modules=Home;
    class HostLease { public static void Try(Action a){a();} }
    class Lab {
        public static string Run=Home;
        public static void Terminate(Process p){p.Dispose();}
        public static void Log(string name,object o){
            File.WriteAllText(name+".jsonl",new JavaScriptSerializer().Serialize(o));
        }
    }
    void Safe(){} bool Valid(){return true;} void Require(bool ok,string s){}
    static void Main(){new Driver().ReceptionTurn();}
""" + source[start:end].replace(r'Path.GetFullPath(Path.Combine(Home,@"..\runtime\python.exe"))',
                                '@"' + sys.executable + '"') + "}", encoding="utf8")
    (tmp_path / "qianniu.json").write_text("{}")
    (tmp_path / "reception.py").write_text("input()\nraise RuntimeError('private-token')\n")
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([str(compiler), "/nologo", "/r:System.Web.Extensions.dll", "Driver.cs"],
                   cwd=tmp_path, check=True)
    subprocess.run([str(tmp_path / "Driver.exe")], cwd=tmp_path, check=True, timeout=10)
    trace = json.loads((tmp_path / "trace.jsonl").read_text())
    assert trace["at"] and trace["reason"] == "eof" and trace["exitCode"] == 1
    assert trace["stderr"] == "RuntimeError" and "private-token" not in str(trace)
