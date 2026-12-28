"""No live workstation, clipboard, network, or OCR provider."""
import ast
import datetime
import os
from pathlib import Path
import subprocess
import threading
import time
from types import SimpleNamespace as NS
from unittest.mock import Mock

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "desktop/lab22/flow22.py").read_text("utf8")


def load_unit(*names, extra_scope=None):
    # Importing scanner25 would start the offline OCR environment.
    tree = ast.parse(SOURCE)
    tree.body = [n for n in tree.body if getattr(n, "name", "") in names]
    scope = {
        "flow21": NS(KnowledgeRooms=object),
        "actual_room": lambda j: j["room"],
        "TARGETS": ("北极星测试群", "北极星测试群2", "北极星测试群3", "北极星通知中心"),
        "time": time,
        "threading": threading,
        "from_queue": lambda j: j,
    }
    if extra_scope:
        scope.update(extra_scope)
    exec(compile(tree, "flow22.py", "exec"), scope)
    return NS(**scope)


def test_retry_history_exact_lines_and_ignores_unrelated_outbound():
    unit = load_unit("_norm_lines", "history_risk")
    risk = unit.history_risk
    now = datetime.datetime(2026, 8, 1, 14, 5).timestamp()
    expected = "商品：岩味半斤\n颜色：黄色\n进货：1件\n备注：送至百鑫"

    # Inbound only -> confirmed not sent
    inbound = NS(direction="INBOUND", kind="TEXT", text="好的收到", box=NS(top=100, bottom=140))
    assert risk([inbound], [("14:01", 80)], now - 120, now, expected, False) == ""

    # Unrelated outbound text bubble -> MUST NOT false-positive as history_gap!
    unrelated = NS(
        direction="OUTBOUND",
        kind="TEXT",
        text="商品：茶礼半斤\n颜色：红色\n进货：2件\n备注：送至百鑫",
        box=NS(top=150, bottom=210),
    )
    unrelated_img = NS(direction="OUTBOUND", kind="IMAGE", text="", box=NS(top=220, bottom=260))
    assert risk([inbound, unrelated, unrelated_img], [("14:01", 80)], now - 120, now, expected, False) == ""

    # Matching outbound bubble WITH red exclamation (failed) -> confirmed not sent (safe to resend)
    failed_match = NS(direction="OUTBOUND", kind="TEXT", text=expected, failed=True, box=NS(top=270, bottom=330))
    assert risk([inbound, unrelated, failed_match], [("14:01", 80)], now - 120, now, expected, False) == ""
    assert (
        risk(
            [NS(direction="OUTBOUND", kind="TEXT", text=expected, box=NS(top=270, bottom=330))],
            [("14:01", 80)],
            now - 120,
            now,
            expected,
            False,
            failed_checker=lambda m: True,
        )
        == ""
    )

    # Exact line-by-line match WITHOUT red exclamation -> confirmed already sent
    exact_match = NS(
        direction="OUTBOUND",
        kind="TEXT",
        text="商品：岩味半斤\r\n颜色：黄色\r\n进货：1件\r\n备注：送至百鑫",
        box=NS(top=340, bottom=400),
    )
    assert risk([inbound, unrelated, exact_match], [("14:01", 80)], now - 120, now, expected, False) == "confirmed"

    # Missing / invalid time anchor or incomplete chat -> history_gap
    for stamps in ([], [("14:04", 80)], [("14:01", 170)], [("昨天", 80)]):
        assert risk([inbound], stamps, now - 120, now, expected, False) == "history_gap"
    assert risk([inbound], [("14:01", 80)], now - 120, now, expected, True) == "history_gap"


@pytest.mark.parametrize("room", range(1,7))
@pytest.mark.parametrize("mode", ["idle","same","other"])
@pytest.mark.parametrize("dirty", ["draft","button","composer","ready"])
def test_dirty_editor_matrix(room, mode, dirty):
    clock = Mock(return_value=10)
    composer = Mock(return_value=(dirty, "entry", None))
    unit = load_unit("PurchaseRooms","actual_room",extra_scope=dict(
        composer=composer, time=NS(monotonic=clock)))
    app = object.__new__(unit.PurchaseRooms)
    app.finder = app.ocr = app.purchase = None
    app.guard = Mock(return_value=NS(title="title",chat="chat"))
    frame = NS(pixels=None, physical=lambda b:b)
    target = room if mode=="same" else room%6+1
    task = None if mode=="idle" else dict(room=4,center31={"room":target},id="ticket")
    app.outbox = Mock(editor36=True)
    app.outbox.current.return_value = task
    app.read_sample = Mock(return_value=(dict(state="busy",group=room),None))
    for i in range(2):
        gate,_ = app.sample(frame,target)
        assert gate["state"]=="editor" and gate["group"]==room
        assert gate["ticket"]==("ticket" if mode=="same" else "")
        assert app.editor_gate(frame,room,6)["state"]=="busy"
    clock.return_value=69.99
    assert app.sample(frame,0)[0]["state"]=="busy"
    app.read_sample.return_value=(dict(state="busy",group=room%6+1),None)
    assert app.sample(frame,0)[0]["state"]=="editor"
    clock.return_value=70
    app.read_sample.return_value=(dict(state="busy",group=room),None)
    assert app.sample(frame,0)[0]["state"]=="editor"
    composer.return_value=("empty","entry",None)
    assert app.editor_gate(frame,room,2)=={"state":"restored"}
    assert room not in app.heals
    if mode=="same":
        assert [c.args[1] for c in app.outbox.editor_event.call_args_list]==[
            "editor_clear_failed","editor_clear_failed","healed"]
    else:
        app.outbox.editor_event.assert_not_called()
        assert app.report_fault(room,3)=={"state":"idle"}


