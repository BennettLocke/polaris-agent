"""Extra half of the fixed-route reader, concatenated after inspect02.py."""

import contextlib
import io
import json
import os
import sys
from pathlib import Path

if "inspect" not in globals():
    # Injected by build.ps1 in the same namespace as the sealed route.
    from inspect02 import NAMES, Box, Registry, adaptive, composer, inspect, single, w

    lab_relay = None
from integrated import History
from rehearsal import Session

ROUTE = [(i + 2) % 3 + 1 for i in range(9)] + [0] * 57
MARKERS = [f"北极星发送测试{38 + i:02d}" for i in range(9)] + [""] * 57
for a in (1, 2, 3):
    for b in (1, 2, 3):
        for shift in (1, 4):
            slot = 12 + 6 * ((a - 1) * 3 + b - 1) + shift
            if a != b:
                ROUTE[slot - 1 : slot + 1] = [a, b]
                MARKERS[slot] = "北极星草稿测试88"


def allowed(op, i):
    if op in ("E", "D", "V"):
        return 0 <= i < 9
    if i < 12 or i >= 66 or not MARKERS[i]:
        return False
    return op == "L" if i % 6 == 1 else op in ("S", "F", "K", "Q")


def echo(row, g, ledger):
    m = row.message
    if m.direction != "OUTBOUND" or m.kind != "TEXT":
        return None
    text = w.clean(m.text or "")
    for i in range(9):
        if (
            ROUTE[i] == g
            and text == MARKERS[i]
            and (ledger / (str(i + 38) + "-a-attempt.stamp")).is_file()
        ):
            return i + 38
    return None


def report(payload):
    sys.stdout.write(json.dumps(payload, ensure_ascii=True, separators=(",", ":")) + "\n")
    sys.stdout.flush()


class Rooms:
    def __init__(self, ocr, root, ledger, relay):
        self.ocr = ocr
        self.ledger = ledger
        self.root = root
        self.registry = Registry(NAMES, (1, 2, 3))
        config = root.parent / "Reader-v08"
        if (config / "groups.dat").exists():
            source = Registry.load(config)
            if tuple(source.names[:3]) != tuple(NAMES) or not {1, 2, 3}.issubset(source.enabled):
                raise ValueError("test group mismatch")
            self.registry.staff = {g: source.staff.get(g, ()) for g in (1, 2, 3)}
        root.mkdir(exist_ok=True, parents=True)
        self.history = History(root, self.registry, 5)
        self.preview = Session(relay)
        self.readers = {g: adaptive.Adaptive(ocr, self.registry) for g in (1, 2, 3)}

    def sample(self, frame, expected):
        px = frame.pixels
        geo, mask = adaptive.locate(px)
        if not geo or mask != 15 or frame.dpi != 96:
            return {"state": "layout"}, None
        names = self.ocr.read(px, geo.title)
        if len(names) != 1 or names[0].score < 0.93:
            return {"state": "title"}, None
        g = self.registry.find(names[0].text, names[0].score)
        if g not in self.readers:
            return {"state": "title"}, None
        state, entry, _ = composer(px, geo, self.ocr, "")
        if state != "empty":
            return {"state": "busy", "group": g}, None
        if expected and expected != g:
            return {"state": "title"}, None
        obs = self.readers[g]
        out = obs.sample(frame)
        if out["state"] == "sizing":
            out = obs.sample(frame)
        if out.get("group") != g:
            return {"state": "layout"}, None
        if obs.away:
            return {"state": "scroll"}, None
        # Exclude the transient scroll bar, never the tail of the conversation.
        chat = geo.chat
        stable = Box(chat.left + 2, chat.top + 1, chat.right - 10, chat.bottom - 2)
        return {
            "state": "pending",
            "group": g,
            "entry": frame.physical(entry),
            "title": out["titleBox"],
            "chat": frame.physical(stable),
        }, out

    def commit(self, out):
        g = out["group"]
        obs = self.readers[g]
        v = out["visible"]
        geometry = [
            v[k] for k in ("width", "height", "dpi", "listEdge", "rightEdge", "composer", "header")
        ]
        rows = []
        marks = []
        seen = []
        for item, mark in zip(obs.items, obs.marks, strict=True):
            marker = echo(item, g, self.ledger)
            if marker:
                seen.append(marker)
            else:
                rows.append(item)
                marks.append(mark)
        numbers = self.history.observe(g, rows, out["state"], geometry, marks, True)
        state = "same"
        if numbers.get("checking") or numbers.get("blind"):
            state = "checking"
        elif numbers["lost"]:
            state = "gap"
        elif numbers["possible"]:
            state = "shift"
        elif numbers["fresh"]:
            state = "append"
        elif out["state"] in ("base", "idle", "reframe"):
            state = out["state"]
        if rows:
            numbers["tailHold"] = int(rows[-1].message.status in ("OCR_PARTIAL", "SKU_UNCERTAIN"))
        try:
            preview, facts = self.preview.step(self.history, g, numbers, state, rows)
        except Exception:  # noqa: BLE001 - do not expose local archive or relay errors
            preview, facts = "", {"pState": 3}
        active = facts.get("pReady") and state not in ("gap", "shift", "checking", "reframe")
        return {
            "state": "observed",
            "group": g,
            "visible": len(obs.items),
            "readState": state,
            "unread": int(out.get("badge") or 0),
            "fresh": numbers["fresh"],
            "possible": numbers["possible"],
            "gap": numbers["lost"],
            "echo": seen,
            "judge": numbers.get("judge" + str(g), 0),
            "human": numbers.get("human" + str(g), 0),
            "staff": numbers.get("staffHits" + str(g), 0),
            "right": numbers.get("rightHits" + str(g), 0),
            "mention": numbers.get("atHits" + str(g), 0),
            "timeouts": numbers.get("dueHits" + str(g), 0),
            "preview": int(facts.get("pState", 0)),
            "suggestion": preview[:350] if active else "",
            "hold": numbers.get("tailHold", 0),
            "waiting": int(any(numbers.get("judge" + str(k)) == 6 for k in (1, 2, 3) if k != g)),
            "revisit": next(
                (k for k in (1, 2, 3) if k != g and numbers.get("judge" + str(k)) == 6), 0
            ),
        }


