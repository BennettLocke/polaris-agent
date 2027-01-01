"""Three local WeCom test rooms. Only a live, correlated model answer can become a draft."""

import re
import sys
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path.cwd())]
if __name__ == "__main__":
    from preview_link import connect

    relay = connect()

import numpy as np
from advice import ANSWERED, DUE, MENTION, QUESTION, RISK, WAIT, mention
from flow18 import Live, serve, w
from inspect02 import Box, composer
from policy19 import safe
from rehearsal import STOCKS, UNSAFE


def eligible(row, code):
    m = row.message
    if (
        not m.sender_name
        or row.source != "label"
        or row.score < 0.88
        or m.direction != "INBOUND"
        or m.kind != "TEXT"
        or not m.text
        or getattr(m, "status", "") in ("SKU_UNCERTAIN", "OCR_PARTIAL")
        or RISK.search(m.text)
        or UNSAFE.search(m.text)
    ):
        return False
    if code == MENTION:
        return bool(mention(m))
    return code in (WAIT, DUE) and "@" not in m.text and bool(QUESTION.search(m.text))


def allowed(text, source, stock, sku):
    if (
        source != 1
        or not isinstance(text, str)
        or not re.fullmatch(r"[\u3400-\u9fff，。！？、～]{6,40}", text)
    ):
        return False
    if not 1 <= stock <= len(STOCKS):
        return False
    kind = STOCKS[stock - 1]
    if kind == "unknown" or (
        kind in ("available", "zero", "enough", "short", "unit", "product")
        and not re.fullmatch("SJ[0-9]{3,6}", sku or "")
    ):
        return False
    return bool(safe(text, kind, "stock"))


def norm(s):
    return w.clean(s).replace("﹐", ",").replace("｡", "。")


