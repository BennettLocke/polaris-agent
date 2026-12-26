"""B can exercise the real OCR/guard without HWND or network delivery."""

import json, sys, tempfile, time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path.cwd())]
import scenario21 as old
from flow22 import PurchaseRooms
from contract22 import SAMPLES, render, DEFAULT_TEMPLATE


class MockQueue:
    job = None
    block = False
    count = 0

    def current(self):
        return self.job

    def grant(self, task, op):
        return not self.block

    def received(self, task):
        self.count += 1


def check_draft(rooms, frame, group):
    response = rooms.action(frame, group, "D")
    if response["state"] == "ready":
        grant = rooms.authorize(group)
        if grant["state"] != "authorized":
            return grant
    return response


def run(root):
    result = old.run(root)
    q = MockQueue()
    slot = root / "slot"
    base = old.old
    app = PurchaseRooms(
        base.w.LocalTextRecognizer(), root / "purchase", base.Stock(), slot, channel=q
    )

    def sample(f, g):
        for _ in range(6):
            gate, out = app.sample(f, g)
            assert gate["state"] == "pending", gate
            v = app.commit(out)
            if v["readState"] != "checking" and not v["fresh"]:
                return v
        raise AssertionError("baseline")

    for g in [1, 2, 3]:
        f = base.frame(g)
        q.job = None
        assert not sample(f, g).get("ticket")
        task = dict(
            room=g,
            id=str(g) * 32,
            items=[SAMPLES[g - 1]],
            kind="进货",
            ref=str(2200 + g),
            format="简短",
        )
        if g == 2:
            task.update(
                items=[["SJ1098", "20", "套"]],
                ref="2204",
                receipt=dict(
                    title="岩味半斤",
                    color="黄色",
                    warehouse="百鑫",
                    vendor="鑫创艺",
                    pack=20,
                    template=DEFAULT_TEMPLATE,
                    note="",
                    arrival="",
                ),
            )
        task["text"] = render(task)
        q.job = task
        v = sample(f, g)
        assert v["reply"] == task["text"] and v["source"] == 5
        assert app.action(f, 4 - g if g != 2 else 1, "E")["state"] == "expired"
        gate = app.action(f, g, "E")
        assert gate["state"] == "blank", (g, gate["state"])
        assert check_draft(app, base.painted(f, "请不要覆盖人工草稿"), g)["state"] != "ready"
        if g == 2:
            for bad in [task["text"].replace("1件","2件"),task["text"].replace("黄色","红色"),
                        task["text"].replace("送至百鑫","送至别处"),task["text"].replace("\n","")]:
                assert check_draft(app, base.painted(f, bad), g)["state"] != "ready"
        draft = base.painted(f, task["text"])
        q.block = True
        assert check_draft(app, draft, g)["state"] == "revoked", ("draft", g)
        q.block = False
        sample(f, g)
        assert app.action(f, g, "E")["state"] == "blank"
        assert check_draft(app, draft, g)["state"] == "ready"
        assert app.action(base.painted(f, task["text"], True), g, "V")["state"] == "received", (
            "receipt",
            g,
        )
        assert app.action(f, g, "E")["state"] == "expired"
    assert q.count == 3
    # Check a second colour, template and exact receipt on the simulated desktop.
    f = base.frame(2)
    task.update(
        room=2,
        id="b" * 32,
        items=[["SJ1097", "20", "套"]],
        ref="2205",
        receipt=dict(
            title="岩味半斤",
            color="红色",
            warehouse="百鑫",
            vendor="鑫创艺",
            pack=20,
            template=DEFAULT_TEMPLATE,
            note="",
            arrival="",
        ),
    )
    task["text"] = render(task)
    q.job = task
    assert sample(f, 2)["reply"] == task["text"]
    assert app.action(f, 2, "E")["state"] == "blank"
    assert check_draft(app, base.painted(f, task["text"]), 2)["state"] == "ready"
    assert app.action(base.painted(f, task["text"], True), 2, "V")["state"] == "received"
    assert q.count == 4
    center_test(app,base,q)
    # Isolated twin-colour delivery exercises the denser four-line editor.
    pair=MockQueue()
    duo=PurchaseRooms(base.w.LocalTextRecognizer(),root/"paired",base.Stock(),slot,channel=pair)
    red=dict(task["receipt"],title="茶礼半斤",color="红色")
    merged=dict(task,receipt=red,more=[dict(red,color="黄色")],
                items=[["SJ1121","20","套"],["SJ1122","20","套"]])
    merged["text"]=render(merged)
    pair.job=merged
    for _ in range(6):
        gate,out=duo.sample(f,2)
        if duo.commit(out).get("ticket"):break
    assert duo.action(f,2,"E")["state"]=="blank"
    assert check_draft(duo, base.painted(f,merged["text"].replace("黄色1件","黄色2件")), 2)["state"]!="ready"
    assert check_draft(duo, base.painted(f,merged["text"]), 2)["state"]=="ready"
    assert duo.action(base.painted(f,merged["text"],True),2,"V")["state"]=="received"
    assert pair.count==1
    count=q.count-1
    duty_replay(app,base,q,sample)
    discovery_replay(app,base,q,sample)
    return dict(result, notice=count, duty=True, discovery=True, revokeNotices=True, center=True)


