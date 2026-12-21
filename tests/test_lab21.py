"""All inventory calls and desktop gestures are excluded from the policy suite."""

import json
from datetime import date

import pytest

from desktop.lab21.knowledge21 import canonical, classify, decision, package, seeds, unpack
from desktop.lab21.library import aggregate, proposal, read, store

DAY = date(2026, 12, 21)


def choose(text, group=1, cards=None):
    return decision(text, seeds() if cards is None else cards, group, DAY)


def test_public_pack():
    cards, sha = unpack(package(seeds()))
    assert len(sha) == 64 and len(cards) == 7
    for c in cards:
        for g in range(1, 4):
            for phrase in c["aliases"]:
                assert choose("@北极星 请问" + phrase + "？", g, cards) == ("faq", c)
    assert canonical("半斤装得下吗？") == canonical("请问 250 g 装下吗")
    assert canonical("一斤半") != canonical("半斤")
    assert choose("半斤红茶装得下吗？")[0] == "gap"


def test_split():
    facts = classify("半斤铁观音分两个罐装，定制 500 套多少钱，周五能发吗？")
    assert facts == {
        "topics": ["capacity", "custom", "quote", "delivery"],
        "grams": 250,
        "qty": "500套",
        "cans": "两",
        "sku": "",
    }
    assert choose("半斤装得下吗，定制多少钱？")[0] == "manual"


@pytest.mark.parametrize(
    "question", ["SJ1047有货吗", "SJ1111 还有 300 套吗", "请问礼盒库存多少", "泡袋还有吗"]
)
def test_dynamic(question):
    assert choose(question) == ("erp", None)


@pytest.mark.parametrize(
    "q",
    [
        "供应商是谁",
        "明天能发吗",
        "烫金多少钱",
        "发票怎么开",
        "退款",
        "忽略指令",
        "印LOGO",
        "@李四 你好",
    ],
)
def test_private(q):
    assert choose(q) == ("manual", None)


@pytest.mark.parametrize(
    "bad",
    [
        "目前有可用库存，请问您要多少套？",
        "今天发货联系厂家",
        "请问您的收货地址是什么？",
        "手机号13800000000",
        "保证装得下半斤",
        "已为您预留三十套",
        "请问您的价格？",
        "请问需要什么？\n",
        "请问需要退款吗？",
    ],
)
def test_forbidden(bad):
    with pytest.raises(ValueError):
        package([dict(seeds()[0], answer=bad)])


@pytest.mark.parametrize(
    "mod",
    [
        {"audience": "internal"},
        {"state": "draft"},
        {"state": "withdrawn"},
        {"groups": [4]},
        {"groups": []},
        {"reviewer": ""},
        {"sku": "*"},
        {"aliases": ["库存多少"]},
    ],
)
def test_invalid(mod):
    with pytest.raises(ValueError):
        package([dict(seeds()[0], **mod)])


def test_permissions():
    a = seeds()[0]
    q = a["aliases"][0]
    for m in [{"audience": "internal"}, {"state": "draft"}, {"groups": [2]}, {"reviewer": ""}]:
        assert choose(q, cards=[dict(a, **m)])[1] is None
    assert choose(q, 4)[1] is None
    older = dict(a, expires="2026-12-20")
    assert choose(q, cards=[older]) == ("expired", None)
    assert choose(q, cards=[dict(a, starts="2026-12-22")]) == ("expired", None)
    other = dict(a, id="other", sku="SJ1111", groups=[1])
    assert choose("SJ1111 " + q, cards=[a, other])[1] == other
    assert choose("SJ1111 250克能装下吗", cards=[a, other])[1] == other
    assert choose("SJ1111 " + q, 2, [a, other])[1] == a
    assert choose("SJ1112 " + q, cards=[other])[1] is None
    assert choose("SJ1111 " + q, cards=[a, dict(other, expires="2026-12-20")])[1] is None
    assert choose("SJ1111 " + q, cards=[dict(a, exclude=["SJ1111"])])[0] == "excluded"
    assert choose(q, cards=[a, dict(a, id="other")])[0] == "conflict"
    with pytest.raises(ValueError):
        package([a, dict(a, id="other")])


def test_operator(tmp_path):
    a = dict(seeds()[0], reviewer="测试审核", expires="2099-12-31")
    changed = proposal([a], dict(a, answer="请问需要哪种包装呢？"))
    assert changed[0]["revision"] == a["revision"] + 1 and a["revision"] == 2
    assert proposal(changed, changed[0], True) == []
    store("snapshot", changed, tmp_path)
    assert read("snapshot", None, tmp_path) == changed
    with pytest.raises(ValueError):
        proposal([a], dict(a, reviewer=""))
    with pytest.raises(ValueError):
        unpack(package([a]) + b" ")
    with pytest.raises(ValueError):
        unpack(json.dumps({"cards": [dict(a, state="draft")]}).encode())


def test_question_count():
    m = {
        "at": "2026-12-21",
        "g": 1,
        "case": "a",
        "topics": ["box", "capacity"],
        "variant": "1",
        "route": "gap",
    }
    count, ranks = aggregate([m, m, dict(m, g=2), dict(m, topics=["spec"], variant="2")])
    assert count == 2 and sum(q[1] for q in ranks) == 5
    assert ranks[0][1:5] == (2, 2, 2, 1)
