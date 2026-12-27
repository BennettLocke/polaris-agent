"""No real desktop or remote host is required for these checks."""

import runpy
from pathlib import Path
from types import SimpleNamespace

import pytest

from desktop.diagnostics import lab19
from desktop.lab19.policy_source import policy


def test_server_contract_used_by_worker(tmp_path):
    module = tmp_path / "policy19.py"
    module.write_bytes(policy())
    rules = SimpleNamespace(**runpy.run_path(str(module)))
    assert len(rules.QUANTITY) == 3
    for stock, variants in rules.QUANTITY.items():
        for variant in variants:
            assert rules.safe(variant, stock, "stock")
            assert not rules.safe(variant + "@客户", stock, "stock")
            assert not rules.safe(variant, "short" if stock != "short" else "enough", "stock")


@pytest.mark.parametrize("op", ["send", "type", "arm", "enter", "select", "draft", "retry"])
def test_remote_cannot_supply_a_recipient_or_text(op):
    with pytest.raises(ValueError):
        lab19.call(op)


def test_no_click_counted_as_receipt_or_cross_group_credit(tmp_path, monkeypatch):
    monkeypatch.setattr(lab19, "OUT", tmp_path)

    def e(group, action, token="a"):
        return {"action": action, "at": "2026-12-21T10:00:04+08:00", "g": group, "id": token}

    data = {
        "health": {"phase": "running", "armed": True, "worker": 1},
        "progress": {"pid": 1},
        "age": 2,
        "groups": {},
        "delivery": [
            e(1, "reserved"),
            e(1, "submit"),
            e(2, "submit"),
            e(2, "uncertain"),
            e(1, "confirmed"),
            e(1, "confirmed"),
            e(3, "draft-stop"),
            e(7, "confirmed"),
        ],
    }
    events = lab19.summarize(data["delivery"])
    assert len(events) == 3 and sum(e["action"] == "confirmed" for e in events) == 1
    lab19.save(data)
    report = (tmp_path / "report.html").read_text("utf8")
    assert all(x in report for x in ("一群 1 条", "二群 0 条", "三群 0 条", "回执待核", "草稿停发"))
    assert "只生成建议，不发送" not in report


def test_fixed_desktop_path_uses_guarded_hotkey_after_draft():
    root = Path(__file__).resolve().parents[1] / "desktop"
    worker = (root / "lab19/AutoReply.cs").read_text("utf8")
    assert all(
        k not in worker for k in ("Clipboard", "VK_RETURN", "SendKeys", "keybd_event")
    )
    assert (
        worker.index("ledger.Take(active")
        < worker.index("foreach(char c")
        < worker.index("await Inspect(v,'D')")
        < worker.index("uint sent=SendInput(")
    )
    assert "FileMode.CreateNew" in worker and "editor==FocusedControl()" in worker
    assert "check.ticket==v.ticket" in worker


def test_scrolled_draft_accepts_two_readable_lines_but_requires_full_receipt():
    import ast
    import numpy as np

    source = (Path(__file__).resolve().parents[1] / "desktop/lab19/flow19.py").read_text("utf8")
    tree = ast.parse(source)
    tree.body = [n for n in tree.body if getattr(n, "name", "") in ("draft_matches", "exact_lines")]
    scope = dict(np=np, Box=lambda *args: args, w=SimpleNamespace(clean=lambda s: "".join(s.split())),
                 receipt_band=lambda reader, px, crop, diag: reader.get(crop(1)[1]))
    exec(compile(tree, "flow19.py", "exec"), scope)
    entry = SimpleNamespace(width=460, left=0, top=0, bottom=104, crop=lambda px: px)
    px = np.full((104, 460, 3), 255, dtype=np.uint8)
    lines = ["UV 提醒", "客户", "单号", "工艺", "数量", "交期"]
    reader = {}
    for i, line in enumerate(lines[1:]):
        y = 5 + i * 20
        px[y:y+14, 4:38] = 0
        reader[y-3] = line
    text = "\n".join(lines)
    assert "send_button" not in source and "draft_button" not in source
    assert scope["draft_matches"](reader, px, entry, text)
    assert not scope["exact_lines"](reader, px, entry, text)
    assert scope["draft_matches"](reader, px, entry, text.replace("交期", "其他"))
    px[:2, 4:19] = 0
    assert scope["draft_matches"](reader, px, entry, text)
    px[:65] = 255
    assert scope["draft_matches"](reader, px, entry, text)
    px[:85] = 255
    assert not scope["draft_matches"](reader, px, entry, text)


