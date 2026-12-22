"""Group policy, message format and clear separation of prior replies."""

from pathlib import Path

import pytest

from desktop.diagnostics import lab19
from desktop.lab22.contract22 import ROOMS, SAMPLES, render, validate


def task(room=1, **extra):
    job = {
        "room": room,
        "ref": str(2200 + room),
        "items": [list(SAMPLES[0])],
        "format": "简短",
        "kind": "进货",
        "id": "a" * 32,
    }
    return job | extra


@pytest.mark.parametrize("group", [1, 2, 3])
def test_template_requires_exact_room_and_confirmation(group):
    a = task(group, items=[list(SAMPLES[group - 1])])
    a["text"] = render(a)
    assert validate(a)["text"].endswith("请勿备货")
    assert a["text"].startswith("进货测试" + str(2200 + group))
    assert len(ROOMS) == 3 and len(a["text"]) <= 39
    with pytest.raises(ValueError):
        validate(a | {"text": a["text"].replace("请勿备货", "确认备货")})


@pytest.mark.parametrize(
    "patch",
    [
        {"room": 4},
        {"room": 0},
        {"room": True},
        {"room": "北极星测试群"},
        {"ref": "0000@张三"},
        {"kind": "回复"},
        {"format": "自由"},
        {"items": [["SJ1001", "0", "套"]]},
        {"items": [["SJ1001", "1", "@张三"]]},
        {"items": [["SJ1001", "9.00001", "套"]]},
        {"items": [["SJ1001", "1", "套"]] * 5},
        {"items": [["SJ1001电话", "1", "套"]]},
    ],
)
def test_malformed_fields_block_sending(patch):
    with pytest.raises(ValueError):
        render(task() | patch)


def test_followup_keeps_original_reference():
    a = task(kind="更正", original="1020", items=[["SJ1047", "3.500", "公斤"]])
    assert render(a) == "更正测试2201单原1020单SJ1047需3.5公斤请勿备货"


def test_prior_auto_reply_must_not_be_counted(tmp_path, monkeypatch):
    monkeypatch.setattr(lab19, "OUT", tmp_path)
    data = {
        "health": {"phase": "running", "armed": True, "worker": 1},
        "progress": {"pid": 1},
        "age": 1,
        "groups": {},
        "notices": {"state": "online", "version": "0.22.1"},
        "delivery": [
            {"g": 1, "source": 4, "action": "confirmed", "id": "old"},
            {"g": 2, "source": 5, "action": "submit", "id": "new"},
            {"g": 2, "source": 5, "action": "confirmed", "id": "new"},
            {"g": 3, "source": 5, "action": "uncertain", "id": "third"},
        ],
    }
    lab19.save(data)
    page = (tmp_path / "report.html").read_text("utf8")
    for value in ["进货通知", "客户回复关闭", "一群 0 条", "二群 1 条", "三群 0 条", "回执待核"]:
        assert value in page
    assert "三群自动回复" not in page


def test_duty_is_fixed_and_separate_from_prior_reply_sources():
    job=task(room=3,items=[],kind="下班回复",duty=dict(room=3,window="a"*32,anchor="b"*32,phase="morning",style="standard"))
    job["text"]=render(job)
    assert "即将上班" in validate(job)["text"]
    for changes in (dict(room=4),dict(room=1),dict(text="有货"),dict(kind="进货"),dict(text=job["text"]+"@张三")):
        with pytest.raises(ValueError):
            validate(job|changes)
    lines,_,rows=lab19.display(dict(health={},progress={},groups={},notices=dict(duty=True),delivery=[
        dict(g=1,source=4,action="confirmed",id="old"),dict(g=4,source=6,action="confirmed",id="a"),
        dict(g=3,source=6,action="confirmed",id="b")]))
    assert {r[2] for r in rows}=={"值班提醒","下班回复"}
    assert "内部群 1 条" in lines[3] and "一群 0 条" in lines[3]


def test_process_rejects_ordinary_reply_sources():
    root = Path(__file__).resolve().parents[1]
    gate = (root / "desktop/lab19/AutoReply.cs").read_text("utf8")
    assert "#if LAB22" in gate
    assert "return v.source==5||(v.source==6&&PurchaseFormat.Duty(v.reply,v.group));" in gate
    assert "v.source==5&&!PurchaseFormat.ForRoom(v.reply,active)" in gate
    policy=(root / "desktop/lab22/PurchaseFormat.cs").read_text("utf8")
    assert "if(group>4)return group<=204&&Formal(s);" in policy
    assert "group>0&&Valid(s)&&((group==4)==Internal(s))" in policy
    assert "请勿备货" in gate
    manager = (root / "desktop/lab16/Manager.cs").read_text("utf8")
    assert 'id,"flow22.py"' in manager


