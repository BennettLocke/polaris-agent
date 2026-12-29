"""Contract, C# PurchaseFormat.ChannelReply, and desktop flow22 ChannelWatch tests."""

import ast
import collections
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from desktop.lab22.contract22 import render, validate

ROOT = Path(__file__).resolve().parents[1]
FLOW_SOURCE = (ROOT / "desktop/lab22/flow22.py").read_text("utf8")


def sample_channel_task(**cr_overrides):
    cr = {
        "group": "北极星测试群",
        "formal": False,
        "revision": 0,
        "token": "a" * 32,
        "reply": "可用库存\n喜悦 红 A1 · 主仓 可用 12套",
        "denied": False,
    }
    cr.update(cr_overrides)
    room = 5 if cr["formal"] else 1
    task = {
        "id": "b" * 32,
        "kind": "大脑回复",
        "room": room,
        "ref": "2205",
        "items": [],
        "channel_reply": cr,
    }
    task["text"] = render(task)
    return task


def test_contract22_channel_reply_rendering_and_whitelist():
    t_multi = sample_channel_task()
    assert validate(t_multi)["text"] == "可用库存\n喜悦 红 A1 · 主仓 可用 12套"

    t_single = sample_channel_task(reply="当前权限不支持修改订单。", denied=True)
    assert validate(t_single)["text"] == "当前权限不支持修改订单。"

    assert len(sample_channel_task(reply="\n".join(["清单"]*20))["text"].splitlines()) == 20
    t_formal = sample_channel_task(formal=True, group="星光客户群", revision=3)
    assert validate(t_formal)["room"] == 5

    # Reject tampered text, room 4, @ / ＠ mentions, >36 chars, single line >28 chars
    with pytest.raises(ValueError):
        validate(t_multi | {"text": "被篡改的文本"})
    with pytest.raises(ValueError):
        render(t_multi | {"room": 4})
    for bad in (
        {"reply": "@所有人 查库存"},
        {"reply": "＠北极星 查库存"},
        {"reply": "第一行\r\n第二行"},
        {"reply": "单" * 29},
        {"reply": "行1\n" + "字" * 37},
        {"reply": "\n".join("单" * 28 for _ in range(20))},
        {"reply": ""},
        {"token": "short"},
    ):
        with pytest.raises(ValueError):
            sample_channel_task(**bad)