def test_hotkey_submission_boundary_and_receipt_guards():
    root = Path(__file__).resolve().parents[1] / "desktop"
    worker = (root / "lab19/AutoReply.cs").read_text("utf8")
    assert 'Environment.GetEnvironmentVariable("POLARIS_WECOM_SEND_HOTKEY")' in worker
    assert 'Require(ImeIdle(bytes),"ime_composing")' in worker and "ImmReleaseContext" in worker
    assert worker.index("PauseIme(editor,ref restoreIme)") < worker.index("await PasteNotice(")
    assert "ImeCommand(restoreIme,6,1,out ignored)" in worker
    assert 'action,cause,reason,submitted,cleared' in worker
    assert worker.index("await Inspect(v,'D')") < worker.index("await Call('G'") < worker.index("delivery.Arm()")
    assert worker.index("delivery.Arm()") < worker.rindex("EditorReady(editor)") < worker.index("uint sent=SendInput(")
    assert worker.index("delivery.Record(sent") < worker.index("await Call('V'") < worker.index("delivery.Confirm()")
    assert 'if(!submitted&&typed)await ReportFault(cleared?5:6)' in worker
    assert 'if(submitted)throw new OperationCanceledException()' in worker
    assert 'File.Exists(Service28.Pending)' in (root / "lab18/Worker.cs").read_text("utf8")
    assert '!Retry(++faults,File.Exists(Pending))' in (root / "app/Service.cs").read_text("utf8")


def test_obscured_button_and_unchanged_old_bubble_never_confirm():
    import ast
    import time
    import numpy as np
    from unittest.mock import Mock

    source = (Path(__file__).resolve().parents[1] / "desktop/lab19/flow19.py").read_text("utf8")
    tree = ast.parse(source)
    tree.body = [n for n in tree.body if getattr(n, "name", "") in ("outgoing_mask", "ReplyRooms", "FrameOCR")]
    entry = SimpleNamespace(width=470, top=0, bottom=110)
    geo = SimpleNamespace(title=1, chat=SimpleNamespace(crop=lambda px: px[:100]))
    read = Mock(return_value=([], False, False, {}))
    scope = dict(Live=object, time=time, np=np, w=SimpleNamespace(read_chat=read, detect_scroll_thumb=lambda *_: None),
                 composer=Mock(side_effect=[(s, entry, None) for s in ("draft", "empty", "empty")]),
                 draft_matches=lambda *args: True, card_echo=lambda *args, **kwargs: True)
    exec(compile(tree, "flow19.py", "exec"), scope)
    rooms = object.__new__(scope["ReplyRooms"])
    rooms.ocr = None
    rooms.incoming, rooms.receipts = {}, {}
    rooms.guard = lambda *_: geo
    rooms.offer = (2, "ticket", "one\ntwo", time.monotonic())
    frame = SimpleNamespace(pixels=np.zeros((300, 500, 3), dtype=np.uint8), physical=lambda b: b)
    frame.pixels[-57:, -113:] = 110
    result = rooms.action(frame, 2, "D")
    assert result["state"] == "ready" and result["guard"] is entry and "x" not in result
    assert rooms.action(frame, 2, "V")["state"] == "missing"
    read.assert_not_called()
    frame.pixels[:20, :20] = (255, 221, 164)
    assert rooms.action(frame, 2, "V")["state"] == "received"
    assert rooms.offer is None

class ReceiptBox:
    def __init__(self, left, top, right, bottom):
        self.left, self.top, self.right, self.bottom = left, top, right, bottom
        self.width, self.height = right-left, bottom-top

    def crop(self, px):
        return px[self.top:self.bottom, self.left:self.right]


