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
        "unmade_total": 3,
        "cycle_made": 1,
        "items": [
            {"customer": "武夷某茶业", "goods": "半斤岩茶盒", "qty": "500", "color": "红金"},
            {"customer": "正岩茶厂", "goods": "一斤礼盒", "qty": "10.25", "color": ""},
            {"customer": "示例客户", "goods": "礼盒", "qty": "10", "color": ""},
        ],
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


def test_ocr_template_gate():
    import re
    from desktop.lab22 import contract22 as c

    banned = re.compile(r"[\u2022\u25aa\u25e6\u25cf\u200b-\u200f\u2060\ufeff]")
    for name in ("desktop/lab22/contract22.py","desktop/lab22/PurchaseFormat.cs",
                 "website/reminder37.py"):
        source=(ROOT/name).read_text("utf8")
        decoded=re.sub(r"\\u([0-9a-fA-F]{4})",lambda m:chr(int(m[1],16)),source)
        assert not banned.search(decoded), name
    tasks=[sample_task(slot=slot,items=[] if slot=="evening" else sample_task()["work_reminder"]["items"])
           for slot in ("morning","evening","night")]
    tasks.append(dict(kind="进货",room=1,ref="2201",format="简短",items=[c.SAMPLES[0]],
                      receipt=dict(title="礼盒",color="红",warehouse="一仓",vendor="厂家",
                                   pack=0,template=c.DEFAULT_TEMPLATE,note="",arrival="")))
    for result in c.QIANNIU_TEXT:
        tasks.append(dict(room=4,kind="内部通知",qianniu=dict(eventId="a"*64,result=result)))
    for task in tasks:
        task.update(id="a"*32,text=render(task))
        assert not banned.search(validate(task)["text"])
        with pytest.raises(ValueError):
            validate(dict(task,text=task["text"]+"错"))
    for state,code in [("busy","busy"),("failed","draft_ocr_mismatch")]:
        summary=c.watchdog_summary(state,code)
        assert not banned.search(summary)
        assert summary==("发送连续失败，请复核" if state=="failed" else "客户端持续停滞，请复核")


def test_contract22_work_reminder_rendering_and_whitelist():
    t_night = sample_task()
    assert validate(t_night)["text"] == """【UV工单提醒 · 晚间清单】2026-12-25
当前累计待制作共 3 单，以下为前 15 条未完成明细：
1. 武夷某茶业｜半斤岩茶盒（红金）×500套
2. 正岩茶厂｜一斤礼盒×10.25套
3. 示例客户｜礼盒×10套

如有已完成制作的订单，记得及时去「肆计包装」小程序更新状态，感谢配合！"""
    eve = sample_task(slot="evening", items=[], unmade_total=4, cycle_made=0)
    assert validate(eve)["text"] == """【UV工单提醒 · 傍晚】2026-12-25
当前累计未完成共 4 单（今日已完成 0 单）。
1. 如有礼盒还未配送过去，请及时联系我们跟进；
2. 如有已做好的订单，麻烦及时在「肆计包装」小程序更新完成状态，辛苦啦！"""
    morn = sample_task(slot="morning", items=t_night["work_reminder"]["items"][2:], unmade_total=1, cycle_made=3)
    assert validate(morn)["text"] == """【UV工单提醒 · 晨间排产】2026-12-25
早上好！上一轮共已完成 3 单，当前累计还有 1 单未制作，前 15 条待制作明细：
1. 示例客户｜礼盒×10套

请核对一下之前未送过去的礼盒是否已配送到位，如有送到请及时安排制作；
做好后麻烦及时在「肆计包装」小程序更新完成状态！"""
    for slot in ("night", "morning"):
        zero = sample_task(slot=slot, items=[], unmade_total=0)["text"]
        assert "当前暂无待制作" in zero and "明细" not in zero and "其余" not in zero
        for text in (zero, eve["text"], morn["text"], t_night["text"]):
            assert "「肆计包装」小程序" in text
            assert not any(bad in text for bad in ("北极星", "已配送〕", "待配送", "（）", "〔"))

    # Rejects free text / tampered text / injection / room 4 / over-limit
    with pytest.raises(ValueError):
        validate(t_night | {"text": t_night["text"] + "\n自由附言"})
    with pytest.raises(ValueError):
        render(t_night | {"room": 4})
    for bad in (
        {"items": [{"customer": "@所有人", "goods": "茶盒", "qty": "10", "color": ""}]},
        {"items": [{"customer": "13800138000", "goods": "茶盒", "qty": "10", "color": ""}]},
        {"items": [{"customer": "a\nb", "goods": "茶盒", "qty": "10", "color": ""}]},
        {"items": [{"customer": "茶业", "goods": "https://x.cn", "qty": "10", "color": ""}]},
        {"date": "2026/12/25"},
        {"slot": "noon"},
    ):
        with pytest.raises(ValueError):
            sample_task(**bad)