def draft_status(frame, reader, i):
    """Return categories only. An unknown draft is never returned or edited."""
    if not 0 <= i < 9 or frame.dpi != 96:
        return "scope"
    px = frame.pixels
    geo, mask = adaptive.locate(px)
    if geo is None or mask != 15 or not single(reader, px, geo.title, NAMES[ROUTE[i] - 1]):
        return "title"
    marker = MARKERS[i]
    state, box, _ = composer(px, geo, reader, marker)
    if state != "draft" or box is None:
        return state
    body = box.crop(px)
    yy, xx = (body.min(2) < 235).nonzero()
    if len(xx) == 0 or max(yy) > 42 or max(xx) > 215:
        return "foreign"
    x = int(min(xx))
    y = int(min(yy))
    line = Box(
        box.left + max(0, x - 5),
        box.top + max(0, y - 5),
        box.left + int(max(xx)) + 5,
        box.top + int(max(yy)) + 6,
    )
    for crop, one in [(box, False), (line, True)]:
        words = reader.read(px, crop, single_line=one)
        if len(words) != 1:
            continue
        value = words[0].text.strip()
        if value and words[0].score >= 0.91:
            if marker == value:
                return "ambiguous"
            if marker.endswith(value) and len(value) == 1:
                if x <= 20 and max(xx) - x <= 14 and max(yy) - y <= 23 and words[0].score >= 0.95:
                    return "suffix-1"
                continue
            if marker.endswith(value):
                return "suffix-" + str(len(value))
            if marker.startswith(value):
                return "prefix-" + str(len(value))
    return f"other-{x}-{int(max(xx))}-{y}-{int(max(yy))}"


def serve17(relay):
    pipe = sys.stdin.buffer
    base = Path(os.environ["LOCALAPPDATA"]) / "Polaris"
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        reader = w.LocalTextRecognizer()
        try:
            rooms = Rooms(reader, base / "Lab17Archive", base / "send-tests/v0171", relay)
        except Exception:  # noqa: BLE001 - do not expose local archive or relay errors
            rooms = None
    session = {}
    while True:
        pair = pipe.read(2)
        if len(pair) != 2:
            return
        op, i = chr(pair[0]), pair[1]
        try:
            frame = adaptive.receive(pipe)
            extra = adaptive.receive(pipe) if op == "Q" else None
            if rooms is None:
                report({"state": "archive"})
                continue
            if op == "R" and i <= 3:
                with (
                    contextlib.redirect_stdout(io.StringIO()),
                    contextlib.redirect_stderr(io.StringIO()),
                ):
                    gate, observed = rooms.sample(frame, i)
                report(gate)
                if observed is None:
                    continue
                if pipe.read(1) != b"Y":
                    rooms.readers[gate["group"]].reset()
                    continue
                with (
                    contextlib.redirect_stdout(io.StringIO()),
                    contextlib.redirect_stderr(io.StringIO()),
                ):
                    output = rooms.commit(observed)
            elif op == "T" and i < 9:
                with (
                    contextlib.redirect_stdout(io.StringIO()),
                    contextlib.redirect_stderr(io.StringIO()),
                ):
                    output = {"state": draft_status(frame, reader, i)}
            elif allowed(op, i):
                with (
                    contextlib.redirect_stdout(io.StringIO()),
                    contextlib.redirect_stderr(io.StringIO()),
                ):
                    output = inspect(frame, reader, op, i, session, extra)
            else:
                output = {"state": "route"}
        except Exception as exc:  # noqa: BLE001 - protocol reports only a failure category
            session.clear()
            output = {"state": "reader", "error": type(exc).__name__}
        report(output)


if __name__ == "__main__":
    serve17(lab_relay)
