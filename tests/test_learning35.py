"""Synthetic observation streams do not have any enterprise messaging capabilities."""
from types import SimpleNamespace

import pytest

from desktop.lab22.learning35 import Learner

POLICY=["观察样例","客户群",1,True,[]]
DAY=dict(now=1000,learning35=dict(active=True,day=0,revision=0),active=False,monitor=True)


def text(content,direction="INBOUND",name="样例客户",score=.99,kind="TEXT",status="ok"):
    m=SimpleNamespace(text=content,sender_name=name,direction=direction,kind=kind,status=status)
    return SimpleNamespace(message=m,source="label",score=score)


def show(reader,rows,policy=POLICY,g=5,s=DAY,seed=False,uncertain=False):
    for _ in range(3):
        reader.observe(s,policy,g,rows,uncertain,seed)


def test_baseline_ignored_repeated_text_and_scroll_dedup():
    messages=[]
    reader=Learner(messages.append)
    base=[text("旧消息"),text("确认过的聊天")]
    show(reader,base)
    assert not messages
    assert reader.observe(DAY,POLICY,5,base+[text("短暂识别错误")],False)
    page=base+[text("还有货吗？")]*2
    show(reader,page)
    show(reader,page[1:]+[text("稍等","OUTBOUND")])
    assert [x["events"][0][3:] for x in messages]==[
        ["in","样例客户","还有货吗？"],["in","样例客户","还有货吗？"],["out","","稍等"]]
    assert len({x["events"][0][0] for x in messages})==3
    assert len({x["events"][0][1] for x in messages})==1
    assert all("op" not in x and "id" not in x and "ticket" not in x for x in messages)


@pytest.mark.parametrize("s,mode,g",[(DAY,"进货群",5),(DAY,"内部群",7),(DAY,"客户群",4),
    (DAY,"客户群",1),(dict(DAY,active=True),"客户群",5),(dict(DAY,monitor=False),"客户群",6)])
def test_never_learn_outside_eligible_group(s,mode,g):
    messages=[]
    show(Learner(messages.append),[text("不能收集")],["其他",mode,1,True,[]],g,s,seed=True)
    assert not messages


@pytest.mark.parametrize("invalid",[text("图内文字",kind="IMAGE"),text("姓名不清",score=.2),
    text("不能确认",status="OCR_PARTIAL"),text("方向不清","UNKNOWN"),text("很"*1500)])
def test_uncertain_row_breaks_pair_without_body(invalid):
    events=[]
    reader=Learner(events.append)
    show(reader,[text("旧")])
    show(reader,[text("旧"),invalid])
    assert events[0]["events"][0][3:]==["gap","",""]


def test_room_and_revision_isolation_and_fresh_badge():
    events=[]
    reader=Learner(events.append)
    show(reader,[text("旧"),text("新")],seed=True)
    show(reader,[text("旧"),text("新")],g=7)
    show(reader,[text("新"),text("名单变更")],s=dict(DAY,learning35=dict(active=True,day=0,revision=1)))
    assert len(events)==1 and events[0]["events"][0][-1]=="新"
    show(reader,[text("无重合")],g=7)
    assert events[-1]["events"][0][3:]==["gap","",""]
