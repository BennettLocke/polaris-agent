"""Contract, C# PurchaseFormat.WorkReminder, and desktop flow22/scanner25 tests."""

import ast
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from desktop.lab22.contract22 import render, validate

ROOT = Path(__file__).resolve().parents[1]
FLOW_SOURCE = (ROOT / "desktop/lab22/flow22.py").read_text("utf8")


def sample_task(**wr_overrides):
    wr = {
        "slot": "night",
        "date": "2026-12-25",
        "group": "北极星测试群",
        "formal": False,
        "revision": 0,
        "is_test": False,
        "today_total": 18,
        "today_made": 11,
        "today_unmade": 7,
        "yesterday_unmade": 2,
        "older_unmade": 1,
        "items": [
            {"customer": "武夷某茶业", "goods": "半斤岩茶盒", "qty": 500, "tag": "局部UV+烫金"},
            {"customer": "正岩茶厂", "goods": "一斤礼盒", "qty": 200, "tag": "丝印·特白"},
        ],
        "truncated_total": 7,
    }
    wr.update(wr_overrides)
    room = 5 if wr["formal"] else 1
    task = {
        "id": "a" * 32,
        "kind": "工作提醒",
        "room": room,
        "ref": "2201",
        "items": [],
        "work_reminder": wr,
    }
    task["text"] = render(task)
    return task


def test_contract22_work_reminder_rendering_and_whitelist():
    # Night with items and fold line
    t_night = sample_task()
    assert validate(t_night)["text"].startswith("UV工单提醒·晚间 2026-12-25 待做7单\n1. 武夷某茶业 半斤岩茶盒 500套（局部UV+烫金）")
    assert t_night["text"].endswith("……等共 7 单，其余请看北极星网站")

    # Evening summary
    t_eve = sample_task(slot="evening", items=[], truncated_total=0)
    assert t_eve["text"] == "UV工单提醒·傍晚 2026-12-25\n今日共18单，已完成11单，待完成7单\n请安排进度，明细请看北极星网站"

    # Morning with older backlog and test flag on formal group
    t_morn = sample_task(
        slot="morning",
        formal=True,
        group="UV制作群",
        revision=2,
        is_test=True,
        yesterday_unmade=2,
        older_unmade=4,
        truncated_total=0,
    )
    lines = t_morn["text"].split("\n")
    assert lines[0] == "UV工单提醒·遗留 2026-12-25 昨日2单（试发）"
    assert lines[-1] == "另前日及更早积压 4 单"

    # Rejects free text / tampered text / injection / room 4 / over-limit
    with pytest.raises(ValueError):
        validate(t_night | {"text": t_night["text"] + "\n自由附言"})
    with pytest.raises(ValueError):
        render(t_night | {"room": 4})
    for bad in (
        {"items": [{"customer": "@所有人", "goods": "茶盒", "qty": 10, "tag": ""}]},
        {"items": [{"customer": "13800138000", "goods": "茶盒", "qty": 10, "tag": ""}]},
        {"items": [{"customer": "a\nb", "goods": "茶盒", "qty": 10, "tag": ""}]},
        {"items": [{"customer": "茶业", "goods": "https://x.cn", "qty": 10, "tag": ""}]},
        {"date": "2026/12/25"},
        {"slot": "noon"},
    ):
        with pytest.raises(ValueError):
            sample_task(**bad)


