"""Run with the isolated AutoIM Python. Synthetic frames, never a live chat."""
from pathlib import Path
from types import SimpleNamespace as Item
import importlib.util
import json

spec = importlib.util.spec_from_file_location("probe", Path(__file__).with_name("probe.py"))
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)
px = p.np.zeros((760, 1080, 3), dtype="uint8")


class Reader:
    def __init__(self, title, score=.99):
        self.title, self.score = title, score
        self.calls = []

    def read(self, frame, box, *, single_line=False):
        self.calls.append(box)
        if box == p.TITLE:
            return (Item(text=self.title, score=self.score),)
        if single_line:
            return (Item(text="1", score=self.score),)
        return ()


for name, conf in [("北极星测试群2", 1), ("北极星测试群", .45), ("", 1)]:
    o = Reader(name, conf)
    assert p.evaluate(px, o)["state"] == "title"
    assert o.calls == [p.TITLE]
assert p.evaluate(px[1:], Reader(p.GROUP))["state"] == "size"
assert p.evaluate(px, Reader(p.GROUP))["standard"] == 0
assert p.unpack(bytes(9)) is None
assert p.unpack(bytes(p.LENGTH)).shape == px.shape

small = p.Box(327, 154, 379, 188)
def msg(text, kind="TEXT", direction="INBOUND", status="CANDIDATE"):
    return Item(text=text, kind=kind, direction=direction, status=status, box=small)


o = Reader(p.GROUP)
messages = [msg("", "UNKNOWN", status="OCR_UNCERTAIN"), msg(p.MARKS[1]), msg(p.MARKS[2]),
            msg("should-never-leak"), msg("11"), msg(p.MARKS[3], direction="OUTBOUND"),
            msg(p.MARKS[3] + "xyz"), msg("1", "SYSTEM")]
s = p.score_messages(px, o, messages)
assert (s["standard"], s["extra"]) == (6, 1)
assert o.calls == [small]
assert "should-never-leak" not in json.dumps(s)
assert p.score_messages(px, Reader(p.GROUP, .32), messages)["extra"] == 0
assert p.score_messages(px, o, [msg("1")])["standard"] == 1
print("AutoIM read-only checks passed")