def receipt_band(reader, px, crop, diag):
    """Read one complete band without using the target to select OCR text."""
    def readings():
        for pad in (4, 1):
            for single in (True, False):
                yield reader.read(px, crop(pad), single_line=single)
        import cv2
        tile = crop(3).crop(px).copy()
        tile[tile.min(axis=2)>169] = 255
        tile = cv2.resize(tile, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        tile = cv2.copyMakeBorder(tile,6,6,9,9,cv2.BORDER_CONSTANT,value=(255,255,255))
        yield reader.read(tile, Box(0,0,tile.shape[1],tile.shape[0]), single_line=True)

    best = 0.
    for spans in readings():
        if not spans or not all(0 <= s.score <= 1 and w.clean(s.text) for s in spans):
            continue
        score = min(s.score for s in spans)
        if len(spans) > 1:
            spans = sorted(spans, key=lambda s: s.box.left)
            boxes = [s.box for s in spans]
            overlap = min(b.bottom for b in boxes) - max(b.top for b in boxes)
            if (overlap <= 0 or overlap * 2 < max(b.bottom-b.top for b in boxes)
                    or any(a.right > b.left + 2 for a,b in zip(boxes, boxes[1:]))):
                continue
        part = w.clean("".join(s.text for s in spans))
        if part and score >= .92:
            return part
        if part and score > best:
            best = score
    if diag is not None:
        diag["code"] = "ocr_low"
        diag["score"] = best
    return None


def draft_matches(reader, px, box, text, diag=None):
    """Read visible draft evidence only. Submitted text never enters this path."""
    tile = box.crop(px)
    ink = tile.min(2) < 232
    labels = {w.clean(label) for label in (
        "激活Windows", "转到“设置”以激活Windows。", "转到设置以激活Windows。", "转到设置以激活Windows")}
    # Remove a known pale overlay even when it shares a row with body text.
    gray = tile.min(2)
    pale = ink & (gray >= 155) & (tile.max(2) - gray <= 12)
    pale[:len(ink)//2] = False
    pale[:, :box.width//2] = False
    ys = np.flatnonzero(pale.any(axis=1))
    for group in np.split(ys, np.flatnonzero(np.diff(ys) > 3) + 1):
        if not 9 <= len(group) <= 30:
            continue
        y, stop = int(group[0]), int(group[-1])+1
        xs = np.flatnonzero(pale[y:stop].any(axis=0))
        x, end = int(xs[0]), int(xs[-1])+1
        if end-x < 70 or ink[y:stop,x-8:x].any() or not np.array_equal(
                ink[y:stop,x:end], pale[y:stop,x:end]):
            continue
        region = Box(box.left+x, box.top+y, box.left+end, box.top+stop)
        spans = reader.read(px, region, single_line=True)
        label = w.clean("".join(s.text for s in spans))
        if label in labels:
            ink[y:stop,x:end] = False
    rows = np.flatnonzero(ink.any(axis=1))
    if not len(rows):
        if diag is not None:
            diag["code"] = "no_ink"
        return False
    bands = np.split(rows, np.flatnonzero(np.diff(rows) > 3) + 1)
    if diag is not None: diag["bands"] = len(bands)
    from difflib import SequenceMatcher

    symbols = str.maketrans("｜丨×X*「」“”﹐｡", '||xxx"""",。')
    expected = w.clean(text).translate(symbols)
    visible = []
    for index, band in enumerate(bands):
        top, bottom = int(band[0]), int(band[-1]) + 1
        cols = np.flatnonzero(ink[top:bottom].any(axis=0))
        x, end = int(cols[0]), int(cols[-1]) + 1
        if end-x > 1 and ink[top:bottom, end-1].sum() >= 19 and not ink[top:bottom, end-2].any():
            end -= 1
        def draft_crop(pad, x=x, top=top, end=end, bottom=bottom):
            return Box(box.left + max(0,x-pad), box.top + max(0,top-3),
                       box.left + min(box.width,end+pad), min(box.bottom,box.top+bottom+3))
        info = {}
        part = receipt_band(reader, px, draft_crop, info)
        if not part:
            if diag is not None and "score" in info:
                diag["shape"] = f"b{index}={info['score']:.2f}"
            continue
        if part not in labels:
            visible.append(w.clean(part).translate(symbols))

    # Count complete readable bands anywhere, including soft wraps. Check
    # the entire frame for unrelated prose before accepting any matches.
    matches = chars = 0
    unrelated = ""
    for part in visible:
        count = sum(c.isalnum() for c in part)
        if part in expected:
            matches += bool(count)
            chars += count
            unrelated = ""
            continue
        # Ignore isolated OCR differences. A long foreign sentence can
        # span several wraps or be appended to a correct line.
        start = 0
        for block in SequenceMatcher(None, part, expected, autojunk=False).get_matching_blocks():
            if block.size and block.size < 4:
                continue
            unrelated += part[start:block.a]
            if sum(c.isalnum() for c in unrelated) >= 12:
                if diag is not None:
                    diag["code"] = "foreign"
                return False
            if block.size:
                unrelated = ""
            start = block.a + block.size
    if expected and (expected in visible or "".join(visible) == expected or matches >= 2 or chars >= 12):
        return True
    if diag is not None:
        diag["code"] = "short" if visible else "ocr_low"
    return False



def red_alert(px, chat, previous=None, diag=None):
    """Require the same disk and outgoing bubble in two guarded frames."""
    from adaptive import outgoing_failure
    sample = outgoing_failure(chat.crop(px))
    if diag is not None:
        diag.update(sample)
    return bool(previous and previous["icon"] and sample["icon"] and
                all(abs(a-b) <= 3 for key in ("bubble", "icon")
                    for a, b in zip(previous[key], sample[key])))


class ReplyRooms(Live):
    def __init__(self, *args):
        super().__init__(*args)
        self.baseline = set()
        self.incoming = {}
        self.offer = None
        self.receipts = {}
        self.last_own = set()
        self.own_count = {g: 0 for g in (1, 2, 3)}

    def approved(self, text, v, job):
        return allowed(text, v["source"], v["stock"], v["sku"])

    def commit(self, out):
        self.offer = None
        v = super().commit(out)
        g = v["group"]
        if v["readState"] == "checking":
            return v
        obs = self.readers[g]
        rows = obs.items
        # Classify a confirmed echo separately from a staff takeover.
        receipt = self.receipts.get(g)
        if v["fresh"]:
            self.last_own.discard(g)
            if receipt and rows and time.monotonic() - receipt[1] < 60:
                matching = [
                    x
                    for x in rows[-v["fresh"] :]
                    if x.message.direction == "OUTBOUND"
                    and norm(x.message.text or "") == norm(receipt[0])
                ]
                if len(matching) == 1:
                    self.own_count[g] += 1
                    if v["judge"] == ANSWERED and rows[-1] is matching[0]:
                        self.last_own.add(g)
            self.receipts.pop(g, None)
        v["own"] = int(g in self.last_own and v["judge"] == ANSWERED)
        if v["own"]:
            v["withdrawn"] = 0
        v["right"] = max(0, v["right"] - self.own_count[g])
        if (
            not rows
            or v["badgeCheck"]
            or v["hold"]
            or v["openGaps"]
            or v["possible"]
            or v["readState"] in ("gap", "shift", "reframe")
            or out["visible"].get("noDir")
            or out["visible"].get("unknownKind")
        ):
            self.incoming.pop(g, None)
            return v
        if g not in self.baseline:
            self.baseline.add(g)
            return v
        row = rows[-1]
        store = self.history.stores[g - 1]
        ctx = store.data["groups"][str(g)]
        token = store.tag("v19-incoming", g, ctx["total"], store.signature(g, row))
        now = time.monotonic()
        if v["fresh"]:
            self.incoming.pop(g, None)
            if eligible(row, v["judge"]) and v["judge"] in (WAIT, MENTION):
                self.incoming[g] = (token, now, v["judge"])
            return v  # require an additional, unchanged observation
        current = self.incoming.get(g)
        if not current or token != current[0] or v["judge"] not in (MENTION, DUE):
            return v
        limit = 420 if current[2] == WAIT else 120
        if now - current[1] > limit or not eligible(row, v["judge"]):
            self.incoming.pop(g, None)
            return v
        job = self.preview.jobs.get(g, {})
        text = job.get("card", {}).get("draft", "")
        if (
            v["preview"] != 2
            or not v["suggestion"]
            or v["withdrawn"]
            or job.get("pair")
            or job.get("cancel")
            or job.get("until", 0) <= time.time()
            or now - job.get("start", 0) > 100
            or not self.approved(text, v, job)
        ):
            return v
        self.offer = (g, token, text, now)
        v["ticket"] = token
        v["reply"] = text
        return v

    def observe_alert(self, px, chat, first=False):
        owner = (self.offer[0], self.offer[1], self.offer[3])
        prior, previous, frames = getattr(self, "alert_sample", (None, None, 0))
        if first or prior != owner:
            previous, frames = None, 0
        diag = {}
        stable = red_alert(px, chat, previous, diag)
        frames += 1
        self.alert_sample = (owner, diag, frames)
        before_owner, before = getattr(self, "before_send", (None, {}))
        unchanged = (before_owner == owner and diag.get("icon") and
                     all(diag[k] == before.get(k) for k in ("icon", "bubble")))
        if unchanged:
            # A pre-existing failure mark is not evidence against the new message.
            # If no newer bubble appears, keep the result unconfirmed.
            decision = "resample" if frames < 3 else "unchanged"
        elif stable:
            decision = "red_alert"
        elif diag["icon"] and frames < 3:
            decision = "resample"
        else:
            decision = "clear"
        if getattr(self, "finder", None):
            self.finder.record("delivery", frames=frames, decision=decision, **diag)
        return decision

    def action(self, frame, g, op):
        offer = self.offer
        if not offer or offer[0] != g:
            return {"state": "expired"}
        now = time.monotonic()
        start = offer[3]
        if op == "V":
            # Lab19 has no submit RPC. Bind its first V to this specific offer.
            owner, start = getattr(self, "verification", (None, None))
            if owner != (offer[1], offer[3]):
                self.verification = ((offer[1], offer[3]), now)
                start = now
        if now - start > 25:
            return {"state": "expired"}
        geo = self.guard(frame, g)
        if not geo:
            return {"state": "title"}
        px = frame.pixels
        text = offer[2]
        state, entry, _ = composer(px, geo, self.ocr, "",notice_draft=op=="D" and "\n" in text)
        if op == "V":
            if state != "empty" or not entry:
                return {"state": "busy", "vCode": "editor_not_empty"}
            decision = self.observe_alert(px, geo.chat)
            if decision == "unchanged":
                return {"state": "failed", "vCode": "alert_unchanged"}
            if decision == "red_alert":
                return {"state": "failed", "vCode": "red_alert"}
            if decision == "resample":
                return dict(state="resample", group=g, ticket=offer[1],
                            title=frame.physical(geo.title), entry=frame.physical(entry))
            self.receipts[g] = (text, time.monotonic())
            self.incoming.pop(g, None)
            self.offer = None
            return {"state": "received", "group": g, "ticket": offer[1],
                        "title": frame.physical(geo.title), "entry": frame.physical(entry)}
        # Multiline cards wrap and scroll. Require a usable click area and
        # let D verify the actual rendered draft, including the visible lines.
        if entry is None or entry.width < 120 or entry.bottom-entry.top < 48:
            return {"state": "size"}
        common = {
            "group": g,
            "ticket": offer[1],
            "title": frame.physical(geo.title),
            "entry": frame.physical(entry),
        }
        if op == "E" and state == "empty":
            return dict(
                common, state="blank", guard=common["entry"], x=entry.left + 42, y=entry.top + 23
            )
        if op == "D" and state == "empty":
            return {"state": "empty"}
        if op == "D" and state == "draft":
            diag = {}
            if not draft_matches(self.ocr, px, entry, text, diag):
                detail = "{}:{}:{}".format(diag.get("code", "mismatch"),
                                            diag.get("bands", 0), diag.get("shape", ""))
                return {"state": "draft", "vCode": detail}
            before = {}
            red_alert(px, geo.chat, diag=before)
            self.before_send = ((g, offer[1], offer[3]), before)
            return dict(common, state="ready", guard=common["entry"])
        return {"state": "busy"}


if __name__ == "__main__":
    serve(relay, factory=ReplyRooms, archive="Lab19Archive", inspect_action=ReplyRooms.action)