def discovery_replay(app,base,q,sample):
    import scanner25 as sc
    import os
    import numpy as np
    from PIL import Image,ImageDraw,ImageFont
    name="青竹包装"
    assert sc.badge_age("刚刚",20*3600)==60
    assert sc.badge_age("1 分钟前",20*3600)==120
    assert sc.badge_age("昨天",20*3600) is None
    assert sc.badge_age("23:59",16*3600+10)==70
    assert sc.badge_age("15:00",12*3600) is None
    q.job=None
    q.report=sc.Reporter()
    q.schedule=dict(window="d"*32,monitor=True,rooms=[1,2,3],directory={},
                    read=time.monotonic(),rows={},now=200,active=True)
    signals=[]
    q.call=lambda op,fields:signals.append((op,fields)) or {"ok":True}
    probe=sc.Finder(q)
    probe.flags={1:False,2:False}
    q.schedule.update(active=False,rooms=[],directory={})
    offer=dict(group=1)
    probe.choose(offer)
    assert offer==dict(group=1)  # no idle search calibration
    probe.probes["无红点群"]=(time.monotonic(),False,True)
    assert not q.report.pending
    probe.next_probe=0
    offer=dict(group=1)
    probe.choose(offer)
    assert not offer.get("dest")
    probe.probes[name]=(time.monotonic(),True,True)
    probe.choose(offer)
    assert offer["dest"]==sc.PROBE and offer["query"]==name
    probe.proved(name)
    assert q.report.pending[(name,"群聊")][2] is True
    q.schedule.update(active=True,rooms=[1,2,3,5],directory={"5":[name,"客户群",1,True,[]]})
    app.finder=sc.Finder(q)
    font=Path(os.environ["WINDIR"])/"Fonts/msyh.ttc"
    def paint(draw,x,y,label,size=14):
        draw.text((x,y),label,font=ImageFont.truetype(str(font),size),fill="black",anchor="lt")
    def test_frame(question=None):
        f=base.frame(1,question)
        im=Image.fromarray(f.pixels[:,:,::-1].copy())
        d=ImageDraw.Draw(im)
        d.rectangle((316,16,607,53),fill="#f5f7fa")
        paint(d,327,29,name,18)
        d.rectangle((926,84,1060,193),fill="#f5f7fa")
        paint(d,935,100,"群成员 · 3")
        f.pixels=np.asarray(im)[:,:,::-1].copy()
        return f
    def navigation_checks():
        q.schedule.update(rooms=[],active=False,bindings={},read=time.monotonic())
        f=base.frame(1)
        im=Image.fromarray(f.pixels[:,:,::-1].copy())
        d=ImageDraw.Draw(im)
        d.rectangle((62,64,303,785),fill="#f0f3f8")
        paint(d,115,30,"搜索")
        def row(y,label):
            d.rectangle((75,y+9,117,y+50),fill="skyblue")
            d.ellipse((107,y+5,124,y+22),fill="#ff594d")
            paint(d,136,y+17,label)
            f.pixels=np.asarray(im)[:,:,::-1].copy()
        row(64,name)
        row(131,"企业微信团队")
        fnd=app.finder=sc.Finder(q)
        geo,mask=sc.adaptive.locate(f.pixels)
        assert mask==15
        fnd.scan(f.pixels,geo,app.ocr)
        v=dict(group=1)
        fnd.choose(v)
        assert v.get("dest")==5,("red priority",fnd.metrics)
        step=app.search(f,1,5,"S",None)
        assert step["state"]=="sidebar" and step["x"]==150 and step["y"]==86,step
        assert fnd.direct_count==0
        q.schedule.update(read=time.monotonic())
        gate,out=app.sample(test_frame(),5)
        assert gate["state"]=="pending" and not app.commit(out).get("ticket")
        assert fnd.direct_count==1
        # The only permitted exit from an unknown chat is a visible,
        # unique notification center. Never touch a draft or a partial name.
        assert not sc.idle_center(f,geo,app.ocr)
        row(265,sc.TARGETS[3])
        d.rectangle((106,268,125,288),fill="#f0f3f8")
        f.pixels=np.asarray(im)[:,:,::-1].copy()
        recovery=sc.idle_center(f,geo,app.ocr)
        assert recovery and recovery["dest"]==4 and recovery["state"]=="return_center",recovery
        assert not sc.unread_row(f,geo,app.ocr,name,return_center=True)
        paint(d,342,700,"草稿")
        f.pixels=np.asarray(im)[:,:,::-1].copy()
        assert not sc.idle_center(f,geo,app.ocr)
        row(198,name)
        assert not sc.unread_row(f,geo,app.ocr,name)
        assert not sc.unread_row(f,geo,app.ocr,name+"2")
        for _ in range(3):
            fnd.intent=(5,name,"room",False)
            assert fnd.start_visit(5)
            fnd.finish_visit("structure")
            fnd.finish_visit("title")
        now=time.monotonic()
        assert fnd.navigation(now,0)["detail"][0][:3]==[5,"room","structure"]
        assert fnd.blocked(name,now+1799)
        fnd.hints[5]=now
        fnd.cool.clear()
        fnd.last_switch=0
        # Enqueue after the red-dot exercise. Its OCR latency must not decide
        # whether the preceding frame already reserved this binding.
        q.schedule.update(read=now,bindings={"海风纸品":"d"*16})
        offer=dict(group=1)
        fnd.choose(offer)
        assert offer["dest"]==sc.PROBE and offer["query"]=="海风纸品"
        q.job={"id":"live"}
        assert not fnd.start_visit(sc.PROBE)
        offer=dict(group=1)
        fnd.choose(offer)
        assert "dest" not in offer and not fnd.pending_visit
        q.job=None
        assert not fnd.blocked(name,now+1801)
        q.schedule.update(read=time.monotonic(),active=True,bindings={})
        app.finder=sc.Finder(q)
        app.search_state={}
    navigation_checks()
    def badge_probe(label,expected):
        # An unread conversation that is not yet in the directory. Its time
        # label may be inset from the right when the sidebar changes width.
        import types
        im=Image.new("RGB",(480,190),"#f0f3f8")
        d=ImageDraw.Draw(im)
        d.rectangle((75,73,117,114),fill="skyblue")
        d.ellipse((107,69,124,86),fill="#ff594d")
        paint(d,136,81,name)
        d.text((264,104),label,font=ImageFont.truetype(str(font),12),fill="#94989f",anchor="lt")
        px=np.asarray(im)[:,:,::-1].copy()
        probe=sc.Finder(q)
        q.schedule.update(shiftStart=100,now=300,read=time.monotonic(),directory={},rooms=[1,2,3])
        probe.scan(px,types.SimpleNamespace(listing=sc.Box(60,64,310,190)),app.ocr)
        assert name in probe.probes and probe.probes[name][1]
        assert (name in probe.first_badges)==expected,("badge time",label)
        assert not probe.catalog and not signals
        return probe.first_badges
    badge_probe("昨天",False)
    initial_badges=badge_probe("刚刚",True)
    q.schedule.update(rooms=[1,2,3,5],directory={"5":[name,"客户群",1,True,[]]},read=time.monotonic())
    for label,answer in [("联系人","no_section"),("群聊","result")]:
        im=Image.new("RGB",(390,405),"white")
        d=ImageDraw.Draw(im)
        paint(d,91,70,label)
        paint(d,142,115,name)
        paint(d,229,115,"(3)")
        view=np.asarray(im)[:,:,::-1].copy()
        got=sc.confirmed_result(view,app.ocr,name,{})[0]
        assert got==answer,("group proof",label,got)
        assert sc.confirmed_result(view,app.ocr,name+"2",{})[0]!="result"
    for full in ("山水纸品","南山一茶-肆计包装对接群","青山包装-肆计包装下单群"):
        im=Image.new("RGB",(390,405),"white")
        d=ImageDraw.Draw(im)
        paint(d,91,70,"群聊")
        paint(d,142,115,full+" (12)")
        view=np.asarray(im)[:,:,::-1].copy()
        assert sc.confirmed_result(view,app.ocr,full,{})[0]=="result",("full label",len(full))
        assert sc.confirmed_result(view,app.ocr,full[:-1],{})[0]!="result"
    f=test_frame()
    q.schedule.update(read=time.monotonic())
    before=sample(f,5)
    assert before["state"]=="observed" and before["group"]==5
    assert not signals and 5 in app.finder.visited
    # No admin operation or manual activation in the automatic case.
    q.schedule["read"]=time.monotonic()
    sample(f,5)
    assert not signals
    new=test_frame("值班测试")
    sample(new,5)
    assert signals and signals[-1][0]=="dutyNew",("dynamic append",len(signals))
    event=signals[-1][1]
    q.schedule["rows"]["5"]=dict(anchor=event["anchor"],state="待原群回读",due=500)
    task=dict(id="c"*32,room=5,items=[],kind="下班回复",ref="2250",duty=dict(event,group=name,style="standard",phase="night"))
    task["text"]=render(task)
    q.job=task
    q.schedule["read"]=time.monotonic()
    v=sample(new,5)
    assert v["source"]==6
    assert app.action(new,5,"E")["state"]=="blank"
    q.schedule["directory"]["5"]=[name,"客户群",2,True,["新员工"]]
    assert check_draft(app, new, 5)["state"]=="revoked"
    assert not sample(new,5).get("ticket")
    q.job=None
    q.schedule.update(rows={},read=time.monotonic())
    signals.clear()
    for key,until,expected in [("other",30,False),("d"*32,-10,False),("d"*32,100,True)]:
        app.finder=sc.Finder(q)
        app.finder.scanned_window=q.schedule["window"]
        app.finder.first_badges[name]=initial_badges[name] if expected else (key,time.monotonic()+until)
        q.schedule.update(read=time.monotonic())
        sample(new,5)
        assert bool(signals)==expected,("first unread",expected,signals)
        if expected:assert [x[0] for x in signals]==["dutyNew"]


    from learning35 import Learner
    learned=[]
    q.learner=Learner(learned.append)
    q.schedule.update(active=False,window="",read=time.monotonic(),
                      learning35=dict(active=True,revision=2,day=0))
    app.finder=sc.Finder(q)
    signals.clear()
    assert not sample(f,5).get("ticket")
    assert not learned
    for _ in range(2):
        q.schedule.update(read=time.monotonic())
        assert not sample(new,5).get("ticket")
    assert not signals and len(learned)==1 and learned[0]["events"][0][3]=="in",("daytime",len(learned))
    q.schedule.pop("learning35")
    q.learner=None
    # Explicit supplier search works without a sidebar entry. A stale proof or
    # switching the group back to customer must revoke the draft before submit.
    signals.clear()
    probe=sc.Finder(q)
    q.schedule.update(rows={},rooms=[],active=False,directory={},bindings={name:"e"*16},read=time.monotonic())
    offer=dict(group=1)
    probe.choose(offer)
    assert offer["dest"]==sc.PROBE and offer["query"]==name
    probe.proved(name)
    assert q.report.pending[(name,"群聊")][4]=="e"*16
    q.schedule.update(directory={"5":[name,"进货群",3,False,[]]},bindings={},read=time.monotonic())
    app.finder=probe
    job=dict(id="a"*32,room=5,items=[["SJ1098","20","套"]],kind="进货",ref="2266",
             format="简短",supplier=dict(group=name,revision=3),receipt=dict(title="岩味半斤",color="黄色",
             warehouse="百鑫",vendor="青竹包装",pack=20,template=DEFAULT_TEMPLATE,note="",arrival=""))
    job["text"]=render(job)
    q.job=job
    assert job["text"] == "商品：岩味半斤\n颜色：黄色\n进货：1件\n备注：送至百鑫"
    v=sample(f,5)
    assert v["source"]==5 and v["reply"]==job["text"] and not signals
    assert app.action(f,5,"E")["state"]=="blank"
    draft=base.painted(f,job["text"])
    q.schedule["directory"]["5"]=[name,"客户群",4,True,[]]
    assert check_draft(app, draft, 5)["state"]=="revoked"
    assert not sample(f,5).get("ticket")
    q.schedule.update(directory={"5":[name,"进货群",3,False,[]]},read=time.monotonic())
    sample(f,5)
    assert app.action(f,5,"E")["state"]=="blank"
    assert check_draft(app, draft, 5)["state"]=="ready"
    delivered=base.painted(f,job["text"],True)
    assert app.action(delivered,5,"V")["state"]=="received"
    # A second ticket with identical contents must not claim the previous bubble.
    again=dict(job,id="b"*32,ref="2267")
    assert render(again)==job["text"]
    q.job=again
    assert sample(delivered,5)["ticket"]==again["id"]
    assert app.action(delivered,5,"E")["state"]=="blank"
    assert check_draft(app, base.painted(delivered,job["text"]), 5)["state"]=="ready"
    before=q.count
    assert app.action(delivered,5,"V")["state"]=="missing" and q.count==before
    app.offer=None
    app.stage=""
    q.schedule.update(directory={"5":[name,"内部群",4,False,[]]},read=time.monotonic())
    message=dict(id="7"*32,kind="内部通知",room=4,items=[],ref="2207",center31=dict(room=5,group=name,revision=4),
         event=dict(type="sent",vendor="鑫创艺",title="刻度半斤",color="红色",amount="3件",
                    warehouse="百鑫",time="16:25",source="2206",style="厂家优先"))
    message["text"]=render(message)
    q.job=message
    assert not sample(base.frame(1),1).get("ticket")
    v=sample(f,5)
    assert v["source"]==7 and "编号2207" in v["reply"] and v["dest"]==5
    assert app.action(f,5,"E")["state"]=="blank"
    assert check_draft(app, base.painted(f,message["text"]), 5)["state"]=="ready"
    assert app.action(base.painted(f,message["text"],True),5,"V")["state"]=="received"
    report=dict(id="6"*32,kind="进货日报",room=4,items=[],ref="2247",center31=message["center31"],
                report33=dict(day="2026-12-22",sent=8,waiting=1,failed=0,missing=1,mismatch=0,duplicate=0))
    report["text"]=render(report)
    q.job=report
    v=sample(f,5)
    assert v["source"]==7 and "编号2247" in v["reply"] and v["dest"]==5
    assert app.action(f,5,"E")["state"]=="blank"
    assert check_draft(app, base.painted(f,report["text"]), 5)["state"]=="ready"
    assert app.action(base.painted(f,report["text"],True),5,"V")["state"]=="received"
    q.schedule.update(directory={"5":[name,"进货群",5,False,[]]},read=time.monotonic())
    assert not sample(f,5).get("ticket")
    q.job=None


