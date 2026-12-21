"""Accelerated timeout flow, no live chat or model. Run with packaged Reader15."""

import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

base = Path(__file__).resolve().parents[2] / "build"
src = base / "Lab19" / "Core"
sys.path[:0] = [str(src), str(base / "AutoIM" / "Reader15")]
from advice import ANSWERED, DUE, WAIT
from scenario19 import (
    Image,
    ImageDraw,
    ImageFont,
    ReplyRooms,
    Stock,
    adaptive,
    encode,
    frame,
    io,
    np,
    painted,
    w,
)


def without_mention(g, answer=False, operator=False):
    canvas = frame(g, "SJ1111 还有300套吗？", answer=answer, staff=operator)
    im = Image.fromarray(canvas.pixels[:, :, ::-1].copy())
    d = ImageDraw.Draw(im)
    font = ImageFont.truetype(str(Path(os.environ["WINDIR"]) / "Fonts/msyh.ttc"), 15)
    d.rectangle((331, 391, 633, 420), fill="#e4e7eb")
    d.text((338, 399), "SJ1111 还有300套吗？", font=font, fill="black", anchor="lt")
    return adaptive.receive(io.BytesIO(encode(np.asarray(im)[:, :, ::-1].copy(), 96)))


def run(folder):
    ocr = w.LocalTextRecognizer()
    app = ReplyRooms(ocr, folder, Stock())
    app.history.stores[1].staff = ("测试员工",)

    def check(g, f):
        for _ in range(4):
            status, out = app.sample(f, g)
            assert status["state"] == "pending"
            value = app.commit(out)
            if value["readState"] != "checking":
                return value
        raise AssertionError("unstable")

    def observe(g, f):
        result = check(g, f)
        assert not result.get("ticket")
        return result

    frames = {g: without_mention(g) for g in [1, 2, 3]}
    start = int(time.time())
    with patch("time.time", return_value=start):
        for g, f in frames.items():
            observe(g, frame(g))
            first = observe(g, f)
            assert first["judge"] == WAIT and first["fresh"] == 1
    with patch("time.time", return_value=start + 299):
        for g, f in frames.items():
            assert observe(g, f)["judge"] == WAIT
    with patch("time.time", return_value=start + 300):
        for g in (2, 3):
            handled = observe(g, without_mention(g, True, g == 2))
            assert handled["judge"] == ANSWERED and handled["timeouts"] == 0
        for _ in range(5):
            v = check(1, frames[1])
            if v.get("ticket"):
                break
            time.sleep(0.08)
        assert v["judge"] == DUE and v["timeouts"] == 1 and v.get("ticket")
        assert app.action(frames[1], 1, "E")["state"] == "blank"
        assert app.action(painted(frames[1], v["reply"]), 1, "D")["state"] == "ready"
        for g in (2, 3):
            assert app.action(frames[g], g, "D")["state"] != "ready"
    print("299s waiting, 300s single reply, staff and right at deadline cancelled, no live send")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    with tempfile.TemporaryDirectory() as folder:
        run(Path(folder) / "cases")
