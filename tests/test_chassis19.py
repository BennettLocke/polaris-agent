"""Fault injection without the live OCR, business server or WeCom."""
import ast
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import threading
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from desktop.lab22 import contract22 as contract
from test_desktop_channel38 import sample_channel_task
from test_desktop_editor36 import load_unit

ROOT = Path(__file__).resolve().parents[1]
TASK = dict(room=2, id="a"*32, tag="b"*64)


def outbox(folder):
    cls = load_unit("Outbox", extra_scope=dict(json=json, re=re, os=os, VERSION=contract.VERSION)).Outbox
    box = object.__new__(cls)
    box.folder, box.lock, box.closed = folder, threading.Lock(), threading.Event()
    box.next, box.upload, box.learner = None, None, None
    box.schedule, box.epoch, box.health = {}, 0, Mock()
    box.proc = NS(stdin=BytesIO(), stdout=BytesIO(), poll=lambda: None)
    box.report = NS(batch=lambda: None)
    return box


def test_bad_receipt_and_unacknowledged_do_not_block_poll(tmp_path):
    box = outbox(tmp_path)
    for name, value in (("broken", "{"), ("missing", "{}"), ("wrong", "[]")):
        (tmp_path/f"receipt22-{name}.json").write_text(value)
    box.received(TASK)
    path = tmp_path / ("receipt22-"+TASK["id"]+".json")
    path.rename(path.with_suffix(".part"))
    box.restore_parts()
    box.call = Mock(return_value={"ok": False})
    box.flush_once()
    assert json.loads(path.read_text()) == TASK
    assert len(list((tmp_path/"quarantine22").glob("*.bad"))) == 3
    box.closed.wait = lambda delay: box.closed.set()
    box.call.return_value = {"ok": True}
    box.loop()
    box.call.assert_called_with("poll")
    assert json.loads(path.read_text()) == TASK
    box.closed.clear()
    box.flush_once()
    box.call.assert_called_with("confirmed", TASK)
    assert not path.exists()


@pytest.mark.parametrize("op", ["multiple","missing","unresolved","uncertain","editorEvent"])
def test_network_loss_restart_replays_same_event_only(tmp_path, op):
    box = outbox(tmp_path)
    event = dict(TASK, _failure="red_alert")
    if op == "editorEvent":
        event.update(eventId="c"*32, phase="E", kind="ledger_conflict", since=123, attempt=0)
    with pytest.raises(OSError):
        box.call(op, event)
    first = json.loads(box.proc.stdin.getvalue())
    assert re.fullmatch("[0-9a-f]{32}", first["eventId"])
    pending, = tmp_path.glob("event22-*.json")
    assert json.loads(pending.read_text()) == first
    box = outbox(tmp_path)
    reply = json.dumps(dict(ok=True, isolated=TASK["id"])).encode()
    box.proc.stdout = BytesIO(b'{}\n' + reply + b'\n')
    box.flush_once()
    assert pending.exists()
    box.flush_once()
    assert not pending.exists()
    assert list(map(json.loads, box.proc.stdin.getvalue().splitlines())) == [first, first]


def test_wire_eof_discards_connection_no_grant_replay():
    frames = [b'{"op":"submit"}\n', b'{"op":"poll"}\n']
    children = [Mock(stdin=BytesIO(), stdout=BytesIO(line)) for line in
                (b'{"ok":true}', b'{"ok":true}\n')]
    output = BytesIO()
    unit = load_unit("supervise_wire", extra_scope=dict(
        sys=NS(stdin=NS(buffer=frames), stdout=NS(buffer=output)), json=json,
        start_wire=Mock(side_effect=children)))
    unit.supervise_wire()
    assert [child.stdin.getvalue() for child in children] == frames
    assert output.getvalue() == b'{}\n{"ok":true}\n'
    assert all(child.kill.called for child in children)