def duty_replay(app,base,q,sample):
    from contract22 import DUTY_TEXT
    signals=[]
    q.call=lambda op,fields:signals.append((op,fields)) or {"ok":True}
    q.job=None
    window="f"*32
    q.schedule=dict(window=window,read=time.monotonic(),rooms=[1],rows={},now=200)
    sample(base.frame(1),1)
    assert not signals
    # A confirmed new append after a long standby retains its duty deadline.
    import scanner25 as sc
    q.report=sc.Reporter()
    q.schedule.update(monitor=True,active=True)
    app.finder=sc.Finder(q)
    app.finder.scanned_window=window
    app.finder.first_badges[sc.TARGETS[0]]=(window,time.monotonic()+60)
    app.watch.visited[1]=time.monotonic()-1850
    f=base.frame(1,"请问还有现货吗？")
    sample(f,1)
    assert signals and signals[0][0]=="dutyNew",("duty baseline",len(signals),app.watch.visited)
    assert 1 not in app.watch.candidate
    x=signals[0][1]
    row=dict(anchor=x["anchor"],state="等待人工",due=500)
    q.schedule["rows"]["1"]=row
    sample(f,1)
    assert len(signals)==1
    q.schedule["now"]=500
    sample(f,1)
    assert signals[-1][0]=="dutyCheck"
    row["state"]="待原群回读"
    for phase in DUTY_TEXT["standard"]:
        task=dict(id="e"*32,room=1,items=[],kind="下班回复",ref="2220",duty=dict(x,phase=phase,style="standard"))
        task["text"]=render(task)
        q.job=task
        q.schedule["read"]=time.monotonic()
        result=sample(f,1)
        assert result.get("source")==6,("no reply",phase,result["readState"])
        assert app.action(f,1,"E")["state"]=="blank"
        state=check_draft(app, base.painted(f,task["text"]), 1)["state"]
        assert state=="ready",("duty draft",phase,state)
        state=app.action(base.painted(f,task["text"],True),1,"V")["state"]
        assert state=="received",("duty echo",phase,state)
    q.job=None
    q.schedule["read"]=time.monotonic()
    sample(base.frame(1,"请问还有现货吗？",answer=True),1)
    assert signals[-1][0]=="dutyStop"
    row.update(state="已回复",alertRef="2215")
    q.schedule.update(read=time.monotonic(),rooms=[1,2,3])
    app.watch.last_move=0.
    n=len(signals)
    current=base.frame(1,"请问还有现货吗？",answer=True)
    result=sample(current,1)
    assert not app.watch.candidate and len(signals)==n
    assert not result.get("dest"),result.get("dest")