@pytest.fixture
def uv():
    import ast
    import numpy as np
    import unicodedata
    from unittest.mock import Mock

    source = (Path(__file__).resolve().parents[1] / "desktop/lab19/flow19.py").read_text("utf8")
    tree = ast.parse(source)
    tree.body = [n for n in tree.body if getattr(n, "name", "") in (
        "outgoing_mask", "ReplyRooms", "FrameOCR", "receipt_band", "draft_matches", "exact_lines", "card_echo", "old_bubble")]
    geo = SimpleNamespace(title=1, chat=ReceiptBox(10, 10, 510, 310))
    entry = ReceiptBox(10, 350, 500, 480)
    clock = Mock(return_value=100.)
    watch = SimpleNamespace(clean=lambda s: "".join(unicodedata.normalize("NFKC", s).split()),
                            detect_scroll_thumb=Mock(return_value=None), read_chat=Mock())
    composer = Mock(return_value=("empty", entry, None))
    scope = dict(Live=object, time=SimpleNamespace(monotonic=clock), np=np, w=watch,
                 Box=ReceiptBox, composer=composer)
    exec(compile(tree, "flow19.py", "exec"), scope)
    app = object.__new__(scope["ReplyRooms"])
    app.guard = lambda *_: geo
    app.receipts, app.incoming = {}, {}
    lines = ["UV 提醒", "客户甲乙丙丁", "订单123456", "局部光油工艺", "数量3000", "交期周五"]
    app.offer = (1, "ticket", "\n".join(lines), 76.)
    px = np.full((500, 520, 3), 255, dtype=np.uint8)
    frame = SimpleNamespace(pixels=px, physical=lambda b: b)
    app.before_notice = ("ticket", scope["outgoing_mask"](px, geo.chat))
    parts = ["ＵＶ提醒", "客户甲乙", "丙丁", lines[2], "局部光油", "工艺", *lines[4:]]
    app.ocr = Mock()

    def paint(score=.99):
        px[40:40+23*len(parts)+8, 320:495] = (255, 221, 175)
        for i, part in enumerate(parts):
            y = 48 + i*23
            px[y:y+14, 330:330+12*len(part)] = 0
        def read(image, box, **kwargs):
            i = (box.top-45)//23 if image is px else 0
            return [SimpleNamespace(text=parts[i], score=score)]
        app.ocr.read.side_effect = read

    return SimpleNamespace(app=app, frame=frame, parts=parts, paint=paint, px=px, watch=watch,
                           clock=clock, composer=composer, entry=entry, scope=scope,
                           verify=lambda: app.action(frame, 1, "V"))


