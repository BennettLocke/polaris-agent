"""B local fixture runner. No real contacts, attachments or network."""

import collections
import contextlib
import io
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(Path.cwd()))
import bench151 as b
from integrated import content
from test_advice import msg

a = b.a
VERSION = "0.16.1"


def rules(total=10000):
    fails, counts = [], collections.Counter()
    for i in range(total):
        n, j = divmod(i, 20)
        sku = b.CATALOG[n % 4][0]
        ask = sku + "还有" + str(n + 1) + "套吗？"
        user = "顾客" + str(n)
        prev = msg(b.YELLOW, who=user)
        line = msg(ask, who=user)
        history = []
        t = 1000 + n
        tick = 0
        code = a.QUIET
        product = None
        uncertain = False
        if j == 0:
            line = msg(b.AT + ask, who=user)
            code = a.MENTION
            product = b.expected(sku, n + 1)
        elif j == 1:
            line = msg(b.RED, who=user)
            history = [prev]
            code = a.MENTION
            product = b.expected("SJ1110")
        elif j == 2:
            code = a.WAIT
            tick = 299
        elif j == 3:
            code = a.DUE
            tick = 300
            product = b.expected(sku, n + 1)
        elif j in (4, 5):
            history = [prev]
            line = msg(
                "已处理" + str(n), "OUTBOUND" if j == 4 else "INBOUND", "店员" if j == 5 else user
            )
            code = a.ANSWERED
        elif j == 6:
            line = msg("请问" + ("发货", "底价", "交期", "退款", "定制")[n % 5] + str(n))
            code = a.MANUAL
        elif j == 7:
            line = msg("@北极星辰 " + ask)
        elif j == 8:
            line = msg("转发「" + b.AT + ask + "」")
        elif j == 9:
            line = msg(ask, kind="IMAGE")
        elif j == 10:
            line = msg(ask, kind="FILE")
        elif j == 11:
            uncertain = True
            code = a.REVIEW
        elif j == 12:
            line = msg(ask, who="店员")
            line.score = 0.5
            code = a.REVIEW
        elif j == 13:
            line.message.status = "OCR_PARTIAL"
            code = a.REVIEW
        elif j == 14:
            line = msg("收到 👍 " + str(n))
        elif j == 15:
            history = [msg(ask, who=user)]
            line = msg("接手", "OUTBOUND")
            code = a.ANSWERED
            tick = 300
        elif j == 16:
            history = [prev]
            line = msg("改成" + str(n + 1) + "套", who=user)
            code = a.MENTION
            product = b.expected("SJ1111", n + 1)
        elif j == 17:
            line = msg("有现货吗？\n" + str(n))
            code = a.WAIT
        elif j == 18:
            history = [prev]
            line = msg(b.AT + "这款还有吗？", who="其他" + str(n))
            code = a.MENTION
            product = b.expected("")
        elif j == 19:
            history = [msg(ask, who=user)]
            code = a.WAIT
            tick = 270
        state = a.advance(None, history, t - 20, 5, ("店员",)) if history else None
        v = a.advance(state, [line], t, 5, ("店员",), uncertain=uncertain)
        if tick:
            v = a.advance(v, [], t + tick, 5, tick=True)
        actual = (
            b.pick(b.r.plan([content(x) for x in history + [line]], b.CAT)) if product else None
        )
        if v["code"] != code or actual != product:
            fails.append(i)
        counts[j] += 1
    return {
        "total": total,
        "passed": total - len(fails),
        "failed": fails[:60],
        "families": len(counts),
    }


def atomic(path, payload):
    tmp = path.with_suffix(f".{os.getpid()}.part")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf8")
    for i in range(8):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            time.sleep(0.04)
    raise OSError("report busy")


