"""Replay synthetic questions through the same reader. Never touches the client."""

import io
import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path.cwd())]
real = sys.argv[1:] == ["--erp"]
if real:
    from preview_link import connect

    link = connect()
import numpy as np
from advice import ANSWERED, MENTION, REVIEW
from flow18 import NAMES, Advisor, Live, Timeline, adaptive, w
from groups import Registry
from PIL import Image, ImageDraw, ImageFont
from rehearsal import STOCKS
from test_adaptive import encode
from test_advice import msg
from test_continuity import SIZE
from test_rehearsal import Fake
from verify_groups import image


def frame(g, question=None, answer=False, draft=False, staff=False):
    pixels = image(g, [n for n in range(1, 4) if g != n]).pixels
    im = Image.fromarray(pixels[:, :, ::-1].copy())
    d = ImageDraw.Draw(im)
    font = Path(os.environ["WINDIR"]) / "Fonts/msyh.ttc"

    def text(x, y, label, size=15):
        d.text((x, y), label, font=ImageFont.truetype(str(font), size), anchor="lt", fill="black")

    d.rectangle((311, 82, 917, 649), fill=(245, 247, 250))
    d.rectangle((332, 687, 893, 805), fill="white")
    if draft:
        text(340, 697, "保留我的草稿")
    for j, label in enumerate(
        ["样品收到", "已确认包装", "谢谢"]
        + ([question] if question else [])
        + (["我来接手"] if answer else [])
    ):
        y = 125 + j * 88
        right = answer and j == 4 and not staff
        x = 795 if right else 326
        if not right:
            text(x, y - 22, "测试员工" if staff and j == 4 else "测试顾客", 12)
        color = "#cae8ff" if right else "#e4e7eb"
        width = 314 if j == 3 else 104
        d.rounded_rectangle((x, y, x + width, y + 34), 6, fill=color)
        if j == 3:
            d.rounded_rectangle((x + 10, y + 6, x + 79, y + 27), 3, fill="#c3d5e7")
            text(x + 14, y + 10, "@北极星")
            text(x + 85, y + 10, label)
        else:
            text(x + 10, y + 10, label)
    return adaptive.receive(io.BytesIO(encode(np.asarray(im)[:, :, ::-1].copy(), 96)))


def test_recovery(path):
    r = Registry(NAMES, (1, 2, 3))

    def observe(h, g, items, state="append"):
        for j, item in enumerate(items):
            y = 95 + j * 72
            item.message.box = w.Box(326, y, 526, y + 36)
            if not hasattr(item.message, "status"):
                item.message.status = ""
        return h.observe(g, items, state, SIZE, [("", "") for x in items], True)

    hist = Timeline(path, r)
    base = [msg(s) for s in ("样品寄出", "请查收", "谢谢")]
    for g in (1, 2, 3):
        observe(hist, g, base, "base")
    hist = Timeline(path, r)
    new = base + [msg("@北极星 请问有货吗")]
    for g in (1, 2):
        assert observe(hist, g, new, "base").get("checking")
    for g in (1, 2):
        v = observe(hist, g, new, "idle")
        assert v["fresh"] == 1 and hist.meta["resumeFresh"] and v["judge" + str(g)] == MENTION, v
        assert not observe(hist, g, new, "idle")["fresh"]
    manual = new + [msg("收到", "OUTBOUND")]
    observe(hist, 1, manual)
    v = observe(hist, 1, manual)
    assert v["judge1"] == ANSWERED and v["human1"] == 1
    v = observe(hist, 2, new, "same")
    assert v["judge2"] == MENTION
    other = [msg("无锚点"), msg("@北极星 查询库存")]
    observe(hist, 3, other)
    v = observe(hist, 3, other)
    assert v["lost"] and not v["fresh"] and v["judge3"] == REVIEW
    s = hist.stores[2]
    assert s.backfill(3, base + [msg("中间消息")]) == 1
    assert s.data["groups"]["3"]["holes"] == 0
    assert s.backfill(3, base + [msg("中间消息")]) == 0
    hist = Timeline(path, r)
    hist.last[1] = int(time.time()) - 360
    stale = manual + [msg("@北极星 SJ1111 有货吗？")]
    observe(hist, 1, stale)
    v = observe(hist, 1, stale)
    assert not v["fresh"] and v["judge1"] == REVIEW
    return True