@pytest.mark.parametrize("state", ["busy","waiting","standby"])
def test_watchdog(state):
    import collections
    from desktop.lab22.contract22 import WATCH_STATES, watchdog_summary
    clock = Mock(return_value=0)
    unit = load_unit("HealthWatch","actual_room",extra_scope=dict(
        collections=collections,time=NS(monotonic=clock),WATCH_STATES=WATCH_STATES,
        watchdog_summary=watchdog_summary))
    watch=unit.HealthWatch()
    watch.observe(4,state)
    clock.return_value=179
    watch.observe(4,state)
    assert not watch.peek()
    clock.return_value=180
    watch.observe(4,state)
    first=watch.peek()
    assert first==dict(room=4,state=state,code=state,duration_sec=180,failures=0,
                       summary="客户端持续停滞，请复核")
    watch.ack(first)
    clock.return_value=1079
    watch.observe(4,state)
    assert not watch.peek()
    clock.return_value=1080
    watch.observe(4,state)
    assert watch.peek()["duration_sec"]==1080
    watch.ack(watch.peek())
    task=dict(room=4,center31={"room":6},id="secret")
    watch.outcome(task,"draft_ocr_mismatch")
    watch.outcome(task)
    watch.outcome(task,"draft_ocr_mismatch")
    assert not watch.peek()
    watch.outcome(task,"draft_ocr_mismatch")
    watch.outcome(task,"draft_ocr_mismatch")
    assert len(watch.pending)==1 and watch.peek()["failures"]==2
    assert watch.peek()["room"]==6 and "secret" not in str(watch.peek())
    for room in range(1,50):
        watch.emit(room,"waiting","waiting",180,0)
    assert len(watch.pending)==32
    watch.ack(first)
    assert len(watch.pending)==32


def test_watchdog_poll_negotiation_and_reconnect(tmp_path):
    import collections
    import io
    import json
    from desktop.lab22.contract22 import WATCH_STATES, watchdog_summary
    unit=load_unit("HealthWatch","Outbox","actual_room",extra_scope=dict(
        collections=collections,json=json,WATCH_STATES=WATCH_STATES,watchdog_summary=watchdog_summary))
    out=object.__new__(unit.Outbox)
    out.folder=tmp_path
    out.health=unit.HealthWatch()
    out.watch_enabled=False
    out.lock=threading.Lock()
    out.proc=NS(stdin=io.BytesIO(),stdout=io.BytesIO(
        b'{"watchdogAck":true}\n{}\n{"watchdogAck":true}\n{"watchdogAck":true}\n'))
    (tmp_path/"progress.json").write_text(json.dumps(dict(phase="standby",issue="busy",target=4)))
    out.health.emit(4,"busy","busy",180,0)
    for _ in range(4):
        out.call("poll")
    packets=[json.loads(line) for line in out.proc.stdin.getvalue().splitlines()]
    assert ["watchdog" in p for p in packets]==[False,True,False,True]
    assert packets[1]["watchdog"]==packets[3]["watchdog"]
    assert out.health.block[:2]==(4,"busy") and out.health.peek() is None


def test_layout_diagnostics_negotiation_and_heartbeat(tmp_path):
    import collections
    import io
    import json
    from desktop.lab22.contract22 import WATCH_STATES
    unit=load_unit("HealthWatch","Outbox",extra_scope=dict(
        collections=collections,json=json,WATCH_STATES=WATCH_STATES))
    out=object.__new__(unit.Outbox)
    out.folder=tmp_path
    out.health=unit.HealthWatch()
    out.watch_enabled=False
    out.lock=threading.Lock()
    out.cards29=out.supplier30=out.ops31=out.ops33=True
    out.proc=NS(stdin=io.BytesIO(),stdout=io.BytesIO(b"{}\n"*5))
    for issue,failures,negotiated in [
        ("composer_not_visible",3,False),("window_bounds",0,True),
        ("composer_not_visible",2,True),("composer_not_visible",3,True),("",0,True)
    ]:
        out.layoutDiagnostics=negotiated
        (tmp_path/"progress.json").write_text(json.dumps(dict(
            phase="standby" if issue else "navigation_idle",issue=issue,target=4,
            composerTripped=failures==3,composerFailures=failures,layoutMask=3)))
        out.call("poll")
    packets=[json.loads(line) for line in out.proc.stdin.getvalue().splitlines()]
    assert [p["desk"] for p in packets]==["composer_not_visible","layout","composer_not_visible","composer_not_visible","ready"]
    assert [p["health33"].get("layout") for p in packets]==[
        None,dict(reason="window",mask=3,failures=0),dict(reason="composer",mask=3,failures=2),
        dict(reason="tripped",mask=3,failures=3),None]


