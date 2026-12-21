"""Read-only benchmark for a calibrated 1080 x 760, 96 dpi WeCom window on B."""
import json
import sys
import time
import unicodedata


def offline(event, args):
    if event.startswith("socket.") and event != "socket.__new__" or event in (
        "subprocess.Popen", "os.system", "os.startfile"
    ):
        raise PermissionError("offline probe")


sys.addaudithook(offline)
import cv2
import numpy as np
from autoim.wecom.visual_layout import Box, VisualThresholds
from autoim.wecom.visual_messages import analyze_messages, find_containers
from autoim.wecom.visual_ocr import LocalTextRecognizer

cv2.setNumThreads(1)
GROUP = "北极星测试群"
MARKS = ("1", "北极星只读测试01", "北极星只读测试02", "北极星只读测试03")
TITLE = Box(316, 19, 558, 53)
C2 = Box(311, 81, 918, 550)
LENGTH = sum(b.width * b.height * 4 for b in (TITLE, C2))


def unpack(data):
    if len(data) != LENGTH:
        return None
    pixels = np.zeros((760, 1080, 3), dtype=np.uint8)
    pos = 0
    for box in (TITLE, C2):
        n = box.height * box.width * 4
        box.crop(pixels)[:] = np.frombuffer(data, np.uint8, n, pos).reshape(box.height, box.width, 4)[:, :, :3]
        pos += n
    return pixels


def clean(s):
    return "".join(unicodedata.normalize("NFKC", s).split())


def bit(text):
    text = clean(text)
    return (1 << MARKS.index(text)) if text in MARKS else 0


def score_messages(px, ocr, messages):
    standard = extra = checks = texts = incoming = 0
    confidence = 0
    for m in messages:
        if m.direction != "INBOUND":
            continue
        incoming += 1
        if m.kind == "TEXT":
            texts += 1
            standard |= bit(m.text)
        elif m.kind == "UNKNOWN" and not m.text and m.status == "OCR_UNCERTAIN":
            b = m.box
            if not (C2.left < b.left < b.right < C2.right and C2.top < b.top < b.bottom < C2.bottom
                    and 16 <= b.width <= 85 and 19 <= b.height <= 46):
                continue
            # Independent second pass over only an empty short bubble. Keep baseline unchanged.
            checks += 1
            line = ocr.read(px, b, single_line=True)
            if len(line) == 1 and line[0].score >= .70 and clean(line[0].text) == "1":
                extra |= 1
                confidence = round(line[0].score * 1000)
    return dict(standard=standard, extra=extra & ~standard, incoming=incoming,
                texts=texts, checks=checks, digitScore=confidence)


def evaluate(px, ocr):
    if px is None or px.shape != (760, 1080, 3):
        return {"state": "size"}
    start = time.perf_counter()
    title = ocr.read(px, TITLE)
    if len(title) != 1 or title[0].score < .85 or clean(title[0].text) != GROUP:
        return {"state": "title"}
    thresholds = VisualThresholds()
    containers = find_containers(px, C2, 1., thresholds)
    spans = ocr.read(px, C2)
    analysis = analyze_messages(px, C2, containers, spans, 1., {}, thresholds, page_verified=True)
    ms = round((time.perf_counter() - start) * 1000)
    scores = score_messages(px, ocr, analysis.messages)
    return dict(state="ok", boxes=len(containers), messages=len(analysis.messages),
                baseMs=ms, allMs=round((time.perf_counter() - start) * 1000), **scores)


if __name__ == "__main__":
    try:
        pixels = unpack(sys.stdin.buffer.read(LENGTH + 1))
        result = evaluate(pixels, LocalTextRecognizer())
    except Exception:
        result = {"state": "ocr_error"}
    print(json.dumps(result, separators=(",", ":")))