def test_deadline(path):
    from unittest.mock import patch

    from advice import DUE, WAIT

    root = Timeline(path, Registry(NAMES, (1, 2, 3)))
    start = int(time.time())

    def see(g, page, state, t):
        with patch("time.time", return_value=start + t):
            rows = []
            for i, text in enumerate(page):
                x = msg(text, "OUTBOUND" if text == "我接手" else "INBOUND")
                x.message.box = w.Box(326, 95 + i * 72, 526, 131 + i * 72)
                x.message.status = ""
                rows.append(x)
            return root.observe(g, rows, state, SIZE, [("", "")] * len(rows), True)

    page = ["今天好", "已收到", "谢谢"]
    customer = page + ["SJ0011 还有300套吗？"]
    for g in (1, 2):
        see(g, page, "base", 0)
        assert see(g, customer, "append", 10)["checking"]
        assert see(g, customer, "idle", 10)["judge" + str(g)] == WAIT
        assert see(g, customer, "idle", 309)["judge" + str(g)] == WAIT
    due = see(1, customer, "idle", 310)
    assert due["judge1"] == DUE and due["dueHits1"] == 1, (due["judge1"], due["dueHits1"])
    assert see(1, customer, "idle", 330)["dueHits1"] == 1
    takeover = customer + ["我接手"]
    assert see(2, takeover, "append", 310)["checking"]
    seen = see(2, takeover, "idle", 311)
    assert seen["judge2"] == ANSWERED and seen["dueHits2"] == 0
    return True


def test_jobs(path):
    from threading import Event

    from advice import MANUAL
    from test_continuity import rows

    block, release, done = Event(), Event(), Event()

    class Relay(Fake):
        def __init__(self):
            super().__init__()
            self.attempts = 0

        def draft(self, **params):
            if params["sku"] == "SJ0011":
                block.set()
                assert release.wait(4)
                done.set()
            elif params["sku"] == "SJ0012":
                self.attempts += 1
                if self.attempts < 3:
                    raise TimeoutError()
            return super().draft(**params)

    gateway = Relay()
    service = Advisor(gateway)
    hist = Timeline(path, Registry(NAMES, (1, 2, 3)))
    pages = {g: rows("欢迎", "今天好", "已到货") for g in (1, 2, 3)}
    for g, initial in pages.items():
        hist.accept(g, initial, "base", SIZE)

    def see(g, x=None):
        if x:
            x.message.status = ""
            x.message.box = rows("测试", top=95 + len(pages[g]) * 72)[0].message.box
            pages[g].append(x)
        state = "append" if x else "same"
        report = hist.accept(g, pages[g], state, SIZE)
        _, facts = service.step(hist, g, report, state, pages[g])
        return report["judge" + str(g)], facts["pState"]

    def until(g, state):
        for _ in range(40):
            if see(g)[1] == state:
                return
            time.sleep(0.04)
        raise AssertionError("preview transition")

    try:
        assert see(1, msg("@北极星 SJ0011有货吗？")) == (MENTION, 1)
        assert block.wait(2)
        see(2, msg("@北极星 SJ0012有货吗？"))
        until(2, 3)
        assert gateway.attempts == 1
        for tries in (1, 2):
            # Accelerate each backoff by adjusting only the fake request clock.
            service.jobs[2]["start"] -= 31
            see(2)
            until(2, 3 if tries == 1 else 2)
        assert gateway.attempts == 3 and service.info["retry"] == 2
        assert see(3, msg("@北极星 请帮我退款")) == (MANUAL, 0)
        assert see(1, msg("我来解决", "OUTBOUND")) == (ANSWERED, 0)
        assert service.info["withdrawn"]
    finally:
        release.set()
    assert done.wait(2)
    assert see(1) == (ANSWERED, 0) and 1 not in service.jobs
    assert see(2) == (MENTION, 2)
    assert see(2, msg("我也要", who="另一位客户"))[1] == 4
    assert see(2)[1] == 4 and 2 not in service.jobs
    assert see(3)[1] == 0 and gateway.attempts == 3
    return True


