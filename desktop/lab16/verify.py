"""Marker gate integration. Generated pixels only, no WXWork process."""

import contextlib
import io
import runpy
import sys
from pathlib import Path

src = Path(__file__).resolve().parents[1] / "sendtest"
sys.path.insert(0, str(src))
import numpy as np
from test_inspect02 import sample, split_search, t

lab = runpy.run_path(str(src / "inspect02.py"), init_globals={"LAB16": True})
t.MARKERS = lab["MARKERS"]
t.ROUTE = lab["ROUTE"]
scan = lab["inspect"]
composer = lab["composer"]
assert len(t.ROUTE) == 36 and len(set(t.MARKERS[:30])) == 30
assert all(t.MARKERS[i] == f"北极星发送测试{8 + i:02d}" for i in range(30))
assert t.MARKERS[30:] == ("北极星草稿测试88",) * 6
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    reader = t.w.LocalTextRecognizer()
errors = []
for i in range(31):
    for op, want in (("D", "ready"), ("V", "bubble")):
        if i == 30 and op == "V":
            continue
        f = sample(op, i)
        geo, _ = t.adaptive.locate(f.pixels)
        actual = (
            composer(f.pixels, geo, reader, t.MARKERS[i])[0]
            if op == "D"
            else t.outgoing(f.pixels, geo, reader, t.MARKERS[i])[0]
        )
        if actual != want:
            errors.append((op, i, actual))
    if i % 5 == 4:
        print("verified", i + 1, "errors", errors, flush=True)
for i in (6, 7, 8, 27, 28, 29, 30, 33):
    if i % 6 < 3:
        assert scan(sample("L", i), reader, "L", i)["state"] == "label"
    else:
        state = {}
        assert scan(sample("F", i), reader, "F", i, state)["state"] == "search_focus"
        frame, popup = split_search(i)
        assert scan(frame, reader, "Q", i, state, popup)["state"] == "result"
for i in range(30):
    assert t.ROUTE[i] == (2, 3, 1)[i % 3]
assert not errors, errors
print("30 fixed messages, 1 draft, all routes verified")
negative = 0
for i in (7, 29, 30):
    for wrong in (
        t.MARKERS[i - 1],
        t.MARKERS[i] + "1",
        t.MARKERS[i] + "\n备注",
        t.MARKERS[i][:-1],
        "私人草稿",
    ):
        assert scan(sample("D", i, body=wrong), reader, "D", i)["state"] != "ready", (i, wrong)
        negative += 1
    for op, fields in [
        ("D", {"wrong": t.ROUTE[i - 1]}),
        ("D", {"with_button": False}),
        ("V", {"alert": True}),
        ("V", {"out": t.MARKERS[i - 1]}),
        ("E", {"out": t.MARKERS[i]}),
        ("E", {"body": "暂存"}),
    ]:
        assert scan(sample(op, i, **fields), reader, op, i)["state"] not in (
            "ready",
            "bubble",
            "blank",
        )
        negative += 1
    # A one-pixel cursor following the full text must not count as digit 1.
    f = sample("D", i)
    crop = f.pixels[692:718, 334:566]
    end = int(np.flatnonzero((crop.min(2) < 220).any(axis=0))[-1])
    crop[1:22, end + 2] = 0
    assert scan(f, reader, "D", i)["state"] == "ready", ("caret", i)
for i in (9, 10, 11):
    group = t.NAMES[t.ROUTE[i] - 1]
    probe = {}
    assert scan(sample("F", i), reader, "F", i, probe)["state"] == "search_focus"
    frame, popup = split_search(i, query=group + "9")
    assert scan(frame, reader, "Q", i, probe, popup)["state"] == "result"
    for opts in [
        {"heading": "联系人"},
        {"results": [group, group]},
        {"results": [group + "9"]},
        {"heading": "聊天记录"},
    ]:
        probe = {}
        assert scan(sample("F", i), reader, "F", i, probe)["state"] == "search_focus"
        frame, popup = split_search(i, **opts)
        assert scan(frame, reader, "Q", i, probe, popup)["state"] != "result", (i, opts)
        negative += 1
print("blocked unsafe cases", negative, "and passed 3 caret probes")

for i in (9, 10, 11):
    probe = {}
    frame, popup = split_search(i)
    assert scan(frame, reader, "K", i, probe)["state"] == "query_visible"
    assert scan(frame, reader, "Q", i, probe, popup)["state"] == "result"
    assert scan(frame, reader, "Q", i, probe, popup)["state"] == "anchor"
    wrong, _ = split_search(i, query="北极星测试群92")
    assert scan(wrong, reader, "K", i, {})["state"] != "query_visible"
fast = lab["DryReader"](reader)
for i in (30, 31, 32, 33, 34, 35):
    for _ in range(2):
        assert scan(sample("E", i), fast, "E", i)["state"] == "blank"
        assert scan(sample("D", i), fast, "D", i)["state"] == "ready"
        assert scan(sample("D", i, body="北极星草稿测试89"), fast, "D", i)["state"] == "draft"
        assert scan(sample("E", i, wrong=t.ROUTE[i - 1]), fast, "E", i)["state"] == "title"
print("12 query checkpoint checks and 48 dry reader checks passed")