@pytest.mark.parametrize("fault", ["", "missing", "wrong", "clipped"])
@pytest.mark.parametrize("bag", [False, True])
def test_uv_15_detail_draft_and_receipt(uv, fault, bag):
    import numpy as np

    from desktop.lab22.contract22 import ROOMS, render

    item = {"customer": "示例客户", "goods": "春季礼盒", "color": "红金", "qty": "10.25"}
    reminder = {
        "group": ROOMS[0],
        "formal": False,
        "revision": 0,
        "is_test": False,
        "slot": "morning",
        "date": "2026-12-25",
        "unmade_total": 18,
        "cycle_made": 3,
        "items": [item] * 15,
    }
    if bag:
        reminder["bag_silkscreen"] = True
        reminder["items"] = [dict(customer="示例客户", color="红金", qty="120个")] * 15
    text = render(
        {"kind": "工作提醒", "room": 1, "ref": "2201", "items": [], "work_reminder": reminder}
    )
    assert len(text.splitlines()) == 21
    uv.app.offer = (1, "ticket", text, 76.0)
    parts = [line[i : i + 22] for line in text.splitlines() for i in range(0, len(line), 22)]
    if fault == "missing":
        del parts[5]
    if fault == "wrong":
        parts[-1] += "错"
    px = np.full((1400, 650, 3), 255, dtype=np.uint8)
    geo = SimpleNamespace(title=1, chat=ReceiptBox(0, 0, 650, 1200))
    uv.app.guard = lambda *_: geo
    uv.app.before_notice = ("ticket", uv.scope["outgoing_mask"](px, geo.chat))
    px[40 : 40 + 23 * len(parts) + 8, 280:635] = (255, 221, 175)
    for i, part in enumerate(parts):
        y = 48 + i * 23
        px[y : y + 14, 290 : 290 + 12 * len(part)] = 0

    def read(image, box, **kwargs):
        return [SimpleNamespace(text=parts[(box.top - 45) // 23], score=0.99)]

    uv.app.ocr.read.side_effect = read
    draft = ReceiptBox(280, 40, 635, 40 + 23 * len(parts) + 8)
    exact = uv.scope["exact_lines"]
    editor = px.copy()
    editor[editor[:, :, 0] == 255] = 255
    assert exact(uv.app.ocr, editor, draft, text, draft=True)
    if not fault:
        suffix = ReceiptBox(280, 40 + 23 * (len(parts) - 5), 635, draft.bottom)
        assert exact(uv.app.ocr, editor, suffix, text, draft=True)
    if fault == "clipped":
        px[:100] = 255
    uv.frame.pixels = px
    assert (uv.verify()["state"] == "received") == (not fault)

@pytest.mark.parametrize("fault", ["","wrong","vertical","weak","extra"])
def test_uv_split_spans_at_right_edge(uv, fault):
    from test_desktop_reminder37 import sample_task
    text=sample_task(slot="evening",items=[])["text"]
    parts=[line[i:i+16] for line in text.splitlines() for i in range(0,len(line),16)]
    box=ReceiptBox(0,0,200,len(parts)*23+8)
    for i,part in enumerate(parts):
        uv.px[7+i*23:21+i*23,7:7+12*len(part)]=0
    def read(image,crop,**kw):
        part=parts[(crop.top-4)//23]
        if len(part)<16:
            return [SimpleNamespace(text=part,score=.99)]
        return [SimpleNamespace(text=part[8:]+("错" if fault=="extra" else ""),
                                box=ReceiptBox(101,20 if fault=="vertical" else 2,199,17),
                                score=.91 if fault=="weak" else .99),
                SimpleNamespace(text=part[:7]+("错" if fault=="wrong" else part[7]),
                                box=ReceiptBox(-30,1,100,16),score=.99)]
    uv.app.ocr.read.side_effect=read
    assert uv.scope["exact_lines"](uv.app.ocr,uv.px,box,text,draft=True)


@pytest.mark.parametrize("bands", [7, 8])
def test_uv_wrapped_receipt(uv, bands):
    if bands == 7:
        uv.parts[4:6] = ["局部光油工艺"]
    uv.paint()
    assert uv.verify()["state"] == "received"
    assert uv.app.ocr.read.call_count == bands
    uv.watch.read_chat.assert_not_called()


@pytest.mark.parametrize("fault", ["missing_char", "wrong", "missing_line", "order", "extra", "boundary"])
def test_uv_strict_mismatch(uv, fault):
    if fault == "missing_char":
        uv.parts[-1] = "交期周"
    elif fault == "wrong":
        uv.parts[2] = "丙戊"
    elif fault == "missing_line":
        del uv.parts[3]
    elif fault == "order":
        uv.parts[1:3] = uv.parts[1:3][::-1]
    elif fault == "extra":
        uv.parts.append("额外")
    else:
        uv.parts[2:4] = ["丙丁订单", "123456"]
    uv.paint()
    assert uv.verify() == dict(state="missing", vCode="wrap_mismatch")
    assert not uv.app.receipts


def test_uv_local_guards_and_clock(uv):
    uv.paint()
    uv.app.verification = (("ticket", 76.), 99.)
    uv.clock.return_value = 104.
    uv.composer.return_value = ("draft", uv.entry, None)
    assert uv.verify()["vCode"] == "editor_non_empty"
    uv.composer.return_value = ("empty", uv.entry, None)
    uv.watch.detect_scroll_thumb.return_value = SimpleNamespace(bottom=250)
    assert uv.verify()["vCode"] == "not_at_bottom"
    uv.watch.detect_scroll_thumb.return_value = None
    uv.px[60:63, 300:303] = (0, 0, 255)
    assert uv.verify() == dict(state="failed", vCode="red_alert")
    uv.px[60:63, 300:303] = 255
    uv.app.before_notice = ("ticket", uv.scope["outgoing_mask"](uv.px, uv.app.guard().chat))
    uv.px[20:35, 20:50] = (255, 221, 175)
    assert uv.verify()["vCode"] == "old_bubble"
    uv.app.ocr.read.assert_not_called()
    uv.clock.return_value = 125.
    assert uv.verify()["state"] == "expired"


@pytest.mark.parametrize("fault", ["", "wrong_ticket", "changed", "scroll", "ocr", "empty"])
def test_send_input_recovery_requires_positive_draft_proof(uv, fault):
    uv.composer.return_value = ("empty" if fault == "empty" else "draft", uv.entry, None)
    uv.scope["draft_matches"] = lambda *args: fault != "ocr"
    baseline = uv.app.before_notice
    if fault == "wrong_ticket":
        uv.app.before_notice = ("other", baseline[1])
    if fault == "changed":
        uv.paint()
    if fault == "scroll":
        uv.watch.detect_scroll_thumb.return_value = SimpleNamespace(bottom=250)
    result = uv.app.action(uv.frame, 1, "Y")
    assert (result["state"] == "retained") == (fault == "")
    assert uv.app.before_notice[1] is baseline[1]
    assert not uv.app.receipts
    if not fault:
        assert result["ticket"] == "ticket" and result["group"] == 1
        assert uv.verify()["state"] == "busy"
        uv.composer.return_value = ("empty", uv.entry, None)
        uv.paint()
        assert uv.verify()["state"] == "received"


def test_recovery_readback_accepts_new_bubble_only_once(uv):
    uv.paint()
    result = uv.app.action(uv.frame, 1, "Y")
    assert result["state"] == "received" and result["ticket"] == "ticket"
    assert uv.app.action(uv.frame, 1, "Y")["state"] == "expired"


def test_uv_low_confidence_and_frame_cache(uv):
    uv.paint(.91)
    assert uv.verify()["vCode"] == "ocr_low"
    uv.app.ocr.read.reset_mock()
    reader = uv.scope["FrameOCR"](uv.app.ocr, uv.px)
    box = ReceiptBox(330, 45, 420, 65)
    for _ in range(2):
        reader.read(uv.px, box)
    reader.read(uv.px, box, single_line=True)
    reader.read(uv.px.copy(), box)
    assert uv.app.ocr.read.call_count == 3


def test_verification_audit_and_uncertain_stop():
    root = Path(__file__).resolve().parents[1] / "desktop"
    worker = (root / "lab19/AutoReply.cs").read_text("utf8")
    log = worker.split('action="verify"', 1)[1].split("});", 1)[0]
    assert "delivery.LogVerification(v.group,v.source,i+1,timer.ElapsedMilliseconds,code)" in worker
    assert "reason=code,submitted=Submitted" in log
    assert "reply" not in log and "ticket" not in log
    assert 'VerificationCode("private","secret")!="reader_error"' in worker
    assert "if(Submitted)return false;" in worker and "File.Exists(file)!=submitted" in worker
    assert worker.count("delivery.Confirm()") == 1
    assert 'if(submitted)throw new OperationCanceledException()' in worker


def test_old_card_scrolled_by_inbound_message_is_not_new(uv):
    uv.paint()
    uv.app.before_notice = ("ticket", uv.scope["outgoing_mask"](uv.px, uv.app.guard().chat))
    uv.px[20:220] = uv.px[40:240].copy()
    uv.px[220:240] = 255
    assert uv.verify()["vCode"] == "old_bubble"
    uv.app.ocr.read.assert_not_called()

@pytest.mark.parametrize("case", [
    "rollover", "overlap", "unchanged", "under_limit", "wrong", "red", "old", "scroll",
    "narrow", "narrow_red", "narrow_wrong", "not_outbound",
])
def test_center_four_identical_cards(uv, case):
    """Three cards fill the viewport. The first leaves and a new last one enters."""
    import numpy as np

    chat = uv.app.guard().chat
    lines = ["通知中心", "任务已完成", "请核对", "编号123"]
    uv.app.offer = (4, "ticket", "\n".join(lines), 76.)
    width = 90 if case.startswith("narrow") or case == "not_outbound" else 175
    left = 495-width

    def draw(tops):
        uv.px[:] = 255
        for top in tops:
            uv.px[top:top+88, left:495] = (255, 221, 175)
            for i in range(4):
                y = top+7+i*20
                uv.px[y:y+13, left+8:left+64] = 0

    draw([14, 114, 214])
    prior = uv.scope["outgoing_mask"](uv.px, chat)
    uv.app.before_notice = ("ticket", prior)
    # The old second and third cards move up by 102 px. The new bottom
    # card occupies exactly the old bottom slot, with zero local additions.
    top = 214
    if case == "scroll":
        draw([12, 112, 212])
    elif case == "old":
        uv.px[18:29, 25:35] = (255, 221, 175)
    elif case == "under_limit":
        uv.px[18:27, 25:36] = (255, 221, 175)
    elif case != "unchanged":
        draw([12, 112, top])
        if case == "overlap":
            uv.px[top+7, left+8:left+18] = (255, 221, 175)
        if case.endswith("red"):
            uv.px[top+20:top+23, left-12:left-9] = (0, 0, 255)
        current = uv.scope["outgoing_mask"](uv.px, chat)
        assert np.count_nonzero(current != prior) >= 100
        assert np.count_nonzero(current[204:] & ~prior[204:]) < 100

    def read(image, box, **kwargs):
        i = (box.top-top-4)//20
        word = "编号124" if case.endswith("wrong") and i == 3 else lines[i]
        return [SimpleNamespace(text=word, score=.99)]

    uv.app.ocr.read.side_effect = read
    message = SimpleNamespace(direction="INBOUND" if case == "not_outbound" else "OUTBOUND",
                              kind="TEXT", box=ReceiptBox(left, top, 495, top+88))
    uv.watch.read_chat.return_value = ([SimpleNamespace(message=message)], False, False, {})
    result = uv.app.action(uv.frame, 4, "V")
    if case in ("rollover", "overlap", "narrow"):
        assert result["state"] == "received" and result["group"] == 4 and result["ticket"] == "ticket"
        assert uv.app.receipts[4][0] == "\n".join(lines)
    else:
        expected = {"unchanged": "mask_change_low", "under_limit": "mask_change_low",
                    "old": "old_bubble", "scroll": "old_bubble", "wrong": "wrap_mismatch",
                    "narrow_wrong": "wrap_mismatch", "red": "red_alert", "narrow_red": "red_alert",
                    "not_outbound": "blue_candidate_rejected"}
        assert result["vCode"] == expected[case] and not uv.app.receipts
    assert uv.watch.read_chat.call_count == int(width == 90)

# 2026-12-26 23:30 百鑫uv-肆计包装对接群, g=13, 342c9c2c7dcc
EVENING_UV = """【UV工单提醒 · 晚间清单】2026-12-26
当前累计待制作共 8 单，以下为前 15 条未完成明细：
1. 天佑｜新一凡3小盒（紫色）×10套
2. 天佑｜新一凡3小盒（灰色）×10套
3. 岩润｜见喜半斤（橙色）×12套
4. 宴袍｜喜悦六小盒（咖色）×4套
5. 散客｜华礼三小盒 宽版通用（黄色）×5套
6. 散客｜非凡三小盒（红色）×5套
7. 谢总｜吉福二三两（红色）×15套
8. 幸福岩｜茶礼半斤（红色）×10套

如有已完成制作的订单，记得及时去「肆计包装」小程序更新状态，感谢配合！"""


@pytest.mark.parametrize("mode", ["tail", "head", "foreign", "middle", "empty"])
def test_visible_draft_edges(uv, mode):
    lines = EVENING_UV.splitlines()
    assert len(lines) == 12
    parts = [lines[8].replace("×", "x"), lines[9].replace("×", "*"), "",
             lines[-1][:16], lines[-1][16:32], lines[-1][32:]]
    if mode == "head":
        parts = [lines[0], lines[1][:12]]
    if mode == "foreign":
        parts[0] = "昨天的货物已经装车请通知司机立即发车" + parts[0]
    if mode == "middle":
        parts = lines[4:7]
    if mode == "empty":
        parts = [""]
    box = ReceiptBox(0, 0, 350, max(100, len(parts)*23+8))
    for i, part in enumerate(parts):
        if part:
            uv.px[7+i*23:21+i*23, 7:7+12*len(part)] = 0
    def read(image, crop, **kw):
        part = parts[(crop.top-4)//23].replace("｜", "|")
        return [SimpleNamespace(text=part, score=.99)]
    uv.app.ocr.read.side_effect = read
    uv.app.offer = (13, "342c9c2c7dcc", EVENING_UV, 76.)
    uv.composer.return_value = ("draft", box, None)
    result = uv.app.action(uv.frame, 13, "D")
    assert result["state"] == ("ready" if mode in ("head", "tail", "middle") else "draft")
    uv.composer.assert_called_once()
    uv.watch.detect_scroll_thumb.assert_not_called()

@pytest.mark.parametrize("fault", ["", "wrong_qty", "extra", "low", "blank", "prefix", "missing"])
def test_evening_uv_bottom_edge_autoim(uv, fault):
    footer = "如有已完成制作的订单，记得及时去「肆计包装」小程序更新状态，感谢配合！"
    text = "\n".join(["【UV工单提醒 · 晚间清单】2026-12-26（试发）", "当前累计待制作共 8 单，",
                      *[f"{i}. 示例｜礼盒×5套" for i in range(1, 8)],
                      "8. 示例客户｜茶礼半斤（红色）×10套", "", footer])
    uv.app.offer = (1, "ticket", text, 76.)
    uv.composer.return_value = ("draft", uv.entry, None)
    parts = ["8.示例客户丨茶礼半斤（红色）x10套", footer[:16], footer[16:].replace("「", "“").replace("」", "”")]
    if fault == "wrong_qty":
        parts[0] = parts[0].replace("10", "11")
    if fault == "extra":
        parts[0] += "他稿"
    if fault == "prefix":
        parts = text.splitlines()[:3]
    if fault == "missing":
        parts[-1] = parts[-1][:-1]
    rows = [399, 443, 466]
    if fault != "blank":
        for y in rows:
            uv.px[y:y+14, 14:260] = 0

    def read(image, box, **kwargs):
        i = rows.index(box.top + 3) if image is uv.px else 0
        return [SimpleNamespace(text=parts[i], score=.91 if fault == "low" else .945)]

    uv.app.ocr.read.side_effect = read
    result = uv.app.action(uv.frame, 1, "D")
    assert result["state"] == ("draft" if fault in ("low", "blank") else "ready")
    if fault == "low":
        assert result["vCode"] == "ocr_low:3:b2=0.91"
    if fault == "blank":
        assert result["vCode"].startswith("no_ink:0:")

@pytest.mark.parametrize("mode", ["watermark", "short", "weak", "weak_wrong", "unknown",
                                  "foreign", "low", "low_first", "bottom", "watermark_only"])
def test_uv_five_band_ocr_guard(uv, mode):
    lines = EVENING_UV.splitlines()
    parts = [lines[7], lines[8], lines[9], lines[-1]]
    if mode == "bottom":
        parts = lines[:4]
    if mode in ("weak_wrong", "foreign"):
        parts[2] += "上周的退货申请已经处理请核对退款金额"
    box = ReceiptBox(0, 0, 490, 130)
    if mode != "watermark_only":
        for y in (20, 42, 64, 93):
            uv.px[y:y+15, 4:210] = 0
        if mode == "bottom":
            uv.px[123:130, 4:210] = 0
        else:
            height = 7 if mode == "short" else 15 if mode == "low_first" else 11
            uv.px[:height, 4:210] = 0
    uv.px[94:107, 310:470] = 195
    current = [None]

    def read(image, crop, **kw):
        if image is uv.px:
            if crop.left == 310:
                label = "其他文字" if mode == "unknown" else "激活 Windows"
                return [SimpleNamespace(text=label, score=.79)]
            current[0] = crop.top
        y = current[0]
        if y in (0, 120):
            return [SimpleNamespace(text="残", score=.78)]
        i = [17, 39, 61, 90].index(y)
        score = .99
        if i == 2:
            score = {"weak": .85, "weak_wrong": .91, "low": .78}.get(mode, .99)
        return [SimpleNamespace(text=parts[i], score=score)]

    uv.app.ocr.read.side_effect = read
    uv.app.offer = (13, "ticket", EVENING_UV, 76.)
    uv.composer.return_value = ("draft", box, None)
    result = uv.app.action(uv.frame, 13, "D")
    assert (result["state"] == "ready") == (mode not in ("foreign", "watermark_only"))
    if mode == "foreign":
        assert result["vCode"].startswith("foreign:5:")
    uv.watch.detect_scroll_thumb.assert_not_called()


@pytest.mark.parametrize("parts", [["甲乙丙丁戊己庚辛壬癸甲乙丙丁戊己"], ["甲乙丙丁", "戊己庚辛"]])
def test_low_confidence_does_not_count_as_readable_text(uv, parts):
    text = "【UV工单提醒 · 晚间清单】\n" + "\n".join(parts)
    for i in range(len(parts)):
        uv.px[5+i*22:20+i*22, 5:160] = 0
    def read(image, crop, **kw):
        i = (crop.top-2)//22 if image is uv.px else 0
        return [SimpleNamespace(text=parts[i], score=.89 if i == 0 else .99)]
    uv.app.ocr.read.side_effect = read
    assert not uv.scope["exact_lines"](uv.app.ocr, uv.px, ReceiptBox(0, 0, 350, 100), text, draft=True)


@pytest.mark.parametrize("mode", ["tail", "head", "weak", "foreign", "high_foreign", "inset",
                                  "wrong_edge", "short", "one", "empty", "both", "zero", "near"])
def test_uv_scrolled_edge_048(uv, mode):
    lines = EVENING_UV.splitlines()
    assert len(lines) == 12
    parts = ["残行", *lines[7:10], lines[-1]]
    rows = [0, 22, 44, 66, 110]
    if mode == "head":
        parts = [*lines[:4], "残行"]
        rows = [10, 32, 54, 76, 115]
    if mode == "wrong_edge":
        parts[1:] = lines[:4]
    if mode == "foreign":
        parts[2] += "上周的退货申请已经处理请核对退款金额"
    if mode == "near":
        rows[0] = 3
    if mode == "inset":
        rows = [10, 32, 54, 76, 110]
    if mode == "short":
        parts, rows = ["残行", lines[-1][-12:-6], lines[-1][-6:]], rows[:3]
    if mode == "one":
        parts, rows = ["残行", lines[-1]], rows[:2]
    if mode == "both":
        rows[-1] = 115
    if mode != "empty":
        for y in rows:
            uv.px[y:y+15, 4:280] = 0
    current = [0]

    def read(image, crop, **kwargs):
        if image is uv.px:
            current[0] = [max(0, y-3) for y in rows].index(crop.top)
        i = current[0]
        score = .99
        if parts[i] == "残行" or (mode == "both" and i == 4):
            score = {"high_foreign": .92, "zero": 0., "near": .91}.get(mode, .48)
        if mode == "weak" and i == 2:
            score = .91
        return [SimpleNamespace(text=parts[i], score=score)]

    uv.app.ocr.read.side_effect = read
    uv.app.offer = (13, "ticket", EVENING_UV, 76.)
    uv.composer.return_value = ("draft", ReceiptBox(0, 0, 490, 130), None)
    result = uv.app.action(uv.frame, 13, "D")
    assert (result["state"] == "ready") == (mode not in ("foreign", "empty")), result
    uv.watch.detect_scroll_thumb.assert_not_called()


@pytest.mark.parametrize("offset,height", [(0, 3), (4, 15), (17, 28), (45, 36)])
def test_evening_five_bands_ignore_048_at_any_height_or_offset(uv, offset, height):
    lines = EVENING_UV.splitlines()
    assert len(lines) == 12
    parts = ["半截残带", *lines[7:10], lines[-1]]
    rows = [offset] + [offset + height + 6 + i*23 for i in range(4)]
    for i, y in enumerate(rows):
        uv.px[y:y+(height if not i else 15), 5:220] = 0

    def read(image, crop, **kwargs):
        i = [max(0, y-3) for y in rows].index(crop.top) if image is uv.px else 0
        return [SimpleNamespace(text=parts[i].replace("｜", "丨").replace("×", "x"),
                                score=.99 if i else .48)]

    uv.app.ocr.read.side_effect = read
    diag = {}
    assert uv.scope["draft_matches"](uv.app.ocr, uv.px, ReceiptBox(0, 0, 490, 180), EVENING_UV, diag)
    assert diag == {"bands": 5, "shape": "b0=0.48"}
    uv.watch.detect_scroll_thumb.assert_not_called()


@pytest.mark.parametrize("text,parts,ok", [
    ("收到", ["收到"], True),
    ("收到", ["残", "收到"], True),
    ("收到", [], False),
    ("收到", ["别的"], False),
    ("甲乙\n丙丁\n戊己", ["丙丁", "戊己"], True),
    ("甲乙丙丁戊己庚辛壬癸子丑\n其他", ["甲乙丙丁戊己庚辛壬癸子丑"], True),
    ("甲乙丙丁戊己庚辛壬癸子丑\n其他", ["甲乙丙丁戊己庚辛壬癸子"], False),
    ("甲乙\n丙丁", ["甲乙", "丙丁", "退货单已经确认", "请立即安排退款"], False),
])
def test_draft_readable_thresholds(uv, text, parts, ok):
    for i in range(len(parts)):
        uv.px[7+i*23:21+i*23, 5:120] = 0
    uv.app.ocr.read.side_effect = lambda image, crop, **kw: [
        SimpleNamespace(text=parts[(crop.top-4)//23], score=.99)]
    assert uv.scope["draft_matches"](uv.app.ocr, uv.px, ReceiptBox(0, 0, 350, 110), text) == ok
