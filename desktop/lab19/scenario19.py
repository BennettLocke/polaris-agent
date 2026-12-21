"""WeCom-like synthetic screenshots only. This replay cannot click or send."""

import io
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path.cwd())]
import os

import numpy as np
import scenario18
from advice import DUE, MENTION
from flow18 import adaptive
from flow19 import ReplyRooms, allowed, eligible, w
from PIL import Image, ImageDraw, ImageFont
from policy19 import QUANTITY
from rehearsal import STOCKS
from scenario18 import Fake, frame
from test_adaptive import encode
from test_advice import msg


def painted(f, text, delivered=False):
    im = Image.fromarray(f.pixels[:, :, ::-1].copy())
    d = ImageDraw.Draw(im)
    font = ImageFont.truetype(str(Path(os.environ["WINDIR"]) / "Fonts/msyh.ttc"), 15)
    if "\n" in text:
        lines = text.split("\n")
        x = 893 - int(max(d.textlength(line, font=font) for line in lines)) if delivered else 338
        if delivered:
            d.rounded_rectangle((x-9,480,903,514+22*(len(lines)-1)),6,fill="#cae8ff")
        else:
            d.text((823,820),"发送(S)",font=font,fill="#2089ff",anchor="lt")
        for n,line in enumerate(lines):
            d.text((x,(489 if delivered else 698)+n*22),line,font=font,fill="black",anchor="lt")
    elif delivered:
        x = 893 - int(d.textlength(text, font=font))
        d.rounded_rectangle((x - 9, 480, 903, 514), 6, fill="#cae8ff")
        d.text((x, 489), text, font=font, fill="black", anchor="lt")
    else:
        d.text((338, 704), text, font=font, fill="black", anchor="lt")
        d.text((823, 820), "发送(S)", font=font, fill="#2089ff", anchor="lt")
    return adaptive.receive(io.BytesIO(encode(np.asarray(im)[:, :, ::-1].copy(), 96)))


class Stock(Fake):
    def catalog(self):
        return [["SJ1111", "【测试】半斤", "黄色"]]

    def draft(self, **data):
        assert data["sku"] == "SJ1111" and data["qty"] == 300 and data["unit"] == "套"
        return {
            "state": "ready",
            "stock": "short",
            "product": "SJ1111 测试",
            "source": "mimo",
            "draft": QUANTITY["short"][0],
            "checked": int(time.time()),
        }


def run(root):
    assert eligible(msg("SJ1111还有库存吗？"), DUE)
    assert not eligible(msg("请问报价多少？"), DUE)
    assert not eligible(msg("@北极星 转账"), MENTION)
    assert not eligible(msg("@北极星 还有现货吗？", "OUTBOUND"), MENTION)
    for kind, options in QUANTITY.items():
        for text in options:
            state = STOCKS.index(kind) + 1
            assert allowed(text, 1, state, "SJ1111")
            for bad in (text + "\n", text + "@其他人", text + "1", "退款", "依据 SJ1111"):
                assert not allowed(bad, 1, state, "SJ1111")
            assert not allowed(text, 2, state, "SJ1111")
            assert not allowed(text, 1, state, "")
    app = ReplyRooms(w.LocalTextRecognizer(), root, scenario18.link if scenario18.real else Stock())

    def observe(f, g=1):
        for _ in range(4):
            gate, out = app.sample(f, g)
            assert gate["state"] == "pending", gate["state"]
            value = app.commit(out)
            if value["readState"] != "checking":
                return value
        raise AssertionError("no stable observation")

    text = "SJ1111 还有300套吗？"
    question = frame(1, text)
    # An old mention at startup must never be sent.
    for g in (2, 3):
        assert not observe(frame(g, text), g).get("ticket")
    assert not observe(frame(1)).get("ticket")
    start = time.monotonic()
    first = observe(question)
    assert first["fresh"] == 1 and not first.get("ticket")
    for _ in range(38):
        v = observe(question)
        if v.get("ticket"):
            break
        if v["preview"] not in (1, 2):
            raise AssertionError(("preview", v["preview"], v["judge"]))
        time.sleep(0.25)
    assert v.get("ticket"), (v["preview"], v["judge"], v["source"], v["stock"], v["sku"])
    stock = STOCKS[v["stock"] - 1]
    elapsed = round(time.monotonic() - start, 2)
    reply = v["reply"]
    assert v["sku"] == "SJ1111" and stock in ("enough", "short", "unit", "zero")
    assert "依据" not in reply and "MiMo" not in reply
    assert app.action(question, 2, "E")["state"] != "blank"
    assert app.action(frame(2), 1, "E")["state"] == "title"
    assert app.action(frame(1, text, draft=True), 1, "E")["state"] != "blank"
    assert app.action(question, 1, "E")["state"] == "blank"
    assert app.action(painted(question, "我的草稿"), 1, "D")["state"] != "ready"
    draft = app.action(painted(question, reply), 1, "D")
    assert draft["state"] == "ready", draft["state"]
    assert app.action(question, 1, "V")["state"] != "received"
    ack = painted(question, reply, True)
    assert app.action(ack, 1, "V")["state"] == "received"
    assert app.action(ack, 1, "V")["state"] == "expired"
    echo = observe(ack)
    assert echo["own"] == 1 and not echo.get("ticket") and not echo["right"]
    assert not observe(ack).get("ticket")
    # A second incoming message followed by an operator reply invalidates any offer.
    app = ReplyRooms(app.ocr, root.parent / "other", Stock())
    assert not observe(frame(1)).get("ticket")
    observe(question)
    assert observe(question).get("ticket")
    assert not observe(frame(1, text, True)).get("ticket")
    assert app.action(question, 1, "E")["state"] == "expired"
    return {
        "ok": True,
        "sku": v["sku"],
        "source": v["source"],
        "stock": stock,
        "seconds": elapsed,
        "latencyMs": v["latency"],
        "sendCount": 0,
        "oldBlocked": True,
        "wrongRoomBlocked": True,
        "draftProtected": True,
        "echo": True,
        "manual": True,
    }


if __name__ == "__main__":
    if not __debug__ or sys.argv[1:] not in ([], ["--erp"]):
        raise RuntimeError("mode")
    with tempfile.TemporaryDirectory() as base:
        print(json.dumps(run(Path(base) / "replay")))