@pytest.mark.skipif(os.name != "nt", reason="Windows C# compiler required")
def test_csharp_purchase_format_channel_reply_whitelist(tmp_path):
    t_multi = sample_channel_task()["text"]
    t_single = sample_channel_task(reply="当前权限不支持修改订单。", denied=True)["text"]

    driver = tmp_path / "CheckChannelFormat.cs"
    driver.write_text(
        r'''
using System;
class CheckChannelFormat {
    static void Require(bool ok, string msg){ if(!ok) throw new Exception(msg); }
    public static void Main(string[] args){
        string multi = args[0], single = args[1];
        Require(PurchaseFormat.ChannelReply(multi, 1), "multi room 1");
        Require(PurchaseFormat.ChannelReply(multi, 5), "multi room 5");
        Require(PurchaseFormat.ChannelReply(single, 1), "single room 1");
        // Never allow room 4 or out-of-range
        Require(!PurchaseFormat.ChannelReply(multi, 4), "room 4 blocked");
        Require(!PurchaseFormat.ChannelReply(multi, 0), "room 0 blocked");
        Require(!PurchaseFormat.ChannelReply(multi, 205), "room 205 blocked");
        // Reject @ / ＠ / CR / >28 single / >36 multi / empty line
        Require(!PurchaseFormat.ChannelReply("@北极星 查库存", 1), "at sign blocked");
        Require(!PurchaseFormat.ChannelReply("＠北极星 查库存", 1), "fullwidth at blocked");
        Require(!PurchaseFormat.ChannelReply("第一行\r\n第二行", 1), "cr blocked");
        Require(!PurchaseFormat.ChannelReply(new string('字', 29), 1), "single > 28 blocked");
        Require(!PurchaseFormat.ChannelReply("标题\n" + new string('字', 37), 1), "multi > 36 blocked");
        Require(!PurchaseFormat.ChannelReply("标题\n\n正文", 1), "empty line blocked");
        string many = "第1行";
        for(int i=2;i<=13;i++) many += "\n第" + i + "行";
        Require(PurchaseFormat.ChannelReply(many, 1), "long list");
        Console.WriteLine("OK");
    }
}
''',
        encoding="utf-8",
    )
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    exe = tmp_path / "CheckChannelFormat.exe"
    subprocess.run(
        [
            str(compiler),
            "/nologo",
            "/codepage:65001",
            f"/out:{exe}",
            str(ROOT / "desktop/lab22/PurchaseFormat.cs"),
            str(driver),
        ],
        cwd=tmp_path,
        check=True,
    )
    res = subprocess.run(
        [str(exe), t_multi, t_single],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    assert "OK" in res.stdout


def _load_flow22_classes():
    sys.path.insert(0, str(ROOT / "desktop/autoim/station"))
    tree = ast.parse(FLOW_SOURCE)
    tree.body = [
        n
        for n in tree.body
        if getattr(n, "name", "") in ("ChannelWatch", "PurchaseRooms", "actual_room")
    ]
    scope = {
        "collections": collections,
        "hashlib": hashlib,
        "json": json,
        "Path": Path,
        "re": re,
        "time": time,
        "flow21": NS(KnowledgeRooms=object),
        "TARGETS": ("北极星测试群", "北极星测试群2", "北极星测试群3", "北极星通知中心"),
    }
    exec(compile(tree, "flow22.py", "exec"), scope)
    return scope["ChannelWatch"], scope["PurchaseRooms"]


def _make_row(sender, text, *, direction="INBOUND", kind="TEXT", source="label", score=0.95, status="OK"):
    return NS(
        source=source,
        score=score,
        message=NS(
            direction=direction,
            kind=kind,
            sender_name=sender,
            text=text,
            status=status,
        ),
    )


def test_desktop_channel_watch_staff_gate_dedupe_and_anti_loop():
    ChannelWatch, PurchaseRooms = _load_flow22_classes()

    sent_calls = []

    class FakeChannel:
        def __init__(self):
            self.schedule = {
                "read": time.monotonic(),
                "now": int(time.time()),
                "monitor": True,
                "globalStaff": ["老板管理员"],
                "channel38": {"enabled": True, "rooms": [1], "botNames": ["北极星"], "revision": 1},
            }

        def call(self, op, data):
            sent_calls.append((op, data))
            return {"ok": True, "accepted": True}

    ch = FakeChannel()
    watch = ChannelWatch(ch)

    class FakeStore:
        staff = []
        data = {"groups": {"1": {"total": 10}}}

        def signature(self, g, row):
            return f"{row.message.sender_name}:{row.message.text}"

        def tag(self, kind, g, total, sig):
            return hashlib.sha256(f"{kind}:{g}:{total}:{sig}".encode()).hexdigest()[:32]

    app = NS(
        finder=NS(fresh_channel_badge=lambda name: False),
        history=NS(stores=[FakeStore(), FakeStore(), FakeStore()]),
        readers={1: NS(items=[])},
    )
    out = {"visible": {"noDir": 0}}

    # Initial baseline visit does NOT trigger on historical message
    app.readers[1].items = [_make_row("老板管理员", "@北极星 历史旧消息")]
    assert not watch.observe_test_room(app, {"group": 1, "readState": "base", "fresh": 0}, out, None)
    assert sent_calls == []

    # 1) Non-staff customer @北极星 -> strictly ignored
    app.readers[1].items.append(_make_row("外部客户", "@北极星 查库存"))
    watch.observe_test_room(app, {"group": 1, "readState": "append", "fresh": 1}, out, None)
    watch.observe_test_room(app, {"group": 1, "readState": "ready", "fresh": 0}, out, None)
    assert sent_calls == []

    # 2) Bot's own OUTBOUND message -> strictly ignored
    app.readers[1].items.append(_make_row("", "@北极星 查库存", direction="OUTBOUND"))
    watch.observe_test_room(app, {"group": 1, "readState": "append", "fresh": 1}, out, None)
    watch.observe_test_room(app, {"group": 1, "readState": "ready", "fresh": 0}, out, None)
    assert sent_calls == []

    # 3) Global staff @北极星 -> 1st frame queues candidate, 2nd stable frame emits once!
    app.readers[1].items.append(_make_row("老板管理员", "@北极星 查喜悦红库存"))
    assert not watch.observe_test_room(app, {"group": 1, "readState": "append", "fresh": 1}, out, None)
    assert sent_calls == []
    assert watch.observe_test_room(app, {"group": 1, "readState": "ready", "fresh": 0}, out, None)
    assert len(sent_calls) == 1
    op, payload = sent_calls[0]
    assert op == "channel38"
    assert payload["room"] == 1
    assert payload["group"] == "北极星测试群"
    assert payload["sender"] == "老板管理员"
    assert "policy" not in payload
    assert "channel" not in payload

    # 3rd frame with same message does NOT re-emit
    assert not watch.observe_test_room(app, {"group": 1, "readState": "ready", "fresh": 0}, out, None)
    assert len(sent_calls) == 1

    # PurchaseRooms.channel_allowed & source=9 / C# wiring
    rooms_app = object.__new__(PurchaseRooms)
    task = sample_channel_task(formal=True, group="星光客户群", revision=2)
    rooms_app.outbox = Mock(editor36=True, channel38=True)
    rooms_app.outbox.current.return_value = task
    rooms_app.finder = NS(
        sync=lambda: {"monitor": True},
        catalog={5: ["星光客户群", "客户群", 2, True, []]},
    )
    assert rooms_app.channel_allowed(task)
    # Reject UV 工作群 or 进货群
    rooms_app.finder.catalog[5] = ["星光客户群", "工作群", 2, False, []]
    assert not rooms_app.channel_allowed(task)
    rooms_app.finder.catalog[5] = ["星光客户群", "进货群", 2, False, []]
    assert not rooms_app.channel_allowed(task)

    paste = (ROOT / "desktop/lab22/PurchasePaste.cs").read_text("utf8")
    auto = (ROOT / "desktop/lab19/AutoReply.cs").read_text("utf8")
    api = (ROOT / "desktop/lab22/PurchaseApi.cs").read_text("utf8")
    assert "source==9?PurchaseFormat.ChannelReply(text,active):" in paste
    assert "if(v.source==9)return PurchaseFormat.ChannelReply(v.reply,v.group);" in auto
    assert "await IsolateDelivery(v,delivery,editor,draft,cause)" in auto
    assert 'j.S("kind")=="大脑回复"' in api


def test_desktop_channel_watch_dynamic_authorized_group():
    ChannelWatch, _ = _load_flow22_classes()
    sent_calls = []

    class FakeChannel:
        def __init__(self):
            self.schedule = {
                "read": time.monotonic(),
                "now": int(time.time()),
                "monitor": True,
                "globalStaff": ["老板管理员"],
                "channel38": {"enabled": True, "rooms": [1, 5], "botNames": ["北极星"], "revision": 2},
            }

        def call(self, op, data):
            sent_calls.append((op, data))
            return {"ok": True, "accepted": True}

    watch = ChannelWatch(FakeChannel())
    app = NS(
        finder=NS(
            catalog={
                5: ["授权客户群", "客户群", 3, True, ["老板管理员"]],
                6: ["UV制作群", "工作群", 2, False, ["老板管理员"]],
            },
            fresh_channel_badge=lambda name: False,
        )
    )
    rows = [_make_row("老板管理员", "旧消息")]
    # Baseline frame does not emit
    assert not watch.observe_dynamic_room(app, {"group": 5}, {"proved25": True, "uncertain25": False, "items25": rows}, None)
    assert sent_calls == []
    # Appended staff @北极星 -> frame 1 buffers candidate, frame 2 confirms and emits once
    rows2 = [*rows, _make_row("老板管理员", "@北极星 查今日工单")]
    assert not watch.observe_dynamic_room(app, {"group": 5}, {"proved25": True, "uncertain25": False, "items25": rows2}, None)
    assert sent_calls == []
    assert watch.observe_dynamic_room(app, {"group": 5}, {"proved25": True, "uncertain25": False, "items25": rows2}, None)
    assert len(sent_calls) == 1
    assert sent_calls[0][1]["room"] == 5
    assert sent_calls[0][1]["group"] == "授权客户群"
    assert sent_calls[0][1]["revision"] == 3
    # UV work group is strictly ignored even if rows appear
    assert not watch.observe_dynamic_room(app, {"group": 6}, {"proved25": True, "uncertain25": False, "items25": rows2}, None)
    assert len(sent_calls) == 1


def test_desktop_channel_watch_bot_names_and_wecom_autocomplete():
    ChannelWatch, _ = _load_flow22_classes()
    assert "北极星" in ChannelWatch.DEFAULT_BOT_NAMES
    assert "北极星AI" in ChannelWatch.DEFAULT_BOT_NAMES

    for positive in (
        "@北极星 查一下库存",
        "＠北极星：查今日工单",
        "@北极星AI 查喜悦红库存",
        "＠北极星AI 查喜悦红库存",
        "@北极星AI(北极星AI) 查喜悦红库存",
        "@北极星AI（北极星AI） 查喜悦红库存",
        "＠北极星AI(北极星AI)：查喜悦红库存",
        "@北极星AI(北极星AI)\u2005SJ1047库存",
        "@北极星AI(北极星AI)查喜悦红库存",
        "麻烦 @北极星AI(北极星AI) 查一下库存",
        "@北极星ai(北极星ai) 查库存",
    ):
        assert ChannelWatch.matches_mention(positive, None), positive

    for negative in (
        "@张三 查库存",
        "「@北极星AI(北极星AI) 查库存」好的",
        "引用 @北极星AI 查库存",
        "转发 @北极星 查库存",
        "回复@北极星AI(北极星AI) 查库存",
        "> @北极星AI(北极星AI) 查库存",
    ):
        assert not ChannelWatch.matches_mention(negative, None), negative


def test_desktop_channel_watch_gap_recovery_and_security_boundaries():
    ChannelWatch, _ = _load_flow22_classes()
    sent_calls = []

    class FakeChannel:
        def __init__(self):
            self.schedule = {
                "read": time.monotonic(),
                "now": int(time.time()),
                "monitor": True,
                "globalStaff": ["老板管理员"],
                # Omit botNames to verify default ("北极星", "北极星AI")
                "channel38": {"enabled": True, "rooms": [1], "revision": 1},
            }

        def call(self, op, data):
            sent_calls.append((op, data))
            return {"ok": True, "accepted": True}

    class FakeStore:
        def __init__(self):
            self.staff = []
            self.data = {"groups": {"1": {"total": 20}}}

        def signature(self, g, row):
            return f"{row.message.direction}:{row.message.sender_name}:{row.message.text}"

        def tag(self, kind, g, total, sig):
            return hashlib.sha256(f"{kind}:{g}:{total}:{sig}".encode()).hexdigest()[:32]

    store = FakeStore()
    watch = ChannelWatch(FakeChannel())
    app = NS(
        finder=NS(fresh_channel_badge=lambda name: False),
        history=NS(stores=[store, FakeStore(), FakeStore()]),
        readers={1: NS(items=[_make_row("老板管理员", "@北极星AI(北极星AI) 启动基线旧消息")])},
    )
    out = {"visible": {"noDir": 0}}

    # Startup baseline MUST NEVER trigger on base, same, or even gap!
    assert not watch.observe_test_room(app, {"group": 1, "readState": "base", "fresh": 0}, out, None)
    assert not watch.observe_test_room(app, {"group": 1, "readState": "same", "fresh": 0}, out, None)
    assert not watch.observe_test_room(app, {"group": 1, "readState": "gap", "fresh": 0}, out, None)
    assert not watch.observe_test_room(app, {"group": 1, "readState": "same", "fresh": 0}, out, None)
    assert sent_calls == []

    # 1) New tail message arrives via readState="gap" -> enters 2-frame debounce candidate,
    #    does NOT emit on gap frames, then emits ONCE on the next stable frame.
    app.readers[1].items.append(_make_row("老板管理员", "@北极星AI(北极星AI) 查喜悦红库存"))
    assert not watch.observe_test_room(app, {"group": 1, "readState": "gap", "fresh": 0}, out, None)
    assert sent_calls == []
    assert 1 in watch.candidate
    # Second consecutive gap frame still waits for a stable frame
    assert not watch.observe_test_room(app, {"group": 1, "readState": "gap", "fresh": 0}, out, None)
    assert sent_calls == []
    # Stable frame after gap confirms candidate and emits once
    assert watch.observe_test_room(app, {"group": 1, "readState": "same", "fresh": 0}, out, None)
    assert len(sent_calls) == 1
    assert sent_calls[0][1]["text"] == "@北极星AI(北极星AI) 查喜悦红库存"
    # Subsequent idle frames do NOT re-emit (token in seen_tokens)
    assert not watch.observe_test_room(app, {"group": 1, "readState": "same", "fresh": 0}, out, None)
    assert len(sent_calls) == 1

    # 2) Same content with a different token (e.g. total incremented) within 60s -> strictly deduped!
    store.data["groups"]["1"]["total"] = 21
    assert not watch.observe_test_room(app, {"group": 1, "readState": "gap", "fresh": 0}, out, None)
    assert not watch.observe_test_room(app, {"group": 1, "readState": "same", "fresh": 0}, out, None)
    assert len(sent_calls) == 1

    # 3) Gap with hold=1 followed by 2 stable frames -> recovers cleanly on 2nd stable frame
    app.readers[1].items.append(_make_row("老板管理员", "@北极星AI 查UV工单"))
    assert not watch.observe_test_room(app, {"group": 1, "readState": "gap", "fresh": 0, "hold": 1}, out, None)
    assert 1 not in watch.candidate
    assert not watch.observe_test_room(app, {"group": 1, "readState": "same", "fresh": 0}, out, None)
    assert 1 in watch.candidate
    assert watch.observe_test_room(app, {"group": 1, "readState": "same", "fresh": 0}, out, None)
    assert len(sent_calls) == 2

    # 4) Security boundaries remain strictly enforced during and after gap!
    blocked_rows = [
        _make_row("", "@北极星AI 查库存", direction="OUTBOUND"),
        _make_row("外部客户", "@北极星AI(北极星AI) 查库存"),
        _make_row("老板管理员", "@北极星AI 查低分库存", score=0.87),
        _make_row("老板管理员", "@北极星AI 查非标签库存", source="layout", score=0.99),
        _make_row("老板管理员", "「@北极星AI(北极星AI) 查引用库存」好的"),
        _make_row("北极星AI(北极星AI)", "@北极星AI 查自触发"),
    ]
    for bad_row in blocked_rows:
        app.readers[1].items.append(bad_row)
        assert not watch.observe_test_room(app, {"group": 1, "readState": "gap", "fresh": 0}, out, None)
        assert not watch.observe_test_room(app, {"group": 1, "readState": "same", "fresh": 0}, out, None)
        assert not watch.observe_test_room(app, {"group": 1, "readState": "same", "fresh": 0}, out, None)
    assert len(sent_calls) == 2


def test_desktop_channel_watch_diag_jsonl_sanitized_and_anti_spam(tmp_path):
    ChannelWatch, _ = _load_flow22_classes()
    run_dir = tmp_path / "Lab19" / "run"
    mode = {"emit": "ok"}

    class FakeChannel:
        def __init__(self):
            self.folder = run_dir
            self.key = "SUPER_SECRET_GATEWAY_KEY_999"
            self.authorization = "Bearer SUPER_SECRET_BEARER_888"
            self.schedule = {
                "read": time.monotonic(),
                "now": 1700000100,
                "monitor": True,
                "globalStaff": ["老板管理员"],
                "channel38": {"enabled": True, "rooms": [1], "botNames": ["北极星", "北极星AI"], "revision": 1},
            }

        def call(self, op, data):
            if mode["emit"] == "os_error":
                raise OSError("Bearer SUPER_SECRET_BEARER_888 connection reset")
            if mode["emit"] == "http_error":
                return {}
            return {"ok": True, "accepted": True}

    class FakeStore:
        staff = []
        data = {"groups": {"1": {"total": 30}}}

        def signature(self, g, row):
            return f"{row.message.direction}:{row.message.sender_name}:{row.message.text}"

        def tag(self, kind, g, total, sig):
            return hashlib.sha256(f"{kind}:{g}:{total}:{sig}".encode()).hexdigest()[:32]

    watch = ChannelWatch(FakeChannel())
    app = NS(
        finder=NS(fresh_channel_badge=lambda name: False),
        history=NS(stores=[FakeStore(), FakeStore(), FakeStore()]),
        readers={1: NS(items=[_make_row("老板管理员", "@北极星 旧基线消息")])},
    )
    out = {"visible": {"noDir": 0}}

    # Baseline + repeated idle frames -> only 1 baseline log entry
    watch.observe_test_room(app, {"group": 1, "readState": "base", "fresh": 0}, out, None)
    for _ in range(5):
        watch.observe_test_room(app, {"group": 1, "readState": "same", "fresh": 0}, out, None)

    # Non-staff rejection + repeated idle frames -> only 1 not_staff log entry (no spam!)
    app.readers[1].items.append(_make_row("外部客户", "@北极星AI(北极星AI) 查库存_SECRET_BODY_1"))
    for _ in range(6):
        watch.observe_test_room(app, {"group": 1, "readState": "same", "fresh": 0}, out, None)

    # Gap -> stable emit success + repeated idle frames -> candidate + emit_ok=True + 1 duplicate_token
    app.readers[1].items.append(_make_row("老板管理员", "@北极星AI(北极星AI) 查库存_SECRET_BODY_2"))
    watch.observe_test_room(app, {"group": 1, "readState": "gap", "fresh": 0}, out, None)
    assert watch.observe_test_room(app, {"group": 1, "readState": "same", "fresh": 0}, out, None)
    for _ in range(5):
        watch.observe_test_room(app, {"group": 1, "readState": "same", "fresh": 0}, out, None)

    # Gap -> stable emit OSError -> emit_ok=False, reject_reason="os_error"
    mode["emit"] = "os_error"
    app.readers[1].items.append(_make_row("老板管理员", "@北极星 查工单_OS_ERR"))
    watch.observe_test_room(app, {"group": 1, "readState": "gap", "fresh": 0}, out, None)
    assert not watch.observe_test_room(app, {"group": 1, "readState": "same", "fresh": 0}, out, None)

    # Gap -> stable emit HTTP failure -> emit_ok=False, reject_reason="http_error"
    mode["emit"] = "http_error"
    app.readers[1].items.append(_make_row("老板管理员", "@北极星 查工单_HTTP_ERR"))
    watch.observe_test_room(app, {"group": 1, "readState": "gap", "fresh": 0}, out, None)
    assert not watch.observe_test_room(app, {"group": 1, "readState": "same", "fresh": 0}, out, None)

    log_file = run_dir / "channel38.jsonl"
    assert log_file.is_file()
    raw_text = log_file.read_text("utf-8")
    lines = [json.loads(line) for line in raw_text.splitlines() if line.strip()]

    # Verify anti-spam: exact transition count (baseline + not_staff + candidate + emit_ok + dup
    # + candidate + os_error + candidate + http_error = 9), NOT 25+ idle frames!
    assert len(lines) == 9

    required_fields = {
        "at",
        "g",
        "readState",
        "fresh",
        "tail_token",
        "direction",
        "sender",
        "score",
        "staff_hit",
        "mention_hit",
        "reject_reason",
        "emit_ok",
    }
    for entry in lines:
        assert required_fields.issubset(entry.keys())

    reasons = [e["reject_reason"] for e in lines]
    assert "baseline" in reasons
    assert "not_staff" in reasons
    assert "duplicate_token" in reasons
    assert "os_error" in reasons
    assert "http_error" in reasons
    assert any(e["emit_ok"] is True and e["reject_reason"] == "" for e in lines)
    assert any(e["emit_ok"] is False and e["reject_reason"] == "os_error" for e in lines)
    assert any(e["emit_ok"] is False and e["reject_reason"] == "http_error" for e in lines)

    # Strictly NO secrets, credentials, Authorization headers, or chat message body text leaked!
    for forbidden in (
        "SUPER_SECRET_GATEWAY_KEY_999",
        "SUPER_SECRET_BEARER_888",
        "Bearer",
        "Authorization",
        "X-SJ-Agent-Token",
        "SECRET_BODY_1",
        "SECRET_BODY_2",
        "查工单_OS_ERR",
        "查工单_HTTP_ERR",
    ):
        assert forbidden not in raw_text