@pytest.mark.parametrize("mask", [3,7,11])
def test_select_before_composer(mask):
    class Rooms:
        def sample(self,frame,expected):
            assert expected==2
            return dict(state="pending",group=2),{"group":2}
    geo=NS(title="header",listing="list")
    locate=Mock(return_value=(geo,mask))
    title=Mock(return_value=False)
    unit=load_unit("PurchaseRooms",extra_scope=dict(flow21=NS(KnowledgeRooms=Rooms),
        adaptive=NS(locate_navigation=locate),single=title,validate=lambda task:task,
        ReplyRooms=NS(commit=lambda app,out:dict(out,state="observed",readState="ready"))))
    app=object.__new__(unit.PurchaseRooms)
    app.ocr=NS()
    app.finder=None
    app.outbox=NS(current=Mock(return_value=None),editor36=True)
    frame=NS(pixels=None,dpi=96,physical=lambda b:b)
    assert app.sample(frame,0)[0]["state"]=="navigation_idle"
    app.outbox.current.return_value=dict(room=2,id="job",text="offline")
    gate,out=app.sample(frame,0)
    assert gate["state"]=="navigate" and gate["dest"]==2 and out is None
    assert "ticket" not in gate and "entry" not in gate
    assert not app.sample(frame,2)[0].get("rescue")  # click alone is insufficient
    title.return_value=True
    gate,out=app.sample(frame,2)
    assert gate["rescue"]==1 and gate["dest"]==2 and gate["layoutMask"]==mask
    title.assert_called_with(app.ocr,None,"header",unit.TARGETS[1])
    locate.return_value=(geo,15)
    title.return_value=False
    assert app.sample(frame,0)[0]["state"]=="navigate"
    title.return_value=True
    gate,out=app.sample(frame,2)
    assert gate["state"]=="pending" and gate["layoutMask"]==15 and out=={"group":2}
    app.book=app.watch=Mock()
    offer=app.commit(out)
    assert offer["ticket"]=="job" and offer["reply"]=="offline" and app.stage=="E"


@pytest.mark.parametrize("mask,dpi",[(0,96),(1,96),(3,120),(15,96)])
def test_invalid_window_never_navigates(mask,dpi):
    unit=load_unit("PurchaseRooms",extra_scope=dict(
        adaptive=NS(locate_navigation=lambda px:(None,mask))))
    app=object.__new__(unit.PurchaseRooms)
    app.ocr=NS()
    app.outbox=NS(current=lambda:dict(room=2),editor36=True)
    gate,out=app.sample(NS(pixels=None,dpi=dpi),0)
    assert gate["state"] in ("layout","scale") and not gate.get("rescue") and out is None


def test_switch_and_navigation_do_not_clear():
    rooms = load_unit("PurchaseRooms").PurchaseRooms
    app = object.__new__(rooms)
    task = dict(id="task", room=2)
    app.outbox = Mock(editor36=True)
    app.outbox.current.return_value = task
    for state in ("scroll", "layout", "title", "page"):
        app.read_sample = Mock(return_value=({"state": state, "layoutMask": 3 if state=="layout" else 15}, None))
        res = app.sample(None, 2)[0]
        assert res["state"] == state
        assert not res.get("rescue")
    app.outbox.editor_event.assert_not_called()
    app.editor_candidate = task
    assert app.editor_gate(None, 3, 0)["state"] == "revoked"
    app.outbox.current.return_value = None
    assert app.editor_gate(None, 2, 0)["state"] == "revoked"


@pytest.mark.parametrize("op", ["take", "submit"])
def test_revoke_before_grant(op):
    cls = load_unit("Outbox").Outbox
    out = object.__new__(cls)
    out.editor36 = True
    out.call = Mock(return_value={"ok": False})
    assert not out.grant({}, op)
    out.call.assert_called_once_with("check" + op.title(), {})
    assert out.next is None
    assert out.epoch == 1


def test_outbox_epoch_prevents_stale_poll_overwrite_and_adaptive_interval(tmp_path):
    cls = load_unit("Outbox").Outbox
    out = object.__new__(cls)
    out.state_lock = threading.Lock()
    out.epoch = 0
    out.next = None
    out.folder = tmp_path
    out.editor36 = True
    out.call = Mock(return_value={"ok": True})

    # Normal write when epoch unchanged
    seen = out.epoch
    assert out._set_next(seen, (time.monotonic(), {"id": "j1", "room": 2}))
    assert out.next is not None

    # Concurrent invalidation during in-flight poll
    seen_before_poll = out.epoch
    out.editor_event({"id": "j1", "room": 2, "tag": "t"}, "editor_clear_failed", "sample")
    assert out.next is None
    assert out.epoch == seen_before_poll + 1
    # Late poll write with stale epoch MUST be rejected!
    assert not out._set_next(seen_before_poll, (time.monotonic(), {"id": "j1", "room": 2}))
    assert out.next is None

    # Adaptive poll interval: 2s when queued/pending/retry, 4s when idle
    assert out.poll_interval({"ok": True, "job": None, "hasPending": False}) == 4
    assert out.poll_interval({"ok": True, "job": None, "hasPending": True}) == 2
    assert out.poll_interval({"ok": True, "job": {"id": "j1"}}) == 2
    assert out.poll_interval({"ok": True, "editorRetry": {"attempt": 1}}) == 2
    (tmp_path / "receipt22-abc.json").write_text("{}", encoding="utf8")
    assert out.poll_interval({"ok": True, "job": None, "hasPending": False}) == 2