def test_flow(path, gateway):
    ocr = w.LocalTextRecognizer()
    app = Live(ocr, path, gateway)
    app.history.stores[0].staff = ("测试员工",)

    def capture(f, g):
        for _ in range(3):
            gate, out = app.sample(f, g)
            assert gate["state"] == "pending", gate
            value = app.commit(out)
            if value["readState"] != "checking":
                return value
        raise AssertionError("unstable")

    for g in (1, 2, 3):
        f = frame(g)
        val = capture(f, g)
        assert val["visible"] == 3 and val["fresh"] == 0 and val["preview"] == 0, val
        assert app.label(f, g, 1 + g % 3)["state"] == "label"
    # A badge without a new bubble requires one fresh OCR pass. No fabricated entry.
    _, obs = app.sample(frame(1), 1)
    obs["badge"] = 2
    app.commit(obs)
    assert app.history.badges[2] == 1
    flagged = capture(frame(2), 2)
    assert flagged["badgeCheck"] == 3 and not flagged["fresh"] and not flagged["suggestion"]
    assert app.sample(frame(1, draft=True), 1)[0]["state"] == "busy"
    assert app.sample(frame(2), 1)[0]["state"] == "title"
    text = "SJ1111 还有300套吗？" if real else "SJ0011 还有300套吗？"
    active = frame(1, text)
    start = time.monotonic()
    first = capture(active, 1)
    assert first["fresh"] == 1 and first["judge"] == MENTION, first
    final = first
    for _ in range(80):
        if final["preview"] != 1:
            break
        time.sleep(0.25)
        final = capture(active, 1)
    assert final["preview"] == 2 and final["suggestion"] and final["sku"] == text[:6], final
    stock = STOCKS[final["stock"] - 1]
    assert not real or stock in ("short", "enough", "zero", "unit"), stock
    elapsed = round(time.monotonic() - start, 2)
    other = capture(frame(2), 2)
    assert other["preview"] == 4 and other["badgeCheck"] == 3 and not other["suggestion"]
    assert not capture(frame(3), 3)["preview"]
    assert not capture(active, 1)["fresh"]
    handled = capture(frame(1, text, True, staff=True), 1)
    assert (
        handled["judge"] == ANSWERED
        and handled["staff"] == 1
        and handled["withdrawn"] == 1
        and not handled["suggestion"]
    ), handled
    assert capture(active, 1)["preview"] != 2
    app.preview = Advisor(Fake())
    two = frame(2, "SJ0011 还有300套吗？")
    second = capture(two, 2)
    assert second["judge"] == MENTION and second["badgeCheck"] == 0 and second["fresh"] == 1
    for _ in range(10):
        if second["preview"] == 2:
            break
        time.sleep(0.1)
        second = capture(two, 2)
    assert second["preview"] == 2
    right = capture(frame(2, "SJ0011 还有300套吗？", True), 2)
    assert (
        right["right"] == 1
        and right["judge"] == ANSWERED
        and right["withdrawn"] == 1
        and not right["suggestion"]
    ), right
    return {
        "ok": True,
        "rightWithdrawal": True,
        "badgeRecheck": True,
        "group": 1,
        "question": True,
        "sku": final["sku"],
        "stock": stock,
        "source": final["source"],
        "latencyMs": final["latency"],
        "seconds": elapsed,
        "draft": True,
        "staffWithdrawal": True,
        "otherGroupClean": True,
        "sendCount": 0,
    }


if __name__ == "__main__":
    if not __debug__ or sys.argv[1:] not in ([], ["--erp"]):
        raise RuntimeError("mode")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        result = {
            "restore": test_recovery(root / "recovery"),
            "deadline": test_deadline(root / "deadline"),
            "lateCancellationAndRetries": test_jobs(root / "jobs"),
        }
        print("restore ok", flush=True)
        result.update(test_flow(root / "flow", link if real else Fake()))
        print(json.dumps(result, ensure_ascii=True))
