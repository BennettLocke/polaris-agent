"""Exercise the station's real decision and preview modules with in-memory fixtures only."""

import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
import advice as a
import rehearsal as r
from integrated import History, Registry
from test_advice import msg
from test_continuity import SIZE, rows
from test_rehearsal import ITEMS, Fake, question

NAMES = ["北极星测试群", "北极星测试群2", "北极星测试群3"]


def races():
    n = 0
    for step in range(1, 501):
        staff = ("客服甲",)
        now = step * 601
        states = [
            a.advance(None, [msg("@北极星 请问SJ0011有货吗？")], now, 5),
            a.advance(None, [msg("SJ0012 有现货吗？")], now, 5),
            a.advance(None, [msg("@北极星 查询退款进度")], now, 5),
        ]
        assert [s["code"] for s in states] == [a.MENTION, a.WAIT, a.MANUAL]
        assert a.snapshot(states[0], now, False)["judge"] == a.REVISIT
        assert a.advance(states[1], [], now + 299, 5, tick=True)["code"] == a.WAIT
        assert a.advance(states[1], [], now + 300, 5, tick=True)["code"] == a.DUE
        assert (
            a.advance(states[1], [msg("我接手了", who=staff[0])], now + 300, 5, staff, tick=True)[
                "code"
            ]
            == a.ANSWERED
        )
        assert (
            a.advance(states[1], [msg("我接手了", "OUTBOUND")], now + 300, 5, tick=True)["timeouts"]
            == 0
        )
        assert (
            a.advance(states[1], [msg("已处理", who="客服甲乙")], now + 300, 5, staff, tick=True)[
                "code"
            ]
            == a.DUE
        )
        assert a.advance(states[0], [], now, 5, uncertain=True)["code"] == a.REVIEW
        for kind in ("IMAGE", "FILE", "COMPLEX_CANDIDATE"):
            assert a.advance(None, [msg("@北极星 有货吗", kind=kind)], now, 5)["code"] == a.QUIET
        assert a.advance(None, [msg("产品说明" * 400 + "请问有货吗")], now, 5)["code"] == a.WAIT
        n += 12
    return n


def products():
    catalog = r.Catalog(ITEMS)
    for qty in (1, 25, 100, 300, 950):
        item = r.plan([question(f"SJ0011还有{qty}套吗？")], catalog)
        assert item and (item["sku"], item["qty"], item["unit"]) == ("SJ0011", qty, "套"), item
    assert r.plan([question("SJ0011 有货吗？"), question("那红色呢？")], catalog)["sku"] == "SJ0012"
    assert (
        r.plan([question("SJ0011 有货吗？"), question("那红色呢？", "乙")], catalog)["sku"]
        != "SJ0012"
    )
    for issue in (TimeoutError(), ConnectionError(), ValueError(), OSError()):

        class Failed(Fake):
            def draft(self, exc=issue, **kwargs):
                raise exc

        entry = {"key": "b" * 32}
        r.Session(Failed()).work(entry, [question("SJ0011有货吗")], "mention")
        assert "card" not in entry and entry["result"][1] == {"pState": 3}
    return 11


def overlap():
    started = threading.Event()
    finish = threading.Event()
    finished = threading.Event()

    class Waiting(Fake):
        def draft(self, **kwargs):
            if kwargs.get("sku") == "SJ0011":
                started.set()
                if not finish.wait(5):
                    raise TimeoutError
                finished.set()
            return super().draft(**kwargs)

    with tempfile.TemporaryDirectory() as base:
        reg = Registry(NAMES, (1, 2, 3))
        hist = History(Path(base), reg, 5)
        link = Waiting()
        service = r.Session(link)
        pages = {i: rows("历史", "消息") for i in (1, 2, 3)}
        for i, page in pages.items():
            hist.accept(i, page, "base", SIZE)

        def see(i, item=None):
            if item:
                item.message.box = rows("测试", top=95 + len(pages[i]) * 72)[0].message.box
                pages[i].append(item)
            state = "append" if item else "same"
            counts = hist.accept(i, pages[i], state, SIZE)
            return service.step(hist, i, counts, state)[1]

        try:
            see(1, msg("@北极星 SJ0011有货吗？"))
            assert started.wait(3)
            see(2, msg("@北极星 SJ0012有货吗？"))
            see(3, msg("有货吗？"))
            for _ in range(50):
                if see(2).get("pReady"):
                    break
                time.sleep(0.02)
            assert service.jobs[2]["card"]["sku"] == "SJ0012"
            assert not see(1, msg("已接手", "OUTBOUND")).get("pReady")
        finally:
            finish.set()
        assert finished.wait(2)
        for _ in range(3):
            assert not see(1).get("pReady")
            assert not see(3).get("pReady")
            assert see(2).get("pReady")
        assert list(service.jobs) == [2]
        assert len(link.calls) == 2
        assert "有货吗" not in str(link.calls)
    return True


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions disabled")
    summary = {"rules": races(), "products": products(), "slowResponseCancelled": overlap()}
    suite = unittest.defaultTestLoader.loadTestsFromNames(
        [
            "test_advice",
            "test_continuity",
            "test_rehearsal",
            "test_v15",
            "test_groups",
            "test_recovery",
            "test_adaptive",
            "test_integrated",
            "test_accuracy",
            "test_bench151",
        ]
    )
    result = unittest.TextTestRunner(verbosity=0).run(suite)
    ok = result.wasSuccessful() and not result.skipped and result.testsRun >= 117
    print(
        json.dumps(
            {**summary, "regression": result.testsRun, "skipped": len(result.skipped), "ok": ok}
        )
    )
    raise SystemExit(int(not ok))