def test_editor_gate_any_junk_bounce_and_fault_reporting():
    composer_mock = Mock()
    unread_mock = Mock()
    unit = load_unit(
        "PurchaseRooms",
        extra_scope={
            "composer": composer_mock,
            "unread_row": unread_mock,
            "query_for": lambda s: s,
        },
    )
    app = object.__new__(unit.PurchaseRooms)
    task = dict(id="a" * 32, room=2, text="商品：茶\n颜色：红\n进货：1件\n备注：送至百鑫")
    app.outbox = Mock(editor36=True)
    app.outbox.current.return_value = task
    app.outbox.call.return_value = {"ok": True}
    app.outbox.editor_event.return_value = True
    app.finder = None
    app.ocr = None
    app.purchase = task
    app.offer = None
    app.stage = ""
    geo = NS(title="T", chat="C")
    app.guard = Mock(return_value=geo)
    frame = NS(pixels=None, physical=lambda b: [10, 20, 300, 120])

    # Image/attachment card -> composer returns ('composer', entry, None) -> editor_gate enters clear flow!
    composer_mock.return_value = ("composer", "ENTRY_BOX", None)
    app.editor_candidate = task
    res = app.editor_gate(frame, 2, 0)
    assert res["state"] == "editor" and res["entry"] == [10, 20, 300, 120]

    # Collapsed/missing composer -> returns composer_not_visible with rescue=1
    composer_mock.return_value = ("size", None, None)
    res = app.editor_gate(frame, 2, 0)
    assert res["state"] == "composer_not_visible" and res["rescue"] == 1

    # Mode 2 after clearing to empty -> reports 'healed' and returns 'restored'
    composer_mock.return_value = ("empty", "ENTRY_BOX", None)
    assert app.editor_gate(frame, 2, 2)["state"] == "restored"
    app.outbox.editor_event.assert_called_with(task, "healed", "sample")

    # Mode 8 locates safe room (北极星通知中心) for stubborn composer bounce
    unread_mock.return_value = {"state": "sidebar", "x": 150, "y": 280, "guard": [100, 260, 260, 296]}
    bounce = app.editor_gate(frame, 2, 8)
    assert bounce["state"] == "bounce_click" and bounce["dest"] == 4

    # Mode 6 reports editor_clear_failed
    app.editor_candidate = task
    assert app.editor_gate(frame, 2, 6)["state"] == "busy"
    app.outbox.editor_event.assert_called_with(task, "editor_clear_failed", "sample")

    # report_fault maps codes 1..4 accurately
    for code, expected_kind, expected_phase in (
        (1, "wecom_restore_failed", "restore"),
        (2, "composer_not_visible", "restore"),
        (3, "editor_clear_failed", "sample"),
        (4, "ambiguous", "V"),
    ):
        app.purchase = task
        out = app.report_fault(2, code)
        assert out == {"state": "reported", "kind": expected_kind}
        app.outbox.editor_event.assert_called_with(task, expected_kind, expected_phase)


def test_receipt_recovery_preserves_offer_and_only_leaves_known_empty_group():
    geo = NS(title=1, chat=2)
    composer = Mock(return_value=("empty", 3, None))
    verify = Mock(return_value={"state": "retained", "ticket": "ticket", "group": 4})
    unit = load_unit("PurchaseRooms", extra_scope={
        "adaptive": NS(locate=lambda px: (geo, 15)), "composer": composer,
        "ReplyRooms": NS(action=verify), "validate": lambda task: task,
    })
    app = object.__new__(unit.PurchaseRooms)
    app.finder = NS(names={1: "测试群", 4: "通知中心"}, sync=lambda: True)
    app.ocr = Mock()
    app.ocr.read.return_value = [NS(score=.99, text="测试群")]
    app.guard = Mock(return_value=geo)
    app.outbox = Mock()
    task = app.purchase = {"id": "ticket", "room": 4, "text": "消息"}
    offer = app.offer = (4, "ticket", "消息", time.monotonic())
    frame = NS(pixels=None, dpi=96, physical=lambda box: box)
    app.stage = "V"
    route = app.receipt_route(frame, 4)
    assert (route["group"], route["dest"], route["ticket"]) == (1, 4, "ticket")
    composer.return_value = ("draft", 3, None)
    assert app.receipt_route(frame, 4)["state"] == "busy"
    app.ocr.read.return_value = [NS(score=.99, text="陌生群")]
    assert app.receipt_route(frame, 4)["state"] == "title"
    assert app.action(frame, 4, "Y")["state"] == "retained"
    assert app.stage == "V" and app.offer is offer
    app.outbox.received.assert_not_called()
    verify.return_value = {"state": "received", "group": 4, "ticket": "ticket"}
    app.action(frame, 4, "V")
    app.outbox.received.assert_called_once_with(task)
    assert app.stage == ""
    assert app.receipt_route(frame, 4)["state"] == "revoked"