@pytest.mark.skipif(os.name != "nt", reason="Windows C# compiler required")
def test_csharp_purchase_format_work_reminder_whitelist(tmp_path):
    t_eve = sample_task(slot="evening", items=[])["text"]
    t_night = sample_task()["text"]
    t_morn = sample_task(
        slot="morning",
        formal=True,
        group="UV制作群",
        revision=2,
        is_test=True,
        items=[{"customer": "茶" * 12, "goods": "盒" * 16, "color": "红" * 12, "qty": "999999.123456"}]
        * 15,
        unmade_total=19,
    )["text"]
    assert len(t_morn) > 600 and "其余 4 单" in t_morn
    t_zero = sample_task(slot="morning", unmade_total=0, items=[])["text"]

    bag_items = [dict(customer="示例茶庄", color="墨绿", qty="120个"),
                 dict(customer="山水茶行", color="", qty="60只")]
    bag_texts = [
        sample_task(bag_silkscreen=True, slot=slot, items=items, unmade_total=total, is_test=True)["text"]
        for slot, items, total in (("evening", [], 2), ("night", bag_items, 2),
                                   ("morning", (bag_items * 8)[:15], 18), ("night", [], 0))
    ]
    from desktop.lab22.contract22 import PRINT_WARNINGS, print_text

    print_texts = []
    for state in ("complete", "visible", *PRINT_WARNINGS):
        snapshot = {"state": state, "captured_at": 1798516800000, "page": 0, "count": 0, "rows": []}
        if state in ("complete", "visible"):
            snapshot.update(page=1, count=1, rows=[
                {"code": "B001", "sku": "喜悦 半斤-卡其色", "qty": 1, "printing": "unprinted"}
            ])
        print_texts.append(print_text({"qianniu_print": snapshot, "updated": "2026-12-29 12:00",
                                       "is_test": True, "note": "辛苦啦！"}))
    long_rows = [
        {"code": f"B{i:03}", "sku": "茶" * 80, "qty": 999, "printing": "unprinted"}
        for i in range(1,16)
    ]
    for sku in ("纯色泡袋 170mm × 2", "【茶礼】[双罐]（红色）·50%+1", "坑涧肉桂-SJ00900;100个;55MM×150MM"):
        snapshot = {"state":"visible","captured_at":1798516800000,"page":1,"count":15,
                    "rows":[dict(long_rows[0],sku=sku),*long_rows[1:]]}
        text = print_text({"qianniu_print":snapshot,"updated":"2026-12-29 12:00",
                           "is_test":True,"note":"茶"*24})
        assert len(text)>1200
        print_texts.append(text)
    for state, count in (("complete", 2), ("visible", 20)):
        snapshot = dict(state=state, captured_at=1798516800000, page=1, count=count,
                        rows=[dict(long_rows[0], sku="岩茶泡袋 金色 55MM×150MM"),
                              dict(long_rows[1], sku="双罐礼盒 300×195×73")])
        print_texts.append(print_text(dict(qianniu_print=snapshot, updated="2026-12-29 12:00",
                                           is_test=True, note="")))
    assert all(len(body) <= 1800 for body in print_texts)
    driver = tmp_path / "CheckReminderFormat.cs"
    driver.write_text(
        r'''
using System;
class CheckReminderFormat {
    static void Require(bool ok, string msg){ if(!ok) throw new Exception(msg); }
    public static void Main(string[] args){
        foreach(string separator in new[]{"-", "—", "－", "_", " "})
            Require(PurchaseFormat.Duty("值班待跟进，远山印务"+separator+"星桥群有新消息，测试0123",4),"group separator");
        Require(!PurchaseFormat.Duty("值班待跟进，远山印务@星桥群有新消息，测试0123",4),"group mention");
        string eve = args[0], night = args[1], morn = args[2], zero = args[3];
        for(int i=8;i<args.Length;i++) Require(PurchaseFormat.WorkReminder(args[i],1),"print "+i);
        Require(!PurchaseFormat.WorkReminder(args[9].Replace("，分页总数待核对"," / 共 35 笔（未自动翻页）"),1),"legacy header");
        Require(!PurchaseFormat.WorkReminder(args[8].Replace("1 笔","2 笔"),1),"print count");
        Require(!PurchaseFormat.WorkReminder(args[9].Replace("B001","B002"),1),"print alias");
        foreach(string bad in new[]{"礼盒13812345678","泡袋138-1234-5678","礼盒1234567890123456789",
                                     "茶叶11010519991212345X","买家地址","礼盒\n任意内容","茶叶@所有人",new string('茶',81)})
            Require(!PurchaseFormat.WorkReminder(args[8].Replace("喜悦 半斤-卡其色",bad),1),"private spec");
        Require(!PurchaseFormat.WorkReminder(args[9].Replace("× 1","× 0"),1),"zero quantity");
        Require(!PurchaseFormat.WorkReminder(args[9].Replace("快递单未打","任意后缀"),1),"status");
        for(int i=4;i<8;i++) Require(PurchaseFormat.WorkReminder(args[i],1),"bag "+i);
        Require(!PurchaseFormat.WorkReminder(args[5].Replace("120个","120"),1),"missing unit");
        Require(!PurchaseFormat.WorkReminder(args[5].Replace("墨绿","@所有人"),1),"bag injection");
        Require(!PurchaseFormat.WorkReminder(args[5].Replace("茶庄","茶庄｜礼盒"),1),"bag goods");
        Require(!PurchaseFormat.WorkReminder(args[6].Replace("其余 3 单","其余 4 单"),1),"bag count");
        Require(!PurchaseFormat.WorkReminder(args[5],4),"bag room");
        Require(PurchaseFormat.WorkReminder(eve, 1), "eve room 1");
        Require(PurchaseFormat.WorkReminder(night, 2), "night room 2");
        Require(PurchaseFormat.WorkReminder(morn, 5), "morn room 5");
        Require(PurchaseFormat.WorkReminder(zero, 1), "zero room 1");
        // Never allow internal room 4 or out-of-range room
        Require(!PurchaseFormat.WorkReminder(eve, 4), "room 4 blocked");
        Require(!PurchaseFormat.WorkReminder(eve, 0), "room 0 blocked");
        Require(!PurchaseFormat.WorkReminder(eve, 205), "room 205 blocked");
        // Reject free text, @mention, phone number, URL, wrong count, wrong sequence
        Require(!PurchaseFormat.WorkReminder("自由发送一条消息\n第二行", 1), "free text");
        Require(!PurchaseFormat.WorkReminder(night + "\n额外自由行", 1), "extra line");
        Require(!PurchaseFormat.WorkReminder(night.Replace("武夷某茶业", "@所有人"), 1), "mention");
        Require(!PurchaseFormat.WorkReminder(night.Replace("武夷某茶业", "13800138000"), 1), "phone");
        Require(!PurchaseFormat.WorkReminder(night.Replace("半斤岩茶盒", "http://a.cn"), 1), "url");
        Require(!PurchaseFormat.WorkReminder("UV工单提醒·傍晚 2026-12-25\n" + new string('盒', 37), 1), "line > 36");
        Require(!PurchaseFormat.WorkReminder(morn.Replace("其余 4 单","其余 3 单"), 1), "wrong count");
        Require(!PurchaseFormat.WorkReminder(morn.Replace("15. ","16. "), 1), "wrong sequence");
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
        [str(exe), t_eve, t_night, t_morn, t_zero, *bag_texts, *print_texts],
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
    app.outbox = Mock(editor36=True, reminderCycle=True)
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

    # A pending reminder retains its same-room candidate.
    app.read_sample = Mock(return_value=({"state": "pending", "group": 5}, None))
    app.sample(None, 5)
    assert app.editor_candidate is task

    # Paste/AutoReply source=8 wiring & scanner25 工作群 exemption
    paste = (ROOT / "desktop/lab22/PurchasePaste.cs").read_text("utf8")
    auto = (ROOT / "desktop/lab19/AutoReply.cs").read_text("utf8")
    scanner = (ROOT / "desktop/lab22/scanner25.py").read_text("utf8")
    assert "source==8?PurchaseFormat.WorkReminder(text,active):" in paste
    assert "if(v.source==8)return PurchaseFormat.WorkReminder(v.reply,v.group);" in auto
    assert "await IsolateDelivery(v,delivery,editor,draft,cause)" in auto
    assert '"工作群"' in scanner


def test_bag_structured_whitelist_and_client_poll(tmp_path):
    from io import BytesIO
    import json
    import threading
    import time

    item = dict(customer="示例茶庄", color="墨绿", qty="120个")
    for malformed in (dict(item, goods="礼盒"), dict(item, qty="120"),
                      dict(item, qty="120个\n自由文本"), dict(item, color="@所有人")):
        with pytest.raises(ValueError):
            sample_task(bag_silkscreen=True, items=[malformed])
    with pytest.raises(ValueError):
        sample_task(bag_silkscreen=1, items=[])

    tree = ast.parse(FLOW_SOURCE)
    tree.body = [n for n in tree.body if getattr(n, "name", "") == "Outbox"]
    scope = dict(json=json, time=time)
    exec(compile(tree, "flow22.py", "exec"), scope)
    outbox = object.__new__(scope["Outbox"])
    outbox.folder, outbox.lock = tmp_path, threading.Lock()
    outbox.watch_enabled = False
    outbox.reminderCycle = True
    outbox.proc = NS(stdin=BytesIO(), stdout=BytesIO(b'{"bagSilkscreenReminder":true,"qianniuPrintReminder":true}\n{}\n'))
    reply = outbox.call("poll")
    outbox.bagSilkscreenReminder = reply["bagSilkscreenReminder"]
    outbox.qianniuPrintReminder = reply["qianniuPrintReminder"]
    outbox.call("poll")
    first, second = map(json.loads, outbox.proc.stdin.getvalue().splitlines())
    assert "bagSilkscreenReminder" not in first and first["reminderCycle"]
    assert second["bagSilkscreenReminder"] and second["reminderCycle"]
    assert "qianniuPrintReminder" not in first and second["qianniuPrintReminder"]
