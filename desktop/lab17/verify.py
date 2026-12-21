"""No client, model or web requests. Use the bundled offline Reader15 interpreter."""

import contextlib
import io
import runpy
import sys
import tempfile
from pathlib import Path

base = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path.cwd()))
sys.path.insert(0, str(base / "desktop/sendtest"))
from test_advice import msg
from test_inspect02 import sample, split_search, t

r = runpy.run_path(str(base / "build/Lab17/inspect17.py"))
t.ROUTE = r["ROUTE"]
t.MARKERS = r["MARKERS"]
scan = r["inspect"]
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    reader = t.w.LocalTextRecognizer()
checks = 0


def ok(condition, *message):
    global checks
    if not condition:
        raise AssertionError(message)
    checks += 1


def check(op, i, expected, **kw):
    found = scan(sample(op, i, **kw), reader, op, i)["state"]
    ok(found == expected, (op, i, expected, found, kw))


with tempfile.TemporaryDirectory() as td:
    root = Path(td)
    rooms = r["Rooms"](reader, root / "archive", root, None)
    for i in range(9):
        g = (i + 2) % 3 + 1
        ok(t.ROUTE[i] == g and t.MARKERS[i] == "北极星发送测试" + str(38 + i))
        ok(r["allowed"]("D", i) and not r["allowed"]("L", i))
        marker = msg(t.MARKERS[i], "OUTBOUND")
        ok(not r["echo"](marker, g, root))
        (root / (str(38 + i) + "-a-attempt.stamp")).touch()
        ok(r["echo"](marker, g, root) == 38 + i)
        ok(not r["echo"](marker, 1 + g % 3, root))
        ok(not r["echo"](msg(t.MARKERS[i]), g, root))
    for g in (3, 1, 2):
        f = sample("E", (g % 3), wrong=g)
        gate, out = rooms.sample(f, g)
        ok(gate["state"] == "pending", gate)
        z = rooms.commit(out)
        ok(z["group"] == g and z["state"] == "observed", z)
        gate, out = rooms.sample(f, g)
        z = rooms.commit(out)
        ok(z["fresh"] == 0 and not z["gap"], z)
        ok(rooms.sample(f, g % 3 + 1)[0]["state"] == "title")
        ok(rooms.sample(sample("E", 0, wrong=g, body="已有客户草稿"), g)[0]["state"] == "busy")
    print("baseline and archive", checks, flush=True)
    for i in range(9):
        check("D", i, "ready")
        check("V", i, "bubble")
        check("D", i, "draft", body=t.MARKERS[(i + 1) % 9])
        check("V", i, "failed", alert=True)
        check("E", i, "existing", out=t.MARKERS[i])
        check("D", i, "title", wrong=1 + t.ROUTE[i] % 3)
        print("slot", i + 38, checks, flush=True)
    for i in range(9, 256):
        for op in "DEV":
            ok(not r["allowed"](op, i))
    for a in (1, 2, 3):
        for b in (1, 2, 3):
            off = 12 + 6 * ((a - 1) * 3 + b - 1)
            if a == b:
                ok(not r["allowed"]("L", off + 1))
                continue
            i = off + 1
            ok(r["allowed"]("L", i) and not r["allowed"]("Q", i))
            check("L", i, "label")
            j = off + 4
            ok(r["allowed"]("Q", j) and not r["allowed"]("L", j))
            state = {}
            ok(scan(sample("F", j), reader, "F", j, state)["state"] == "search_focus")
            frame, panel = split_search(j)
            ok(scan(frame, reader, "Q", j, state, panel)["state"] == "result")
            ok(scan(frame, reader, "Q", j, state, panel)["state"] == "anchor")
            for kwargs in [{"heading": "联系人"}, {"results": [t.NAMES[b - 1]] * 2}]:
                frame, panel = split_search(j, **kwargs)
                ok(scan(frame, reader, "K", j, state)["state"] == "query_visible")
                ok(scan(frame, reader, "Q", j, state, panel)["state"] != "result")
            print("navigation", a, b, checks, flush=True)
print("passed", checks)