def test_action_skips_history_for_normal_retry_and_auto_confirms_ambiguous():
    now = datetime.datetime(2026, 8, 1, 14, 5).timestamp()
    reply_action = Mock(return_value={"state": "blank"})
    fake_flow19 = NS(
        w=NS(
            read_chat=Mock(),
            read_bands=Mock(return_value=[NS(text="14:01", score=0.99, box=NS(left=495, right=505, bottom=80, center=(500, 75)))]),
        ),
        exact_lines=Mock(return_value=True),
        norm=lambda s: s,
        exact=Mock(return_value=True),
    )

    import sys

    unit = load_unit(
        "_norm_lines",
        "history_risk",
        "PurchaseRooms",
        extra_scope={
            "ReplyRooms": NS(action=reply_action),
            "validate": lambda t: t,
        },
    )

    app = object.__new__(unit.PurchaseRooms)
    text = "商品：岩味半斤\n颜色：黄色\n进货：1件\n备注：送至百鑫"
    base_task = dict(id="a" * 32, room=2, text=text)
    app.outbox = Mock(editor36=True)
    app.outbox.grant.return_value = True
    app.outbox.call.return_value = {"ok": True}
    app.finder = None
    app.ocr = None
    geo = NS(chat=NS(left=300, right=700, top=60, bottom=500))
    app.guard = Mock(return_value=geo)
    px = np.full((600, 800, 3), 255, dtype=np.uint8)
    frame = NS(pixels=px)

    # 1) Normal retry (editor_clear_failed, NOT ambiguous): must skip history_risk and grant directly!
    normal_retry = dict(base_task, _retry={"since": int(now - 120), "attempt": 1, "kind": "editor_clear_failed", "ambiguous": False})
    app.purchase = normal_retry
    app.offer = (2, normal_retry["id"], text, time.monotonic())
    app.stage = "E"
    res = app.action(frame, 2, "E")
    assert res["state"] == "blank"
    app.outbox.grant.assert_called_once_with(normal_retry, "checkTake")
    fake_flow19.w.read_chat.assert_not_called()

    # 2) Ambiguous retry where matching bubble (no red alert) exists -> auto-confirm, NO duplicate send!
    ambig_task = dict(base_task, _retry={"since": int(now - 120), "attempt": 1, "kind": "ambiguous", "ambiguous": True})
    app.purchase = ambig_task
    app.offer = (2, ambig_task["id"], text, time.monotonic())
    app.stage = "E"
    app.outbox.grant.reset_mock()
    msg_box = NS(left=400, right=650, top=120, bottom=200, contains=lambda pt: False)
    fake_flow19.w.read_chat.return_value = (
        [NS(message=NS(direction="OUTBOUND", kind="TEXT", text=text, box=msg_box))],
        False,
        False,
        {},
    )
    prev = sys.modules.get("flow19")
    sys.modules["flow19"] = fake_flow19
    try:
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(unit.time, "time", lambda: now)
            res = app.action(frame, 2, "E")
            assert res["state"] == "revoked"
            app.outbox.received.assert_called_once_with(ambig_task)
            app.outbox.call.assert_called_with("confirmed", ambig_task)
            app.outbox.grant.assert_not_called()

            # 3) Ambiguous retry where only unrelated outbound bubble exists -> confirmed NOT sent -> resends!
            app.purchase = ambig_task
            app.offer = (2, ambig_task["id"], text, time.monotonic())
            app.stage = "E"
            fake_flow19.exact_lines.return_value = False
            fake_flow19.w.read_chat.return_value = (
                [NS(message=NS(direction="OUTBOUND", kind="TEXT", text="商品：别的产品\n颜色：蓝\n进货：5件\n备注：送至百鑫", box=msg_box))],
                False,
                False,
                {},
            )
            res2 = app.action(frame, 2, "E")
            assert res2["state"] == "blank"
            app.outbox.grant.assert_called_once_with(ambig_task, "checkTake")
    finally:
        if prev is None:
            sys.modules.pop("flow19", None)
        else:
            sys.modules["flow19"] = prev


def test_composer_returns_entry_box_for_image_or_attachment_junk():
    # Parse only inspect02.composer without starting OCR.
    inspect_src = (ROOT / "desktop/sendtest/inspect02.py").read_text("utf8")
    assert "return 'composer', entry, None" in inspect_src


def test_removed_false_positive_draft_veto_and_imm_composing():
    editor_cs = (ROOT / "desktop/lab22/EditorGuard.cs").read_text("utf8")
    auto_cs = (ROOT / "desktop/lab19/AutoReply.cs").read_text("utf8")
    guard_cs = (ROOT / "desktop/lab18/Guard18.cs").read_text("utf8")
    assert "DraftVeto" not in editor_cs and "DraftVeto" not in auto_cs
    assert "ImmGetContext" not in editor_cs and "Composing(" not in editor_cs
    assert "15000" not in guard_cs and ":5000;" in guard_cs
    assert "RecordSyntheticInput(" in guard_cs
    # NEVER send VK_ESCAPE to WeWorkWindow (WeCom 5.0 hides main window to tray on ESC).
    assert "DismissOverlayWithEsc" not in editor_cs and "DismissOverlayWithEsc" not in auto_cs
    assert "EscapeKeys" not in editor_cs and "new Stroke(27" not in editor_cs and "dismiss-esc" not in editor_cs
    assert "0x001F" in editor_cs and "DismissOpenMenuSafe" in editor_cs and "DismissOpenMenuSafe" in auto_cs