def test_layout_probe_and_safe_room_preserve_offer():
    tree = ast.parse((ROOT/"desktop/autoim/station/adaptive.py").read_text("utf8"))
    tree.body = [n for n in tree.body if getattr(n, "name", None) == "layout_probe"]
    scope = dict(locate_navigation=Mock(side_effect=[(None,0)]*3+[(object(),15)]))
    exec(compile(tree,"adaptive.py","exec"),scope)
    frame = NS(pixels=None, dpi=96, physical=lambda box:box)
    unit = load_unit("PurchaseRooms", extra_scope=dict(adaptive=NS(**scope),
        composer=lambda *a:("empty",1,None), unread_row=lambda *a, **kw:dict(x=150,y=97)))
    room = object.__new__(unit.PurchaseRooms)
    assert [room.editor_gate(frame,0,11)["state"] for _ in range(4)] == ["layout"]*3+["restored"]
    room.editor_candidate = TASK
    room.outbox = NS(current=Mock(return_value=TASK))
    room.guard = Mock(return_value=NS(chat=1))
    room.selected = Mock(return_value=True)
    room.ocr, room.offer, room.stage = None, ("original",), "D"
    assert room.editor_gate(frame,2,8)["dest"] == 4
    assert room.editor_gate(frame,2,12)["dest"] == 2
    room.outbox.current.return_value = dict(TASK, id="d"*32)
    assert room.editor_gate(frame,2,12)["state"] == "revoked"
    assert room.offer == ("original",) and room.stage == "D" and room.editor_candidate is TASK


def test_warehouse_and_utf16_boundaries():
    assert sample_channel_task(reply="😀"*14)["text"] == "😀"*14
    for message in ("😀"*15, "标题\n"+"😀"*19):
        with pytest.raises(ValueError):
            sample_channel_task(reply=message)
    receipt = dict(title="礼盒", color="红", vendor="厂家", warehouse="仓"*16,
                   template=contract.DEFAULT_TEMPLATE, note="", arrival="", pack=0)
    job = dict(kind="进货",items=[["SJ1111","1","套"]],room=5,ref="9999",format="简短",
               supplier=dict(group="测试供应商群",revision=1),receipt=receipt)
    assert "仓"*16 in contract.render(job)
    receipt["warehouse"] += "库"
    with pytest.raises(ValueError):
        contract.render(job)


@pytest.mark.skipif(os.name != "nt", reason="Windows C# compiler required")
def test_reader_timeout_then_late_frame_and_new_reader(tmp_path):
    worker = (ROOT/"desktop/lab18/Worker.cs").read_text("utf8")
    policy = worker[worker.index("    static async Task<string> ReadWithDeadline"):
                    worker.index("    async Task<Frame> Call")]
    assert "ReadWithDeadline(task,Task.Delay(35000)" in worker
    driver = tmp_path/"Test.cs"
    driver.write_text("""
using System;
using System.Threading.Tasks;
class Program {
""" + policy + """
    static void Main(){
        var old=new TaskCompletionSource<string>();
        var deadline=new TaskCompletionSource<bool>();
        bool discarded=false;
        var failed=ReadWithDeadline(old.Task,deadline.Task,()=>discarded=true);
        deadline.SetResult(true);
        try{failed.GetAwaiter().GetResult();throw new Exception();}
        catch(InvalidOperationException ex){if(!discarded||ex.Message!="reader-timeout")throw;}
        var fresh=new TaskCompletionSource<string>();
        var current=ReadWithDeadline(fresh.Task,Task.Delay(35000),()=>{throw new Exception();});
        old.SetResult("stale-grant");
        if(current.IsCompleted)throw new Exception();
        fresh.SetResult("fresh");
        if(current.Result!="fresh")throw new Exception();
    }
}
""",encoding="utf8")
    compiler = Path(os.environ["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([str(compiler),"/nologo",str(driver)], cwd=tmp_path, check=True)
    subprocess.run([str(tmp_path/"Test.exe")], cwd=tmp_path, check=True, timeout=10)