def test_only_purchase_worker_pastes_a_validated_multiline_block():
    root = Path(__file__).resolve().parents[1] / "desktop"
    paste = (root / "lab22/PurchasePaste.cs").read_text("utf8")
    worker = (root / "lab19/AutoReply.cs").read_text("utf8")
    assert paste.startswith("#if LAB22\n") and paste.count("0x0302") == 1
    assert all(k not in paste for k in ("VK_RETURN", "SendKeys", "keybd_event"))
    assert paste.count("SendInput(") == 3 and "SendInput(4,chord," in paste
    assert "ledger.Used(v.group,v.ticket)" in paste
    assert paste.index("await EditChord(editor,65,true)") < paste.index("await EditChord(editor,67,true)") < paste.index('Clipboard.GetText().Replace') < paste.index('await EditChord(editor,46,false)')
    assert "!submitted&&typed" in worker and 'e.Message=="D-revoked"' in worker
    assert "new[]{17,86,86,17}" in paste and "new uint[]{0,0,2,2}" in paste
    assert 'type=="WeWorkWindow" && editor==bound.Handle' in paste
    assert "before==Lab.Tick() && Front()" in paste
    assert "guard.Pasted(before,when,Lab.Tick(),position,Cursor.Position,Now)" in paste
    assert paste.index("PurchaseFormat.ForRoom(text,active)") < paste.index("Clipboard.SetText(block")
    assert "before==GetClipboardSequenceNumber()" in paste
    assert worker.index("!NoticeInputReady()") < worker.index("await Inspect(v,'E')") < worker.index("ledger.Take(active")
    assert 'if(!OpenClipboard(IntPtr.Zero))return false;' in paste
    assert 'return CloseClipboard();' in paste
    assert "clip-busy" in worker and "clip-wait" not in worker
    assert paste.index("NativeEdit(type)") < paste.index("ReplaceSelection(editor,0x00c2") < paste.index("Clipboard.SetText(block")
    assert "len==IntPtr.Zero && editor==FocusedControl()" in paste
    # B replaces files, images and text alike. Never render prior contents,
    # nor erase an unrelated copy made between paste and cleanup.
    assert "Clipboard.GetDataObject" not in paste and "GetFormats(" not in paste
    assert "ReleaseNoticeText(own);" in paste
    assert "if(own==0||!OpenClipboard(IntPtr.Zero))return;" in paste
    assert "if(own==GetClipboardSequenceNumber())EmptyClipboard();" in paste
    assert "finally{CloseClipboard();}" in paste
    assert paste.count("Clipboard.SetText(")==1
    assert "editor==FocusedControl()&&Clipboard.GetText()==block" in paste
    assert '#if LAB22\n            if(v.reply.Contains("\\n"))await PasteNotice(editor,v.reply,v.source);' in worker
    assert "if(v.source==7)return PurchaseFormat.CenterCard(v.reply,v.group);" in worker
    assert "source==7?PurchaseFormat.CenterCard(text,active):PurchaseFormat.ForRoom(text,active)" in paste
    assert worker.index("ledger.Take(active") < worker.index("PasteNotice(") < worker.index("await Inspect(v,'D')")


def test_internal_notices_stay_out_of_supplier_queue():
    from desktop.lab22.contract22 import CENTER, TARGETS, EVENTS
    assert CENTER=="北极星通知中心" and TARGETS == (*ROOMS, CENTER)
    event = dict(type="sent",vendor="测试厂",title="刻度半斤",color="红色",amount="3件",
                 warehouse="百鑫",source="2206",style="厂家优先",time="16:32")
    job = task(4, kind="内部通知",items=[],ref="2207",event=event)
    for mode, title in EVENTS.items():
        body = render(job | {"event":event | {"type":mode}})
        assert body.splitlines()==[title,"厂家：测试厂，送至百鑫","商品：刻度半斤红色3件","测试2207原单2206 16:32"]
    for room in (1,2,3,5):
        with pytest.raises(ValueError):
            render(job | {"room":room})
    for patch in (dict(source="2207"), dict(time="24:30"),dict(vendor="伪造\\n消息"),dict(style="自由"),dict(type="任意"),dict(amount="一箱"),dict(extra="附言")):
        with pytest.raises(ValueError):
            render(job | {"event":event | patch})
    with pytest.raises(ValueError):
        validate(job | {"text":render(job).replace("3件","4件")})