@pytest.mark.skipif(os.name != "nt", reason="Windows C# compiler required")
def test_csharp_fast_heal_window_restore_and_input_guard(tmp_path):
    guard_src = (ROOT / "desktop/lab18/Guard18.cs").read_text("utf8")
    editor_src = (ROOT / "desktop/lab22/EditorGuard.cs").read_text("utf8")
    # Extract pure testable classes WindowRestorePlan and EditorHealPolicy from EditorGuard.cs.
    pure = editor_src[editor_src.index("static class WindowRestorePlan") : editor_src.index("sealed partial class Observer")]
    driver = tmp_path / "FastHealTest.cs"
    driver.write_text(
        "using System;\nusing System.Drawing;\n"
        + pure
        + r"""
class TestDriver {
    static void Check(bool ok, string name){ if(!ok) throw new Exception("FAIL: " + name); }
    public static void Main(){
        Check(InputGuard.Test() == 0, "InputGuard.Test");
        Check(InputGuard.TestSyntheticInput(), "InputGuard.TestSyntheticInput");
        Check(ComposerBreaker.Test(), "ComposerBreaker.Test");
        Check(WindowRestorePlan.Test(), "WindowRestorePlan.Test");
        Check(EditorHealPolicy.Test(), "EditorHealPolicy.Test");
        // Verify 5s hold (not 15s) and 2s human idle window explicitly.
        var g = new InputGuard();
        var p = new Point(20, 20);
        g.Sample(10, p, false, true, 0);
        Check(g.Sample(10, p, false, true, 3000), "startup-3s");
        Check(!g.Sample(11, p, false, true, 4000), "real-input-locks");
        Check(!g.Sample(11, p, false, true, 8999), "still-locked-at-4999ms");
        Check(g.Sample(11, p, false, true, 9000), "released-at-5000ms");
        Check(!g.HumanIdle(2000, 5999), "human-idle-false-under-2s");
        Check(g.HumanIdle(2000, 6000), "human-idle-true-at-2s");
        Check(!WindowRestorePlan.NeedsSizeOrMove(new Rectangle(-30,80,1080,760),new Rectangle(0,0,1920,1040)), "negative-left");
        var edit = new InputGuard();
        edit.Sample(10,p,false,true,0);
        edit.Sample(11,p,false,true,4000);
        Check(!edit.RecordSyntheticInput(11,5999,5999,p,p,5999,"clear-1"), "yield-before-2s");
        Check(edit.RecordSyntheticInput(11,6000,6000,p,p,6000,"clear-1"), "clear-at-2s");
        Check(!edit.SendIdle(6000), "no-early-send");
        // Verify Ctrl+A / BackSpace / Delete / Ctrl+V never self-lock (and no ESC is sent during restore).
        Check(g.RecordSyntheticInput(11, 9100, 9100, p, p, 9100, "ctrl-a"), "syn-ctrl-a");
        Check(g.RecordSyntheticInput(9100, 9120, 9120, p, p, 9120, "backspace"), "syn-bs");
        Check(g.RecordSyntheticInput(9120, 9140, 9140, p, p, 9140, "delete"), "syn-del");
        Check(g.RecordSyntheticInput(9140, 9160, 9160, p, p, 9160, "paste"), "syn-paste");
        Check(g.Sample(9160, p, false, true, 9165), "not-self-locked");
        // Verify restore -> foreground release does NOT re-lock InputGuard and menu dismiss only uses WM_CANCELMODE.
        Check(!g.Sample(9160, p, false, false, 9200) && g.reason == "foreground", "fg-lost-sets-foreground-hold");
        Check(WindowRestorePlan.MenuDismissAction(false) == "none", "no-menu-no-action");
        Check(WindowRestorePlan.MenuDismissAction(true) == "WM_CANCELMODE", "open-menu-uses-cancelmode");
        Check(g.ReleaseForegroundHold(9250, 2000), "release-fg-hold");
        Check(g.Sample(9160, p, false, true, 9255), "fg-stable-immediately-after-restore");
        // Verify anti-flap backoff ladder prevents 3s infinite flicker loop.
        Check(WindowRestorePlan.NextRestoreDelayMs(0) == 2500, "delay-0");
        Check(WindowRestorePlan.NextRestoreDelayMs(1) == 3000, "delay-1");
        Check(WindowRestorePlan.NextRestoreDelayMs(2) == 6000, "delay-2");
        Check(WindowRestorePlan.NextRestoreDelayMs(3) == 12000, "delay-3");
        Check(WindowRestorePlan.NextRestoreDelayMs(4) == 30000, "delay-4");
        Check(WindowRestorePlan.NextRestoreDelayMs(8) == 30000, "delay-capped-30s");
        // Verify 3-tier WeWorkWindow selection:
        // (1) 1 normal visible main window + N hidden / 0x0 / tiny WeWorkWindow helpers -> picks main, NOT multiple.
        string outcome;
        int picked = WindowRestorePlan.SelectMainIndex(
            new[] { false, false, true, true, true, false },
            new[] { false, false, false, false, false, false },
            new[] { true, true, true, true, true, true },
            new[] { 0, 1080, 0, 1280, 100, 500 },
            new[] { 0, 720, 0, 820, 80, 400 },
            out outcome);
        Check(picked == 3 && outcome == "visible", "1-visible-plus-hidden-0x0-helpers");
        // (2) 2 real visible main windows -> multiple.
        picked = WindowRestorePlan.SelectMainIndex(
            new[] { true, true, false },
            new[] { false, false, false },
            new[] { true, true, true },
            new[] { 1280, 1024, 0 },
            new[] { 820, 700, 0 },
            out outcome);
        Check(picked == -1 && outcome == "multiple", "2-real-visible-windows");
        // (3) 0 visible + 1 minimized + N hidden helpers -> minimized, NOT multiple.
        picked = WindowRestorePlan.SelectMainIndex(
            new[] { false, true, false },
            new[] { false, true, false },
            new[] { true, true, true },
            new[] { 0, 0, 1200 },
            new[] { 0, 0, 800 },
            out outcome);
        Check(picked == 1 && outcome == "minimized", "1-minimized-plus-hidden-helpers");
        // (4) 0 visible + 0 minimized + multiple hidden tray WeWorkWindow -> single largest hidden handle, NEVER multiple.
        picked = WindowRestorePlan.SelectMainIndex(
            new[] { false, false, false },
            new[] { false, false, false },
            new[] { true, true, true },
            new[] { 0, 960, 1280 },
            new[] { 0, 640, 800 },
            out outcome);
        Check(picked == 2 && outcome == "hidden", "multi-hidden-tray-no-multiple");
        Console.WriteLine("CSHARP_OK");
    }
}
""",
        encoding="utf-8",
    )
    guard_file = tmp_path / "Guard18.cs"
    guard_file.write_text(guard_src, encoding="utf-8")
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    exe = tmp_path / "FastHealTest.exe"
    subprocess.run(
        [
            str(compiler),
            "/nologo",
            "/codepage:65001",
            "/define:LAB22",
            "/r:System.Drawing.dll",
            f"/out:{exe}",
            str(guard_file),
            str(driver),
        ],
        cwd=tmp_path,
        check=True,
    )
    res = subprocess.run([str(exe)], cwd=tmp_path, check=True, capture_output=True, text=True)
    assert "CSHARP_OK" in res.stdout