def center_test(app,base,q):
    import io,os
    from PIL import Image,ImageDraw,ImageFont
    import numpy as np
    from contract22 import CENTER
    from inspect02 import search_result,search_bar,recover_search,search_box,focused_search,Box
    field=Box(108,22,258,54)
    px=np.full((64,312,3),255,np.uint8)
    assert recover_search(px,app.ocr,field)=="blank" and not search_bar(px,field)
    px[33:45,114:207]=80
    px[38,270:285]=px[31:46,277]=65
    for i in range(8):px[34+i,233+i]=px[34+i,240-i]=100
    from types import SimpleNamespace
    layout=SimpleNamespace(title=Box(316,19,620,54),listing=Box(60,64,306,898))
    field=search_box(px,layout)
    assert field.right-21==237
    # The dense solid mask blocks the glyph detector. The native bar still
    # identifies the search region, independently of recognition of the text.
    assert search_bar(px,field) and recover_search(px,app.ocr,field)==""
    px[41:45,114:207]=255
    assert search_bar(px,field) and recover_search(px,app.ocr,field)=="fixed"
    px[26:50,265:289]=255
    assert not search_bar(px,field) and not focused_search(px,field)
    px[22,90:243]=[255,97,43]
    assert focused_search(px,field)
    f=base.frame(2)
    im=Image.fromarray(f.pixels[:,:,::-1].copy())
    d=ImageDraw.Draw(im)
    d.rectangle((310,5,915,72),fill=(245,247,250))
    fontdir=Path(os.environ["WINDIR"])/"Fonts"
    d.text((326,30),CENTER,font=ImageFont.truetype(str(fontdir/"msyhbd.ttc"),18),fill="black",anchor="lt")
    f=base.adaptive.receive(io.BytesIO(base.encode(np.asarray(im)[:,:,::-1].copy(),96)))
    task=dict(id="f"*32,kind="内部通知",room=4,items=[],ref="2207",event=dict(
        type="sent",vendor="鑫创艺",title="刻度半斤",color="红色",amount="3件",
        warehouse="百鑫",time="16:25",source="2206",style="厂家优先"))
    task["text"]=render(task)
    q.job=task
    gate,out=app.sample(f,4)
    assert gate["state"]=="pending" and app.commit(out)["source"]==5
    assert app.action(f,2,"E")["state"]=="expired"
    assert app.action(f,4,"E")["state"]=="blank"
    assert check_draft(app, base.painted(f,task["text"]), 4)["state"]=="ready"
    assert app.action(base.painted(f,task["text"],True),4,"V")["state"]=="received"
    assert q.count==5
    import flow19
    # Regression for the line containing the two test references and clock.
    after=base.painted(f,task["text"],True)
    rows,away,_,_=flow19.w.read_chat(after.pixels,app.ocr,app.guard(after,4).chat)
    diag={}
    assert not away and flow19.exact_lines(app.ocr,after.pixels,rows[-1].message.box,task["text"],diag=diag)
    assert diag["matched"]==4
    assert flow19.card_echo(app.ocr,after.pixels,app.guard(after,4),task["text"])
    assert not flow19.card_echo(app.ocr,after.pixels,app.guard(after,4),task["text"].replace("2207","2208"))
    marked=after.pixels.copy()
    box=rows[-1].message.box
    marked[box.top+40:box.top+47,box.left-15:box.left-7]=(0,0,255)
    assert not flow19.card_echo(app.ocr,marked,app.guard(after,4),task["text"])
    assert not flow19.exact_lines(app.ocr,after.pixels,rows[-1].message.box,task["text"].replace("2206","2208"))
    assert app.search(f,4,5,"S",None)["state"]=="scope"
    assert app.search(f,4,2,"Q",None)["state"]=="anchor"
    assert app.sample(f,3)[0]["state"]=="title"
    from contract22 import TARGETS
    # Exact match, same-name ambiguity and other target.
    def result(names,first=False):
        im=Image.new("RGB",(390,405),"white")
        d=ImageDraw.Draw(im)
        font=ImageFont.truetype(str(fontdir/"msyh.ttc"),14)
        def write(x,y,s):d.text((x,y),s,font=font,fill="black",anchor="lt")
        write(90,70,"群聊")
        for i,n in enumerate(names):
            write(142,115+i*64,n)
            write(253,115+i*64,"(3)")
        write(142,127+len(names)*64,"进入全局搜索")
        selection={} if first else None
        kind,box=search_result(np.asarray(im)[:,:,::-1].copy(),app.ocr,CENTER,TARGETS,selection)
        if first:
            assert kind=="result" and selection["matches"]==2 and int(box.center[1])==121
        return kind
    assert result([CENTER])=="result",result([CENTER])
    assert result([CENTER,CENTER])=="multiple"
    assert result([CENTER,CENTER],True)=="result"
    assert result([CENTER+"2"])!="result"
    probe=dict(id="b"*32,room=4,items=[],kind="群定位",ref="2208",trial=True,manual="search")
    probe["text"]=render(probe)
    events=[]
    q.grant=lambda task,op:events.append(op) or True
    q.job=probe
    assert not app.commit(out).get("ticket") and events==["found"]
    err=dict(id="c"*32,room=4,items=[],kind="异常提醒",ref="2209",trial=True,manual="fault",
             alert=dict(reason="未找到厂家",product="刻度半斤红色3件",detail="送至百鑫",demo=True))
    err["text"]=render(err)
    q.job=err
    assert app.commit(out)["source"]==5
    assert app.action(f,4,"E")["state"]=="blank"
    assert check_draft(app, base.painted(f,err["text"]), 4)["state"]=="ready"
    assert app.action(base.painted(f,err["text"],True),4,"V")["state"]=="received"
    assert q.count==6 and events==["found","checkTake","take","submit"]
    alert=dict(id="a"*32,room=4,items=[],kind="值班提醒",ref="2215",duty=dict(
        room=1,anchor="f"*32,window="a"*32,style="standard",phase="notice"))
    alert["text"]=render(alert)
    q.job=alert
    assert app.commit(out)["source"]==6
    assert app.action(f,4,"E")["state"]=="blank"
    assert check_draft(app, base.painted(f,alert["text"]), 4)["state"]=="ready","duty notice draft"
    assert app.action(base.painted(f,alert["text"],True),4,"V")["state"]=="received","duty notice receipt"
    assert q.count==7


if __name__ == "__main__":
    if not __debug__:
        raise ValueError()
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(run(Path(tmp))))