def render(i, fonts):
    import numpy as np
    from PIL import Image, ImageDraw

    f = fonts[(i // 10) % 4]
    k = i % 10
    n = i // 10
    sku = b.CATALOG[n % 4][0]
    text = (
        f"北极星发送测试{8 + n % 30:02d}",
        "北极星测试群" + ("", "2", "3")[n % 3],
        f"库存核对{n + 1}套",
        sku + "还有现货吗？",
        "请问星禾半斤" + ("黄色", "红色")[n % 2],
        f"人工已接手{n}",
        f"分群测试{n:03d}",
        "那红色呢？",
        f"请确认{n}箱",
        f"测试订单{n:04d}",
    )[k]
    pad = 4 + n % 6
    im = Image.new(
        "RGB",
        (int(f.getlength(text)) + pad * 2 + 2, f.size + 14),
        ("#e4e7eb", "#c6e7ff", "#f5f7fa", "#ffffff")[(n // 4) % 4],
    )
    ImageDraw.Draw(im).text(
        (pad, 5 + n % 4), text, fill=("black", "#163847", "#202530")[n % 3], font=f, anchor="lt"
    )
    return text, np.asarray(im)[:, :, ::-1].copy()


def checked_line(reader, px, spans):
    """Independent horizontal resampling for repeated SKU digits. No catalog guessing."""
    import re

    import cv2
    import watch as w

    if len(spans) != 1:
        return ""
    first = spans[0].text
    if not re.search(r"(?i)\bSJ[0-9]*([0-9])\1\1", first):
        return first
    votes = []
    for scale in (1.5, 2.0):
        big = cv2.resize(px, None, fx=scale, fy=1, interpolation=cv2.INTER_CUBIC)
        words = reader.read(big, w.Box(0, 0, big.shape[1], big.shape[0]), single_line=True)
        if len(words) != 1 or words[0].score < 0.88:
            return first
        votes.append(words[0])
    one, two = votes
    if (
        b.norm(one.text) != b.norm(two.text)
        or min(one.score, two.score) <= spans[0].score
        or re.sub(r"([0-9])\1+", r"\1", b.norm(first))
        != re.sub(r"([0-9])\1+", r"\1", b.norm(one.text))
        or not re.search(r"(?i)\bSJ[0-9]{3,6}(?![0-9])", one.text)
    ):
        return first
    return one.text


def run(mode):
    import watch as w
    from PIL import ImageFont

    if mode not in {"rules", "ocr", "corrected", "bubbles"}:
        raise ValueError("mode")
    root = ROOT / "results"
    root.mkdir(exist_ok=True)
    start = time.monotonic()
    out = {"version": VERSION, "mode": mode, "start": time.time(), "done": False}
    path = root / (mode + ".json")
    progress = root / (mode + ".running.json")

    def save():
        out.update(at=time.time(), seconds=round(time.monotonic() - start, 2))
        # A rerun must never replace completed evidence with an incomplete file.
        atomic(path if out["done"] else progress, out)
        if out["done"]:
            progress.unlink(missing_ok=True)

    save()
    if mode == "rules":
        out["rules"] = rules()
        out["archive"] = b.continuity()
        out["baseline"] = sum(x["passed"] for x in b.rules())
    elif mode in ("ocr", "corrected"):
        fonts = [
            ImageFont.truetype(str(Path(os.environ["WINDIR"]) / "Fonts/msyh.ttc"), i)
            for i in range(14, 18)
        ]
        reader = w.LocalTextRecognizer()
        elapsed = []
        failed = []
        stats = collections.Counter()
        for i in range(2000):
            text, px = render(i, fonts)
            t = time.monotonic()
            spans = reader.read(px, w.Box(0, 0, px.shape[1], px.shape[0]), single_line=True)
            got = (
                checked_line(reader, px, spans)
                if mode == "corrected"
                else spans[0].text
                if len(spans) == 1
                else ""
            )
            elapsed.append((time.monotonic() - t) * 1000)
            if b.norm(got) != b.norm(text):
                failed.append(i)
                stats[i % 10] += 1
            if i % 50 == 49:
                out.update(
                    total=i + 1,
                    exact=i + 1 - len(failed),
                    failures=failed[:80],
                    by_family=dict(stats),
                    p95_ms=round(sorted(elapsed)[int(0.95 * i)], 2),
                )
                save()
    elif mode == "bubbles":
        rows = []
        for k in range(8):
            rows.extend(b.vision(k))
            out.update(
                total=len(rows),
                passed=sum(x["passed"] for x in rows),
                exact=sum(x["exact"] for x in rows),
                errors=[
                    (x["id"], x["tag"], x["font"], x["method"]) for x in rows if not x["passed"]
                ][:60],
            )
            save()
    else:
        raise ValueError("mode")
    out["done"] = True
    save()
    return out


if __name__ == "__main__":
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        result = run(sys.argv[1])
    print(json.dumps(result, ensure_ascii=True))