@pytest.mark.parametrize("fault,kind", [(5, "draft_ocr_mismatch"), (6, "editor_clear_failed")])
def test_draft_stop_retries_original_queued_ticket_before_any_grant(fault, kind):
    reply = Mock(side_effect=[{"state": "blank"}, {"state": "draft"}])
    unit = load_unit("PurchaseRooms", extra_scope={"ReplyRooms": NS(action=reply), "validate": lambda j: j})
    app = object.__new__(unit.PurchaseRooms)
    task = dict(id="f"*32, room=2, text="one\\ntwo", _retry={"attempt": 2})
    app.purchase = task
    app.offer = (2, task["id"], task["text"], time.monotonic())
    app.stage = "E"
    app.outbox = Mock(editor36=True)
    assert app.action(None, 2, "E")["state"] == "blank"
    assert app.action(None, 2, "D")["state"] == "draft"
    assert app.authorize(2)["state"] == "expired"
    app.outbox.grant.assert_called_once_with(task, "checkTake")
    assert app.report_fault(2, fault)["state"] == "reported"
    app.outbox.editor_event.assert_called_once_with(task, kind, "E")
    app.outbox.health.outcome.assert_called_once_with(task, "draft_ocr_mismatch")
    app.outbox.current.assert_not_called()
    assert app.report_fault(2, 5)["state"] == "idle"
    assert app.purchase is app.offer is None


def test_authorize_once_after_draft_check():
    unit = load_unit("PurchaseRooms")
    app = object.__new__(unit.PurchaseRooms)
    task = dict(id="b"*32, room=2, text="ok")
    app.purchase = task
    app.offer = (2, task["id"], "ok", time.monotonic())
    app.stage = "checked"
    app.outbox = Mock()
    assert app.authorize(3)["state"] == "expired"
    assert app.authorize(2) == dict(state="authorized", group=2, ticket=task["id"])
    assert app.authorize(2)["state"] == "expired"
    assert [c.args[1] for c in app.outbox.grant.call_args_list] == ["take", "submit"]
    assert app.stage == "V"


def test_submit_starts_own_clock_without_extending_authorization():
    clock = Mock(return_value=124.)
    unit = load_unit("PurchaseRooms", extra_scope={"time": NS(monotonic=clock)})
    app = object.__new__(unit.PurchaseRooms)
    app.purchase = dict(id="b"*32, room=1, text="ok")
    app.offer = (1, app.purchase["id"], "ok", 100.)
    app.stage = "checked"
    app.outbox = Mock()
    clock.return_value = 126.
    assert app.authorize(1)["state"] == "expired"
    app.outbox.grant.assert_not_called()
    clock.side_effect = [124., 127.]
    assert app.authorize(1)["state"] == "authorized"
    assert app.verification == ((app.purchase["id"], 100.), 127.)
    assert app.offer[3] == 100.