@pytest.mark.skipif(os.name != "nt", reason="Windows C# compiler required")
def test_csharp_purchase_format_work_reminder_whitelist(tmp_path):
    t_eve = sample_task(slot="evening", items=[], truncated_total=0)["text"]
    t_night = sample_task()["text"]
    t_morn = sample_task(
        slot="morning",
        formal=True,
        group="UV制作群",
        revision=2,
        is_test=True,
        yesterday_unmade=2,
        older_unmade=3,
        truncated_total=0,
    )["text"]
    t_zero = sample_task(slot="morning", yesterday_unmade=0, older_unmade=0, items=[], truncated_total=0)["text"]

    driver = tmp_path / "CheckReminderFormat.cs"
    driver.write_text(
        r'''
using System;
class CheckReminderFormat {
    static void Require(bool ok, string msg){ if(!ok) throw new Exception(msg); }
    public static void Main(string[] args){
        string eve = args[0], night = args[1], morn = args[2], zero = args[3];
        Require(PurchaseFormat.WorkReminder(eve, 1), "eve room 1");
        Require(PurchaseFormat.WorkReminder(night, 2), "night room 2");
        Require(PurchaseFormat.WorkReminder(morn, 5), "morn room 5");
        Require(PurchaseFormat.WorkReminder(zero, 1), "zero room 1");
        // Never allow internal room 4 or out-of-range room
        Require(!PurchaseFormat.WorkReminder(eve, 4), "room 4 blocked");
        Require(!PurchaseFormat.WorkReminder(eve, 0), "room 0 blocked");
        Require(!PurchaseFormat.WorkReminder(eve, 205), "room 205 blocked");
        // Reject free text, @mention, phone number, URL, >36 chars, >12 lines
        Require(!PurchaseFormat.WorkReminder("自由发送一条消息\n第二行", 1), "free text");
        Require(!PurchaseFormat.WorkReminder(night + "\n额外自由行", 1), "extra line");
        Require(!PurchaseFormat.WorkReminder(night.Replace("武夷某茶业", "@所有人"), 1), "mention");
        Require(!PurchaseFormat.WorkReminder(night.Replace("武夷某茶业", "13800138000"), 1), "phone");
        Require(!PurchaseFormat.WorkReminder(night.Replace("半斤岩茶盒", "http://a.cn"), 1), "url");
        Require(!PurchaseFormat.WorkReminder("UV工单提醒·傍晚 2026-12-25\n" + new string('盒', 37), 1), "line > 36");
        string many = "UV工单提醒·晚间 2026-12-25 待做15单";
        for(int i=1;i<=12;i++) many += "\n" + i + ". 茶盒 10套";
        Require(!PurchaseFormat.WorkReminder(many, 1), ">12 lines");
        Console.WriteLine("OK");
    }
}
''',
        encoding="utf-8",
    )
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    exe = tmp_path / "CheckReminderFormat.exe"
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
        [str(exe), t_eve, t_night, t_morn, t_zero],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    assert "OK" in res.stdout


def test_desktop_flow22_reminder37_and_editor36_and_scanner25():
    tree = ast.parse(FLOW_SOURCE)
    tree.body = [n for n in tree.body if getattr(n, "name", "") in ("PurchaseRooms", "actual_room")]
    scope = {"flow21": NS(KnowledgeRooms=object), "TARGETS": ("北极星测试群", "北极星测试群2", "北极星测试群3", "北极星通知中心")}
    exec(compile(tree, "flow22.py", "exec"), scope)
    rooms_cls = scope["PurchaseRooms"]

    app = object.__new__(rooms_cls)
    task = sample_task(formal=True, group="UV制作群", revision=2)
    app.outbox = Mock(editor36=True, reminder37=True)
    app.outbox.current.return_value = task
    app.finder = NS(
        sync=lambda: {"monitor": True},
        catalog={5: ["UV制作群", "工作群", 2, False, []]},
    )
    assert app.reminder_allowed(task)
    # Wrong mode (客户群) or duty=True is rejected!
    app.finder.catalog[5] = ["UV制作群", "客户群", 2, True, []]
    assert not app.reminder_allowed(task)
    app.finder.catalog[5] = ["UV制作群", "工作群", 2, False, []]

    # sample() allows work_reminder into editor36 path (not excluded like duty/room 4)
    app.read_sample = Mock(return_value=({"state": "pending", "group": 5}, None))
    app.sample(None, 5)
    assert app.editor_candidate is task

    # Paste/AutoReply source=8 wiring & scanner25 工作群 exemption
    paste = (ROOT / "desktop/lab22/PurchasePaste.cs").read_text("utf8")
    auto = (ROOT / "desktop/lab19/AutoReply.cs").read_text("utf8")
    scanner = (ROOT / "desktop/lab22/scanner25.py").read_text("utf8")
    assert "source==8?PurchaseFormat.WorkReminder(text,active):" in paste
    assert "if(v.source==8)return PurchaseFormat.WorkReminder(v.reply,v.group);" in auto
    assert "v.source==5||v.source==8" in auto
    assert '"工作群"' in scanner
