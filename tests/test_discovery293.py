"""Discovery regression tests with fake OCR and a monotonic clock, no desktop I/O."""
import importlib.util
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace as Obj

import numpy as np
import pytest

from desktop.lab22 import contract22


@dataclass
class Box:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self):
        return self.right - self.left

    @property
    def center(self):
        return ((self.left + self.right) // 2, (self.top + self.bottom) // 2)

    def crop(self, a):
        return a[self.top:self.bottom, self.left:self.right]


@pytest.fixture
def sc(monkeypatch):
    modules = {
        "watch": Obj(token=lambda a: a.tobytes()), "contract22": contract22,
        "inspect02": Obj(Box=Box, single=lambda *a: False, composer=None),
        "adaptive": Obj(), "advice": Obj(staff_key=lambda name: name),
    }
    for key, obj in modules.items():
        monkeypatch.setitem(sys.modules, key, obj)
    path = Path(contract22.__file__).with_name("scanner25.py")
    spec = importlib.util.spec_from_file_location("isolated_scanner", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.clock = 1100
    mod.time = Obj(monotonic=lambda: mod.clock, time=lambda: mod.clock)
    return mod


def finder(sc, folder):
    q = Obj(report=sc.Reporter(), folder=folder, current=lambda: None)
    q.schedule = dict(monitor=True, active=True, read=sc.clock, rooms=[], directory={},
                      rows={}, window="night", shiftStart=500, now=1100)
    return sc.Finder(q)


@pytest.mark.parametrize("selected", [True, False])
@pytest.mark.parametrize("badge", [True, False])
def test_fringes_do_not_cut_the_label(sc, selected, badge):
    px = np.full((24, 171, 3), (249, 145, 74) if selected else (247, 243, 240), np.uint8)
    px[5:18, 5:97] = 255 if selected else 16
    # Two unrelated edge pixels on widely separated characters used to
    # count as one badge and truncate the title to its first character.
    px[5:18, [23, 59]] = (250, 171, 121) if selected else (121, 189, 40)
    if badge:
        px[5:19, 102:130] = (250, 167, 109) if selected else (229, 238, 219)
        px[7:16, 112:118] = 255 if selected else 70
    def read(image, box, **kwargs):
        assert 97 <= box.right <= 102
        return [Obj(text="研发外部", score=1.)]
    assert sc.read_label(px, Box(0, 0, 171, 24), Obj(read=read)) == ("研发外部", badge)


def test_failed_ocr_cache_expires(sc, monkeypatch):
    px = np.full((170, 320, 3), 248, np.uint8)
    px[70:84, 108:122] = (77, 89, 255)
    geo = Obj(listing=Box(60, 64, 306, 164))
    cache = {}
    samples = iter([("", False), ("研发组", True)])
    monkeypatch.setattr(sc, "read_label", lambda *a: next(samples))
    assert sc.list_rows(px, geo, None, cache)[0][0] == ("", True, False)
    sc.clock += 10
    assert not sc.list_rows(px, geo, None, cache)[0][0][0]
    sc.clock += 10
    assert sc.list_rows(px, geo, None, cache)[0][0] == ("研发组", True, True)


def test_probe_retry_fairness_and_notice_preemption(sc, tmp_path):
    f = finder(sc, tmp_path)
    f.probes = {"待验证甲": (sc.clock, True, True), "待验证乙": (sc.clock, True, True)}
    def choose():
        f.q.schedule["read"] = sc.clock
        offer = {"group": 1}
        f.choose(offer)
        return offer
    f.q.current = lambda: {"room": 2, "kind": "进货"}
    assert "dest" not in choose() and not f.attempts
    f.q.current = lambda: None
    assert choose()["query"] == "待验证甲"
    assert "dest" not in choose()
    sc.clock += 20
    assert choose()["query"] == "待验证乙"
    sc.clock += 20
    assert choose()["query"] == "待验证甲"
    assert f.cool["待验证甲"] == sc.clock + 40
    assert not f.report.pending
    log = json.loads((tmp_path/"discovery293.json").read_text("utf8"))
    assert "待验证" not in str(log) and len(log["recent"]) == 3


def test_recovery_reacquires_unread_but_keeps_baseline(sc, tmp_path, monkeypatch):
    f = finder(sc, tmp_path)
    f.sessions[7] = dict(tail=["original"])
    f.probes["旧标签"] = (sc.clock, True, True)
    f.cool["旧标签"] = sc.clock + 200
    f.last_scan = sc.clock - 51
    f.next_read = f.next_probe = sc.clock + 300
    monkeypatch.setattr(sc, "list_rows", lambda *args: ([("隐藏群", True, True)], 1))
    f.scan(None, None, None)
    assert f.sessions[7]["tail"] == ["original"]
    assert not f.first_badges and "旧标签" not in f.probes
    offer = {"group": 2}
    f.choose(offer)
    assert offer["dest"] == sc.PROBE and offer["query"] == "隐藏群"
    assert not f.report.pending


@pytest.fixture
def dropdown():
    import ast
    path = Path(contract22.__file__).parents[1]/"sendtest"/"inspect02.py"
    tree = ast.parse(path.read_text("utf8"))
    tree.body = [node for node in tree.body if getattr(node, "name", "") in
                 ("single", "group_header", "search_result", "inspect", "search_box", "empty_search")]
    scope = dict(np=np, Box=Box, NAMES=contract22.TARGETS, ROUTE=(2, 3, 1, 2))
    exec(compile(tree, str(path), "exec"), scope)
    return Obj(**scope)


@pytest.mark.parametrize("header", [76, 140])
def test_group_rows_are_geometry_only(dropdown, header):
    px = np.full((405, 540, 3), 255, np.uint8)
    labels = []
    def read(px, box):
        return [w for w in labels if box.left <= w.box.left < box.right
                and box.top <= w.box.center[1] < box.bottom]
    reader = Obj(read=read)
    assert dropdown.search_result(px, reader, {}) == ("no_section", None)
    labels.append(Obj(text="群聊", score=.99, box=Box(90, header-7, 120, header+7)))
    details = {}
    assert dropdown.search_result(px, reader, details) == ("no_match", None)
    assert details["rows"] == 0
    for i in range(4):
        y = header + 45 + i*64
        px[y-17:y+17, 94:126] = 80  # Only the avatar survives.
    for index in (1, 2, 3):
        details = dict(candidate=index)
        kind, box = dropdown.search_result(px, reader, details)
        assert kind == "result" and box.center[1] == header+45+(index-1)*64
        assert details == dict(section_y=header, rows=3, candidate=index)
    assert dropdown.search_result(px, reader, dict(candidate=4))[1] is None
    labels.append(Obj(text="聊天记录", score=.98, box=Box(89, header+78, 144, header+94)))
    assert dropdown.search_result(px, reader, dict(candidate=2))[1] is None


@pytest.mark.parametrize("footer", ["text", "icon", "more", "section"])
def test_group_rows_stop_before_footer_or_next_section(dropdown, footer):
    px = np.full((405, 540, 3), 255, np.uint8)
    px[105:137, 94:126] = 60
    px[176:190, 140:262] = 70  # Global search at the former label baseline.
    px[233:265, 94:126] = 60  # Never skip a footer to reach another avatar.
    labels = [Obj(text="群聊", score=.99, box=Box(90, 69, 120, 83))]
    if footer == "icon":
        px[176:194, 102:120] = 90
    if footer in ("more", "section"):
        px[169:201, 94:126] = 60
        labels.append(Obj(text="查看更多" if footer == "more" else "聊天记录",
                          score=.99, box=Box(90, 154, 146, 168)))
    def gutter(px, box):
        return [w for w in labels if box.left <= w.box.left and w.box.right <= box.right
                and box.top <= w.box.center[1] < box.bottom]
    selection = dict(candidate=2)
    assert dropdown.search_result(px, Obj(read=gutter), selection) == ("no_match", None)
    assert selection["rows"] == 1


@pytest.mark.parametrize("last", [1, 2, 3, None])
def test_direct_click_then_strict_title(sc, tmp_path, dropdown, last):
    from test_desktop_editor36 import load_unit
    from unittest.mock import Mock
    f = finder(sc, tmp_path)
    task = dict(id="first", room=1, kind="群定位")
    f.q.current = lambda: task
    f.q.grant = Mock()
    geo = Obj(title=Box(316,19,620,54), listing=Box(60,64,306,898))
    dropdown.inspect.__globals__["adaptive"] = Obj(locate_navigation=lambda px:(geo,3))
    frame = Obj(pixels=np.full((700,920,3),255,np.uint8), dpi=96, width=920, height=700, physical=lambda b:b)
    panel = Obj(pixels=np.full((405,540,3),255,np.uint8), dpi=96, width=540, height=405)
    for y in (121,185,249,313):
        panel.pixels[y-14:y+14,95:128] = 55
    frame.pixels[30:46,326:435] = 20
    title = Obj(text="北极星测试群2", score=.99, box=geo.title)
    def read(px, box, **kwargs):
        if px is frame.pixels:
            assert box == geo.title
            return [title]
        words = [Obj(text=word, score=.99, box=Box(x,y-8,x+30,y+8))
                 for x,y,word in [(90,76,"群聊"),(140,121,"乱码"),(140,185,"北极星…")]]
        return [w for w in words if box.left <= w.box.left < box.right and box.top <= w.box.center[1] < box.bottom]
    unit = load_unit("PurchaseRooms", "HeaderReader", extra_scope=dict(inspect=dropdown.inspect,
                     single=dropdown.single, PROBE=250, query_for=sc.query_for, adaptive=dropdown.inspect.__globals__["adaptive"]))
    app = object.__new__(unit.PurchaseRooms)
    app.outbox, app.finder, app.search_state, app.readers = f.q, f, {}, {1,2,3,4}
    app.ocr = unit.HeaderReader(Obj(read=read))
    for i in range(1,(last or 3)+1):
        gate, out = app.sample(frame,0)
        assert gate["state"]=="navigate" and out is None
        for op in "SFq":
            hit = app.search(frame,0,1,op,panel)
        assert hit.get("state")=="result", hit
        assert hit["y"]==121+(i-1)*64 and hit["ticket"]=="first"
        assert app.clicked(0,1)["state"]=="clicked"
        if i==last:
            title.text="北极星测试群"
        gate,out=app.sample(frame,1)
        assert out is None
        if i!=last:
            assert gate["state"]=="title_wait"
            f.q.grant.assert_not_called()
            app.search_state["deadline"]=0
            assert app.sample(frame,1)[0]["state"]=="navigation_idle"
            app.search_state={}  # R with no live selection
    f.q.grant.assert_called_once_with(task, "found" if last else "unresolved")
    log=(tmp_path/"discovery293.json").read_text()
    assert "北极星" not in log and "乱码" not in log and "first" not in log
    events=json.loads(log)["recent"]
    assert [e["candidate"] for e in events if e["stage"]=="title"]==list(range(1,(last or 3)+1))


def test_title_preserves_raw_spelling_symbols_and_minimum_confidence(sc):
    from test_desktop_editor36 import load_unit
    unit = load_unit("HeaderReader")
    spans = [Obj(text="百金uv-肆计包装对接群", score=.97, box=Box(1, 1, 150, 20)),
             Obj(text="外部（10）", score=.95, box=Box(155, 1, 211, 20))]
    reader = unit.HeaderReader(Obj(read=lambda *a, **kw: spans))
    reader.title = Box(0, 0, 250, 30)
    target = "百鑫uv-肆计包装对接群"
    reader.names = lambda: [target]
    raw = reader.read(None, reader.title)[0]
    assert raw.text == "".join(w.text for w in spans) and raw.score == .95
    assert reader.read(None, Box(0, 50, 250, 80)) is spans
    reader.names = lambda: [target, "百银uv-肆计包装对接群"]
    assert reader.read(None, reader.title)[0].text == raw.text
    spans[0].text, spans[1].text = "甲公司 ", "生产群"
    assert reader.read(None, reader.title)[0].text == "甲公司 生产群"
    for suffix in ("2群", "-1群", "+1群", "·1群", "（1）群"):
        spans[:] = [Obj(text="某某生产进度通知"+suffix, score=.96, box=reader.title)]
        reader.names = lambda: ["某某生产进度通知1群"]
        word = reader.read(None, reader.title)[0]
        assert word.text == spans[0].text and word.score == .96


def test_old_badge_cannot_start_a_new_timer(sc):
    for stamp in ("20:51", "昨天", "42分钟前", ""):
        assert sc.badge_age(stamp, (21-8)*3600+31*60) is None
    assert sc.badge_age("刚刚", 0) == 60


def step(sc, f, seconds=0, current=4):
    sc.clock += seconds
    f.q.schedule.update(read=sc.clock, now=sc.clock)
    result = {"group": current}
    f.choose(result)
    return result


@pytest.mark.parametrize("night", [False, True])
def test_quiet_hour_only_checks_sidebar_twice(sc, tmp_path, night):
    f = finder(sc, tmp_path)
    f.q.schedule.update(active=night, rooms=[1,2,3,5,6], learning35={"active": not night},
                        directory={"5":["甲客户群","客户群",1,True,[]],
                                   "6":["乙客户群","客户群",1,True,[]]})
    f.flags = {1:False, 5:False}
    f.global_badge = 1  # a private/system conversation is not a group prompt
    f.visited[6] = sc.clock
    sweeps = []
    for tick in range(3601):
        f.probes["无未读的新群"] = (sc.clock,False,True)
        result = step(sc,f,int(tick>0))
        assert "dest" not in result and "query" not in result
        if result.get("sweep"):
            sweeps.append(tick)
            f.begin_sweep()
    assert sweeps == [1800,3600]
    assert not f.pending_visit and not f.attempts


def test_due_and_receipts_outrank_unread_and_sweep(sc, tmp_path):
    f = finder(sc,tmp_path)
    f.q.schedule.update(rooms=[1,5],directory={"5":["夜班客户群","客户群",1,True,[]]},
                        rows={"5":dict(state="等待人工",due=sc.clock+30)})
    f.cool[5] = sc.clock+35
    assert "dest" not in step(sc,f,29)
    f.hints[1] = sc.clock
    f.sweep_at = sc.clock
    f.q.current = lambda: {"kind":"进货","room":11}
    assert step(sc,f,1) == {"group":4}
    f.q.current = lambda: None
    assert step(sc,f)["dest"] == 5
    assert step(sc,f,3,current=5)["dest"] == 1
    f.visited_group(1)
    f.q.schedule["rows"]["5"]["state"]="待回群复核"
    assert step(sc,f,2,current=1)["dest"] == 5
    f.q.schedule["rows"]["5"]["state"]="人工接手"
    assert step(sc,f,3).get("sweep") == 1


def test_sidebar_pause_resume_preserves_deadline(sc, tmp_path, monkeypatch):
    f = finder(sc,tmp_path)
    first=f.sweep_at
    monkeypatch.setattr(sc,"list_rows",lambda *args: ([],0))
    f.scan(None,None,None)
    assert f.sweep_at == first == sc.clock+1800
    step(sc,f,1400)
    f.scan(None,None,None)
    assert f.sweep_at == first
    f.q.schedule["monitor"]=False
    assert not step(sc,f,405).get("sweep")
    f.q.schedule["monitor"]=True
    assert step(sc,f)["sweep"] == 1
    # Employee input may suppress a requested sweep before the first page.
    assert step(sc,f,1).get("sweep") is None
    assert step(sc,f,30)["sweep"] == 1
    f.begin_sweep()
    assert not step(sc,f,1750).get("sweep")


def test_visible_red_before_search_and_ignore_non_customer(sc,tmp_path):
    f=finder(sc,tmp_path)
    f.q.schedule["directory"]={str(i):[label,mode,1,True,[]] for i,label,mode in (
        (5,"厂家群","进货群"),(6,"内勤群","内部群"),(7,"房间甲","忽略"),
        (8,"客户甲","客户群"),(9,"客户乙","客户群"))}
    f.q.schedule["rooms"]=[5,6,7,8,9]
    f.q.schedule["bindings"]={"待确认厂家":"a"*16}
    f.hints={i:sc.clock for i in range(4,10)}
    f.flags={9:True}
    f.probes["未确认新群"]=(sc.clock,True,True)
    assert step(sc,f)["dest"] == 9
    f.visited_group(9)
    assert step(sc,f,2)["dest"] == 8
    f.visited_group(8)
    assert step(sc,f,2)["query"]=="待确认厂家"
    f.q.schedule["bindings"]={}
    assert step(sc,f,16)["query"]=="未确认新群"
    f.proved("未确认新群")
    f.q.schedule["directory"]["10"]=["未确认新群","客户群",1,True,[]]
    assert step(sc,f,5)["dest"]==10
    f.visited_group(10)
    assert "dest" not in step(sc,f,200,current=1)


def test_hidden_page_preempts_when_job_or_night_deadline_is_close(sc,tmp_path):
    f=finder(sc,tmp_path)
    f.q.schedule.update(rooms=[1],rows={"1":dict(state="等待人工",due=sc.clock+8)})
    f.sweep_at=sc.clock
    assert not step(sc,f).get("sweep")
    assert not f.can_page()
    f.q.schedule["rows"]={}
    assert step(sc,f).get("sweep")
    assert f.can_page()
    f.q.current=lambda: {"room":5}
    assert not f.can_page()


def test_first_test_room_red_must_be_recent_this_shift(sc,tmp_path,monkeypatch):
    f=finder(sc,tmp_path)
    tag=contract22.TARGETS[0]
    box=Box(0,0,70,25)
    def rows(px,geo,ocr,cache,on_badge,on_row):
        on_badge(tag,box)
        return [(tag,True,False)],1
    monkeypatch.setattr(sc,"list_rows",rows)
    monkeypatch.setattr(sc,"stamp_label",lambda *args:"刚刚")
    f.q.schedule["shiftStart"]=sc.clock-5
    f.scan(np.zeros((26,80,3),np.uint8),None,None)
    assert not f.first_badges
    step(sc,f,61)
    f.scan(np.zeros((26,80,3),np.uint8),None,None)
    assert f.first_badges[tag][0]=="night"
    assert f.fresh_badge(tag)
    assert not f.fresh_badge(tag)


def test_cleared_red_cancels_known_and_unknown_work(sc,tmp_path,monkeypatch):
    f=finder(sc,tmp_path)
    f.q.schedule.update(active=False,directory={"5":["茶叶群","客户群",1,True,[]]})
    rows=[("茶叶群",True,False),("新加入群",True,True)]
    monkeypatch.setattr(sc,"list_rows",lambda *args:(rows,1))
    f.scan(None,None,None)
    assert 5 in f.hints and f.probes["新加入群"][1]
    rows[:]=[(name,False,ext) for name,_,ext in rows]
    sc.clock+=6
    f.scan(None,None,None)
    assert step(sc,f)=={"group":4}
    assert not f.attempts
    f.q.schedule["bindings"]={"用户刚绑定的厂群":"c"*16}
    assert step(sc,f)["query"]=="用户刚绑定的厂群"


def test_expired_feed_or_blocked_group_cannot_start_navigation(sc,tmp_path):
    f=finder(sc,tmp_path)
    f.hints[1]=sc.clock
    f.global_badge=1
    sc.clock+=25
    v={"group":4}
    f.choose(v)
    assert v=={"group":4}
    f.failures[sc.TARGETS[0]]=(3,sc.clock+1800,"room","no_match")
    assert step(sc,f)=={"group":4}
    f.hints[2]=sc.clock
    assert step(sc,f)["dest"]==2


def test_global_staff_compact_sync_and_night_takeover(sc,tmp_path):
    calls=[]
    f=finder(sc,tmp_path)
    f.q.call=lambda op,body:(calls.append((op,body)),{"ok":True})[1]
    f.q.schedule.update(
        active=True,rooms=[5,6],window="w1",globalStaff=["值班员工甲"],
        directory={"5":["客户甲群","客户群",2,True,[]],"6":["客户乙群","客户群",2,True,[]]},
        rows={},
    )
    f.sync()
    assert f.catalog[5][4]==["值班员工甲"] and f.catalog[6][4]==["值班员工甲"]
    def row(sender,text):
        return Obj(message=Obj(direction="INBOUND",kind="TEXT",text=text,sender_name=sender,status="ok"),
                   source="label",score=0.99)
    def show(room,items):
        return f.commit(dict(group=room,items25=items,proved25=True,uncertain25=False),None)
    base=[row("顾客","老消息")]
    # Establish baseline in room 5 and room 6.
    show(5,base)
    show(6,base)
    # Customer appends new message in room 5 -> two identical frames trigger dutyNew.
    msgs=base+[row("顾客","今晚有货吗")]
    show(5,msgs)
    show(5,msgs)
    assert [c[0] for c in calls]==["dutyNew"]
    anchor=calls[0][1]["anchor"]
    f.q.schedule["rows"]["5"]=dict(state="等待人工",anchor=anchor,due=sc.clock+30)
    # Staff from globalStaff replies in room 5 -> cancels pending duty via dutyStop.
    sc.clock+=10
    f.q.schedule["read"]=sc.clock
    takeover=msgs+[row("值班员工甲","马上为您查")]
    show(5,takeover)
    show(5,takeover)
    assert [c[0] for c in calls]==["dutyNew","dutyStop"]
    assert calls[1][1]["anchor"]==anchor
    # Same globalStaff member speaking in room 6 never triggers dutyNew.
    staff_only=base+[row("值班员工甲","我先发下报价")]
    show(6,staff_only)
    show(6,staff_only)
    assert len(calls)==2


@pytest.mark.parametrize("name,first", [
    ("肆计包装一全能丝印对接群", "全能丝印"),
    ("百鑫uv-肆计包装对接群", "百鑫uv-肆计包"),
    ("钰联包装-肆计包装对接群", "钰联包装-肆计包"),
    ("北极星测试群", "北极星测试群"),
    ("肆计包装-包茶对接群", "包茶"),
    ("肆计包装-彩印对接群", "彩印"),
    ("海风纸品", "海风纸品"),
    ("A7星海uv—肆计包装对接群", "A7星海uv—肆计"),
    ("肆计包装·UV蓝鲸印务对接群", "蓝鲸印务"),
    ("North-UVFactory", "UVFa"),
    ("长江包装材料采购群", "长江包装材料"),
    ("远山印务—定制礼盒对接群", "定制礼盒"),
    ("远山印务－定制礼盒对接群", "定制礼盒"),
    ("远山印务_定制礼盒对接群", "定制礼盒"),
    ("远山印务 定制礼盒对接群", "定制礼盒"),
    ("肆计包装-星桥群", "星桥群"),
    ("青松青松", "青松青松"),
    ("ABCDEFGHIJKLMNOPQRSTUVWXYZ"[:24], "ABCDEFGHIJKL"),
])
def test_search_terms_are_distinct_and_fit_input(sc, name, first):
    assert contract22.group_name(name)
    terms = [sc.query_for(name, attempt) for attempt in range(4)]
    assert terms[0] == first
    assert len(set(terms)) == 4
    for term in terms:
        assert 2 <= len(term) <= 14 and term in name
        assert sum(8 if c.isascii() else 15 for c in term) <= 114


def test_search_only_prefix_and_group_numbers(sc):
    assert sc.query_for("远山印务一全能丝印对接群", 0, ["远山印务-彩印", "远山印务_包茶"]) == "全能丝印"
    assert sc.query_for("百鑫uv-对接群") == "百鑫"
    assert sc.query_for("小群") == "小群"
    assert sc.query_for("肆计包装-一品礼盒群") == "一品礼盒"
    assert all("肆计包装" not in sc.query_for("肆计包装一全能丝印对接群", i)
               for i in range(4))


def test_job_rotation_only_on_terminal_miss(sc, tmp_path):
    from test_desktop_editor36 import load_unit
    from unittest.mock import Mock
    name = "肆计包装一全能丝印对接群"
    f = finder(sc, tmp_path)
    dest = 87
    f.q.schedule["directory"][str(dest)] = [name, "工作群", 1, False, []]
    task = dict(id="first", room=dest, work_reminder=dict(formal=True, group=name, revision=1))
    f.q.current = lambda: task
    f.q.grant = Mock()
    terms = []
    def inspect(frame, ocr, op, step, session, panel, navigation):
        assert navigation[1:] == (dest, f.names)
        terms.append(app.search_query(dest, name, task))
        return dict(state={"S":"search_box", "F":"search_focus", "Q":"no_match"}[op],
                    section_y=76, rows=0)
    unit = load_unit("PurchaseRooms", extra_scope=dict(inspect=inspect, single=lambda *a: False,
                     PROBE=250, query_for=sc.query_for, json=json))
    app = object.__new__(unit.PurchaseRooms)
    app.outbox, app.finder, app.search_state, app.ocr = f.q, f, {}, None
    frame = Obj(pixels=None, dpi=96, physical=lambda b:b, width=910)
    for attempt in range(4):
        task["id"] = "first"
        term = sc.query_for(name, attempt)
        assert app.task_route(task) == (dest, term)
        assert app.navigate(frame, Obj(title=1), 3, task)[0]["query"] == term
        terms.clear()
        for op in "SFqqqQ":
            app.search(frame, 0, dest, op, None)
        assert terms == [term]*6 and f.q.grant.call_count == attempt+1
        assert app.search(frame, 0, dest, "Q", None)["state"] == "anchor"
        log = json.loads((tmp_path/"discovery293.json").read_text("utf8"))["recent"][-1]
        assert log["attempt"] == attempt and log["result"] == "no_match"
        assert (log["section_y"], log["rows"]) == (76, 0) and log["query_hash"]
        assert term not in str(log)
        task["id"] = "other"
        assert app.task_route(task) == (dest, "全能丝印")
    assert app.search(frame, 1, dest, "S", None)["state"] == "search_box"
    f.q.schedule["directory"][str(dest)][0] = "肆计包装一全能丝印对接二群"
    assert app.search(frame, 1, dest, "F", None)["state"] == "revoked"


def test_fixed_room_search_keeps_term_until_terminal_failure(sc, tmp_path):
    from test_desktop_editor36 import load_unit
    from unittest.mock import Mock
    f = finder(sc, tmp_path)
    task = dict(id="fixed", room=2)
    f.q.current = lambda: task
    f.q.grant = Mock()
    inspection = Mock()
    unit = load_unit("PurchaseRooms", extra_scope=dict(inspect=inspection, single=lambda *a: False,
                     PROBE=250, query_for=sc.query_for, json=json))
    app = object.__new__(unit.PurchaseRooms)
    app.outbox, app.finder, app.search_state, app.ocr, app.readers = f.q, f, {}, None, {1, 2}
    frame = Obj(pixels=None, dpi=96, physical=lambda b:b, width=910)
    for attempt, result in [(0, "unstable"), (0, "result"), (0, "no_section"), (1, "no_match")]:
        term = sc.query_for(contract22.TARGETS[1], attempt)
        assert app.task_route(task) == (2, term)
        assert app.navigate(frame, Obj(title=1), 3, task)[0]["query"] == term
        for op, state in [("S", "search_box"), ("F", "search_focus"), ("q", "no_match"), ("Q", result)]:
            if state == "unstable":
                app.lookup_failure(1, 2, state)
                continue
            inspection.return_value = dict(state=state)
            assert app.search(frame, 1, 2, op, None)["state"] == state
            assert inspection.call_args.args[-1] == (1, 2, f.names)
            assert app.search_plans[task["id"]][1][attempt] == term
    assert f.q.grant.call_count == 3


@pytest.mark.parametrize("last", ["S", "F", "before_S", "paste", "title"])
def test_three_preparation_failures_release_only_this_job(sc, tmp_path, last):
    from test_desktop_editor36 import load_unit
    from unittest.mock import Mock
    import threading
    import time

    title = Mock(return_value=False)
    inspect = Mock()
    unit = load_unit("PurchaseRooms", "Outbox", extra_scope=dict(
        inspect=inspect, single=title, PROBE=250, query_for=sc.query_for))
    queue = object.__new__(unit.Outbox)
    queue.folder, queue.epoch, queue.state_lock = tmp_path, 0, threading.Lock()
    queue.call = Mock(return_value={"ok": True, "deferred": True})
    queue.report = sc.Reporter()
    names = ("百鑫uv-肆计包装对接群", "肆计包装一全能丝印对接群")
    queue.schedule = dict(monitor=True, read=sc.clock, directory={
        str(i): [name, "进货群", 1, False, []] for i, name in enumerate(names, 5)})
    app = object.__new__(unit.PurchaseRooms)
    app.outbox, app.finder, app.ocr = queue, sc.Finder(queue), None
    frame = Obj(pixels=None, dpi=96, physical=lambda b:b)
    geo = Obj(title=1)

    def job(ident, room):
        return dict(id=ident, room=room, text="模拟消息", supplier=dict(group=names[room-5], revision=1))

    def poll(task):
        assert queue._set_next(queue.epoch, (time.monotonic(), task))

    def fail(task, stage):
        poll(task)
        dest = task["room"]
        assert app.navigate(frame, geo, 3, task)[0]["state"] == "navigate"
        for op, ok in [("S","search_box"), ("F","search_focus"), ("Q","result")]:
            if stage == "before_S" or (stage == "paste" and op == "Q"):
                break
            inspect.return_value = dict(state="layout" if op == stage else ok, rows=1,candidate=1)
            app.search(frame, 0, dest, op, None)
            if stage == op:
                break
        if stage == "title":
            assert app.clicked(0, dest)["state"] == "clicked"
            assert app.navigate(frame, geo, 3, task)[0]["state"] == "title_wait"
            app.search_state["deadline"] = time.monotonic()-1
            app.navigate(frame, geo, 3, task)
        else:
            app.lookup_failure(0, dest, "unstable")  # C# cleanup after a local or OCR failure

    first, second = job("first", 5), job("second", 6)
    fail(first, "S")
    fail(job("other", 5), "F")
    fail(first, "F")
    queue.call.assert_not_called()
    assert app.prep_failures == {"first": 2, "other": 1}
    old_epoch = queue.epoch
    fail(first, last)
    queue.call.assert_called_once_with("unresolved", first)
    assert queue.current() is None
    assert not queue._set_next(old_epoch, (time.monotonic(), first))
    log = (tmp_path/"discovery293.json").read_text("utf8")
    event = json.loads(log)["recent"][-1]
    if last=="title":
        assert event["stage"]=="title" and event["result"]=="unreadable"
    else:
        assert event["failures"] == 3 and event["stage"] in ("S", "F")
        assert event["attempt"] == 0 and event["result"] in ("layout", "unstable")
    assert all(value not in str(json.loads(log)) for value in [*names, first["text"], first["id"]])
    poll(second)
    assert app.navigate(frame, geo, 3, queue.current())[0]["query"] == "全能丝印"
    assert app.lookup_failure(0, 5, "unstable")["state"] == "idle"
    fail(second, "F")
    title.return_value = True
    assert app.navigate(frame, geo, 15, second)[0]["state"] == "navigate"
    for op, ok in [("S","search_box"), ("F","search_focus"), ("Q","result")]:
        inspect.return_value = dict(state=ok, rows=1,candidate=1)
        app.search(frame, 0, 6, op, None)
    assert app.clicked(0,6)["state"] == "clicked"
    assert app.navigate(frame, geo, 15, second) is None
    assert app.prep_failures == {"other": 1}
    assert queue.current() == second


@pytest.mark.parametrize("change", ["none", "focus", "restart", "session", "catalog", "ticket", "wrong", "weak"])
def test_unique_click_then_raw_title_controls_offer_and_grant(sc, tmp_path, change):
    from test_desktop_editor36 import load_unit
    from unittest.mock import Mock
    f = finder(sc, tmp_path)
    name = "百鑫uv-生产进度通知1群"
    f.q.schedule["directory"]["5"] = [name, "进货群", 1, False, []]
    task = dict(id="a"*32, room=5, supplier=dict(group=name, revision=1), text="工单")
    f.q.current = lambda: task
    f.q.grant = Mock(return_value=True)
    geo = Obj(title=Box(300,19,580,54), chat=Box(302,60,900,460))
    frame = Obj(pixels=np.zeros((700,920,3), np.uint8), dpi=96, physical=lambda b:b)
    frame.pixels[:54] = 255
    frame.pixels[28:45,310:490] = 20
    title = Obj(text=name, score=.97, box=geo.title)
    def single(reader, px, box, expected):
        words = reader.read(px, box)
        return len(words)==1 and words[0].score>=.93 and words[0].text==expected
    def inspect(frame, reader, op, step, session, panel, navigation):
        return dict(state={"S":"search_box", "F":"search_focus", "Q":"result"}[op], rows=1,candidate=1)
    def action(app, frame, g, op):
        assert app.guard(frame,g) is geo
        return dict(state="blank" if op=="E" else "ready")
    unit = load_unit("PurchaseRooms", "HeaderReader", extra_scope=dict(
        inspect=inspect, single=single, PROBE=250, query_for=sc.query_for, validate=lambda t:t,
        adaptive=Obj(locate_navigation=lambda px:(geo,15), locate=lambda px:(geo,15)),
        member_panel=Mock(side_effect=AssertionError("collapsed members panel")),
        composer=lambda *args:("empty",Box(330,500,879,575),None), ReplyRooms=Obj(action=action)))
    app = object.__new__(unit.PurchaseRooms)
    app.ocr = unit.HeaderReader(Obj(read=lambda *args, **kw:[title]))
    app.outbox, app.finder, app.search_state = f.q, f, {}
    app.purchase = None
    gate, out = app.sample(frame,0)
    assert gate["state"]=="navigate" and gate["query"]=="百鑫" and out is None
    assert app.clicked(0,5)["state"]=="revoked"
    for op in "SFq":
        hit = app.search(frame,0,5,op,None)
    assert hit["ticket"]==task["id"]
    assert not app.selected(task,5)
    assert app.clicked(0,5)["state"]=="clicked"
    if change=="wrong":
        title.text=name.replace("1群","2群")
    if change=="weak":
        title.score=.92
        app.ocr.reader.read=lambda *args, **kw:[] if kw.get("single_line") else [title]
    gate, out = app.sample(frame,5)
    if change in ("wrong","weak"):
        assert gate["state"]=="title_wait" and out is None
        f.q.grant.assert_not_called()
        return
    assert gate["independent"]==1 and gate["layoutMask"]==15
    frame.pixels[90:400] = 255
    offer = app.commit(out)
    assert offer["ticket"]==task["id"]
    assert app.action(frame,5,"E")["state"]=="blank"
    assert app.action(frame,5,"D")["state"]=="ready"
    if change=="session":
        f.q.schedule["window"]="next"
    elif change=="catalog":
        f.q.schedule["directory"]["5"][2]+=1
    elif change=="ticket":
        app.purchase=dict(task,id="b"*32)
    elif change=="focus":
        app.search_state={}
    elif change=="restart":
        del app.search_state
    if change=="none":
        assert app.authorize(5)["state"]=="authorized"
        assert [c.args[1] for c in f.q.grant.call_args_list]==["checkTake","take","submit"]
    else:
        assert app.authorize(5)["state"]=="expired"
        f.q.grant.assert_called_once_with(task,"checkTake")
    assert app.authorize(5)["state"]=="expired"

@pytest.mark.parametrize("bad", ["suffix", "clipped", "grey", "weak"])
def test_partial_or_grey_title_cannot_prove_target(dropdown, bad):
    from test_desktop_editor36 import load_unit
    unit = load_unit("HeaderReader")
    band = Box(300,19,590,54)
    title = Obj(text="北极星测试群", box=Box(310,28,418,47), score=.92 if bad=="weak" else .99)
    reader = unit.HeaderReader(Obj(read=lambda *a, **kw: [title]))
    reader.title = band
    px = np.full((60,720,3),255,np.uint8)
    px[30:45,312:416] = 158 if bad=="grey" else 20
    if bad=="suffix":
        px[30:45,420:427] = 20
    if bad=="clipped":
        px[30:45,585:596] = 20
        title.box = band
    assert not dropdown.single(reader,px,band,title.text)


@pytest.mark.parametrize("label,status", [
    ("无关群(12)", "not_group"), ("待验证甲群2(12)", "not_group"),
    ("待验证甲群(12)", "registered"), ("", "not_group"),
])
def test_unknown_probe_never_offers_click_or_task(sc, tmp_path, label, status):
    from test_desktop_editor36 import load_unit
    from unittest.mock import Mock
    f = finder(sc, tmp_path)
    f.probes["待验证甲群"] = (sc.clock, True, True)
    assert step(sc,f)["dest"]==250
    inspect = Mock(side_effect=[dict(state="search_box"),dict(state="search_focus"),
                                dict(state="result",rows=1,section_y=76,candidate=1)])
    unit = load_unit("PurchaseRooms", extra_scope=dict(inspect=inspect,PROBE=250,
                     query_for=sc.query_for,group_name=contract22.group_name,probe_group=sc.probe_group))
    app = object.__new__(unit.PurchaseRooms)
    app.outbox, app.finder, app.search_state = f.q, f, {}
    app.ocr = Obj(read=lambda *_:[Obj(text=label,score=.99,box=Box(142,112,245,130))] if label else [])
    f.q.grant = Mock()
    for op in "SFq":
        got = app.search(Obj(dpi=96),4,250,op,Obj(pixels=np.zeros((405,540,3),np.uint8)))
    assert got == {"state":status}
    assert app.lookup_failure(4,250,"unstable")=={"state":"idle"}
    assert app.clicked(4,250)["state"]=="revoked"
    assert not f.pending_visit
    f.q.grant.assert_not_called()
    assert bool(f.report.pending)==(status=="registered")


def test_registered_read_only_visit_advances_without_a_ticket(sc,tmp_path):
    from test_desktop_editor36 import load_unit
    from unittest.mock import Mock
    f = finder(sc,tmp_path)
    f.q.schedule["directory"]={"5":["甲客户群","客户群",1,True,[]]}
    f.sync()
    f.intent=(5,"甲客户群","room",False)
    sequence=[]
    def inspect(frame, reader, op, step, session, panel, navigation):
        if op=="Q":
            sequence.append(session["candidate"])
        return dict(state={"S":"search_box","F":"search_focus","Q":"result"}[op],rows=3)
    geo=Obj(title=1)
    unit=load_unit("PurchaseRooms",extra_scope=dict(inspect=inspect,PROBE=250,
        adaptive=Obj(locate_navigation=lambda px:(geo,15)),query_for=sc.query_for,
        single=lambda *args:False))
    app=object.__new__(unit.PurchaseRooms)
    app.finder,app.outbox,app.ocr,app.search_state=f,f.q,Obj(),{}
    f.q.grant=Mock()
    frame=Obj(pixels=None,dpi=96,physical=lambda x:x)
    for i in range(3):
        for op in "SFq":
            reply=app.search(frame,4 if i==0 else 0,5,op,None)
        assert reply["state"]=="result" and "ticket" not in reply
        app.search_state={}
        gate,out=app.sample(frame,5)
        assert out is None and gate["state"]==("navigate" if i<2 else "title")
    assert sequence==[1,2,3] and not f.pending_visit
    f.q.grant.assert_not_called()