@pytest.mark.skipif(os.name != "nt", reason="Windows C# compiler required")
def test_verification_jsonl_and_pending_marker(tmp_path):
    import json

    source = (ROOT / "desktop/lab19/AutoReply.cs").read_text("utf8")
    attempt = source[source.index("sealed class DeliveryAttempt"):source.index("sealed partial class Observer")]
    driver = tmp_path / "Verify.cs"
    driver.write_text(
        "using System; using System.IO; using System.Threading.Tasks;\n" + attempt + r"""
class Lab {
    public static int Now=1;
    public static void Log(string name,object row){
        var json=new System.Web.Script.Serialization.JavaScriptSerializer();
        File.AppendAllText(name+".jsonl",json.Serialize(row)+"\n");
    }
    static void Main(){
        var a=new DeliveryAttempt("delivery.pending");
        a.Arm();a.Record(2,2);
        int i=0;
        foreach(string code in new[]{"wrap_mismatch","ocr_low","editor_non_empty","no_new_bubble",
                                      "not_at_bottom","red_alert","private message and key"}){
            a.LogVerification(1,8,++i,42,DeliveryAttempt.VerificationCode("missing",code));
        }
        if(a.Abort(()=>{throw new Exception();},()=>Task.FromResult(true)).Result)
            throw new Exception();
    }
}
""", encoding="utf8")
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([compiler, "/nologo", "/r:System.Web.Extensions.dll", driver], cwd=tmp_path, check=True)
    subprocess.run([tmp_path / "Verify.exe"], cwd=tmp_path, check=True)
    assert (tmp_path / "delivery.pending").read_bytes() == b"\x01"
    rows = (tmp_path / "delivery.jsonl").read_text("utf8").splitlines()
    expected = ["wrap_mismatch", "ocr_low", "editor_non_empty", "no_new_bubble",
                "not_at_bottom", "red_alert", "reader_error"]
    assert [json.loads(row) for row in rows] == [
        dict(at=1, g=1, source=8, action="verify", round=i, elapsedMs=42, reason=reason, submitted=True)
        for i, reason in enumerate(expected, 1)]


def test_partial_geometry_search_only_and_task_revocation():
    # Use production geometry and search steps with synthetic seams and OCR.
    # Importing watch directly installs a process-wide offline audit hook.
    from collections import namedtuple
    from dataclasses import dataclass

    class Box(namedtuple("Box","left top right bottom")):
        width=property(lambda b:b.right-b.left)
        center=property(lambda b:((b.left+b.right)//2,(b.top+b.bottom)//2))
        def crop(self,px):
            return px[self.top:self.bottom,self.left:self.right]

    def extract(path,names,scope):
        tree=ast.parse((ROOT/path).read_text("utf8"))
        tree.body=[n for n in tree.body if getattr(n,"name","") in names]
        exec(compile(tree,path,"exec"),scope)
        return NS(**scope)

    pixels=np.full((700,1000,3),255,np.uint8)
    pixels[76,321:]=220
    adaptive=extract("desktop/autoim/station/adaptive.py",
        {"locate","locate_navigation","Geometry","Navigation","Frame"},
        dict(Box=Box,np=np,dataclass=dataclass,seam=Mock(side_effect=lambda px,lo,hi,v:320 if lo==194 else None)))
    frame=adaptive.Frame(pixels,1000,700,96)
    assert adaptive.locate(pixels)==(None,3)
    geo,mask=adaptive.locate_navigation(pixels)
    assert mask==3 and not hasattr(geo,"chat")
    result=Mock(return_value=("result",Box(140,100,320,130)))
    targets=("群一","群二","群三")
    reader=extract("desktop/sendtest/inspect02.py",
        {"inspect","single","search_box","search_bar","focused_search","recover_search"},
        dict(Box=Box,np=np,adaptive=adaptive,NAMES=targets,ROUTE=(2,3,1,2),search_result=result))
    unit=load_unit("PurchaseRooms",extra_scope=dict(inspect=reader.inspect,TARGETS=targets,PROBE=250))
    app=object.__new__(unit.PurchaseRooms)
    app.readers={1,2,3}
    app.search_state={}
    app.finder=None
    app.navigation_id="job"
    task=dict(room=2,id="job")
    app.outbox=NS(current=lambda:task)
    app.ocr=Mock()
    app.ocr.read.return_value=[]
    assert app.search(frame,0,2,"S",None)["state"]=="search"
    app.ocr.read.return_value=[NS(text="搜索",score=.99)]
    assert app.search(frame,0,2,"S",None)["state"]=="search_box"
    assert app.search(frame,0,2,"F",None)["state"]=="search_focus"
    app.ocr.read.return_value=[NS(text="群二",score=.99)]
    popup=NS(width=390,height=405,dpi=96,pixels=None)
    hit=app.search(frame,0,2,"Q",popup)
    assert hit["state"]=="result" and hit["dest"]==2 and "entry" not in hit
    assert app.search(frame,0,2,"Q",popup)["state"]=="anchor"
    task["id"]="replacement"
    assert app.search(frame,0,2,"S",None)["state"]=="revoked"
    for op in "EDV":
        assert reader.inspect(frame,app.ocr,op,3)["state"]=="layout"
