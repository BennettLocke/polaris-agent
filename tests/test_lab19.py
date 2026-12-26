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


def test_scrolled_draft_requires_exact_visible_tail_and_full_receipt():
    import ast
    import numpy as np

    source = (Path(__file__).resolve().parents[1] / "desktop/lab19/flow19.py").read_text("utf8")
    tree = ast.parse(source)
    tree.body = [n for n in tree.body if getattr(n, "name", "") in ("draft_matches", "exact_lines")]
    scope = dict(np=np, Box=lambda *args: args, exact=lambda reader, px, box, text: reader[box[1]] == text)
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
    assert not scope["draft_matches"](reader, px, entry, text.replace("交期", "其他"))
    px[:2, 4:19] = 0
    assert scope["draft_matches"](reader, px, entry, text)
    px[:65] = 255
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
    assert 'if(!submitted&&typed)await ReportFault(5)' in worker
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
        "outgoing_mask", "ReplyRooms", "FrameOCR", "receipt_band", "exact_lines", "card_echo")]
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

    return SimpleNamespace(app=app, parts=parts, paint=paint, px=px, watch=watch,
                           clock=clock, composer=composer, entry=entry, scope=scope,
                           verify=lambda: app.action(frame, 1, "V"))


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
    assert uv.verify()["vCode"] == "no_new_bubble"
    uv.app.ocr.read.assert_not_called()
    uv.clock.return_value = 125.
    assert uv.verify()["state"] == "expired"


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
    assert uv.verify()["vCode"] == "no_new_bubble"
    uv.app.ocr.read.assert_not_called()
