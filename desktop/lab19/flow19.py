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


def exact(reader, px, box, text):
    for one in (True, False):
        a = reader.read(px, box, single_line=one)
        if len(a) == 1 and a[0].score >= 0.92 and norm(a[0].text) == norm(text):
            return True
    return False


class FrameOCR:
    """Cache only original-frame crops. Resized tiles have their own coordinates."""
    def __init__(self, reader, pixels):
        self.reader, self.pixels, self.cache = reader, pixels, {}

    def read(self, px, box, *, single_line=False):
        if px is not self.pixels:
            return self.reader.read(px, box, single_line=single_line)
        key = (box.left, box.top, box.right, box.bottom, single_line)
        if key not in self.cache:
            self.cache[key] = self.reader.read(px, box, single_line=single_line)
        return self.cache[key]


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

    for spans in readings():
        if not spans or not all(s.score >= .92 and w.clean(s.text) for s in spans):
            continue
        if len(spans) > 1:
            spans = sorted(spans, key=lambda s: s.box.left)
            boxes = [s.box for s in spans]
            overlap = min(b.bottom for b in boxes) - max(b.top for b in boxes)
            if (overlap <= 0 or overlap * 2 < max(b.bottom-b.top for b in boxes)
                    or any(a.right > b.left + 2 for a,b in zip(boxes, boxes[1:]))):
                continue
        part = w.clean("".join(s.text for s in spans))
        if part:
            return part
    if diag is not None:
        diag["code"] = "ocr_low"
    return None


def exact_lines(reader, px, box, text, *, draft=False, diag=None):
    """Only a scrolled draft can omit a prefix. Receipts always need every line."""
    lines = text.split("\n")
    uv = text.startswith("【UV工单提醒 · ")
    if not (2 <= len(lines) <= (21 if uv else 12)):
        return False
    # The separator before the UV footer has no ink band.
    if uv:
        lines = [line for line in lines if line]
    if len(lines) < 2:
        return False
    ink = box.crop(px).min(2) < (232 if draft else 163)
    rows = np.flatnonzero(ink.any(axis=1))
    if not len(rows) or (not draft and rows[0] < 1) or rows[-1] >= ink.shape[0] - 1:
        return False
    bands = np.split(rows, np.flatnonzero(np.diff(rows) > 3) + 1)
    if diag is not None: diag["bands"] = len(bands)
    if draft and not uv and len(bands) > len(lines):
        return False
    if draft and rows[0] == 0:
        # Ignore only the top fragment, never the last line.
        bands = bands[1:]
    if uv and draft:
        # Read from the end so soft wraps never borrow text from another logical row.
        # A scrolled editor may show only a suffix. Require at least three complete bands.
        expected = [w.clean(line) for line in lines]
        matched = 0
        for band in reversed(bands):
            if not expected or not 9 <= band[-1] - band[0] + 1 <= 27:
                return False
            top, bottom = int(band[0]), int(band[-1]) + 1
            cols = np.flatnonzero(ink[top:bottom].any(axis=0))
            x, end = int(cols[0]), int(cols[-1]) + 1
            if x > 24 or end >= box.width:
                return False
            if ink[top:bottom, end-1].sum() >= 19 and not ink[top:bottom, end-2].any():
                end -= 1
            def draft_crop(pad, x=x, top=top, end=end, bottom=bottom):
                return Box(box.left + max(0,x-pad), box.top + max(0,top-3),
                           box.left + min(box.width,end+pad), min(box.bottom,box.top+bottom+3))
            part = receipt_band(reader, px, draft_crop, diag)
            if not part or not expected[-1].endswith(part):
                return False
            expected[-1] = expected[-1][:-len(part)]
            if not expected[-1]:
                expected.pop()
            matched += 1
        if not expected:
            return True
        if matched < 3 or len(expected) == len(lines):
            return False
        gaps = np.diff([b[0] for b in bands])
        pitch = np.median(gaps)
        # A single double gap is the blank separator above the footer.
        regular = abs(gaps - pitch) <= 5
        if sum(~regular) > 1 or any(abs(gaps[~regular] - 2*pitch) > 5):
            return False
        return bool(15 <= pitch <= 35 and bands[0][0] <= pitch + 4
                    and ink.shape[0] - rows[-1] <= pitch and pitch * len(lines) > ink.shape[0] - 8)
    if draft and 3 <= len(bands) < len(lines):
        gaps = np.diff([b[0] for b in bands])
        pitch = np.median(gaps)
        if not (15 <= pitch <= 35 and max(abs(gaps - pitch)) <= 5 and bands[0][0] <= pitch + 4
                and ink.shape[0] - rows[-1] <= pitch and pitch * len(lines) > ink.shape[0] - 8):
            return False
        lines = lines[-len(bands):]
    if len(bands) < len(lines) or (draft and len(bands) != len(lines)):
        return False
    if not draft:
        lines = [w.clean(line) for line in lines]
        if not all(lines):
            return False
    line, merged = 0, ""
    for band in bands:
        if line >= len(lines):
            return False
        expected = lines[line]
        top, bottom = int(band[0]), int(band[-1]) + 1
        if not 9 <= bottom - top <= 27:
            return False
        cols = np.flatnonzero(ink[top:bottom].any(axis=0))
        x, end = int(cols[0]), int(cols[-1]) + 1
        if x > 24 or end >= box.width - (0 if uv else 2) or end - x > len(expected) * 21 + 10:
            return False
        if draft and ink[top:bottom, end-1].sum() >= 19 and not ink[top:bottom, end-2].any():
            end -= 1
        def crop(pad):
            return Box(box.left + max(0,x-pad), box.top + max(0,top-3),
                       box.left + min(box.width,end+pad), min(box.bottom,box.top+bottom+3))
        if draft:
            if not (exact(reader, px, crop(4), expected) or exact(reader, px, crop(1), expected)):
                return False
        else:
            part = receipt_band(reader, px, crop, diag)
            if not part:
                return False
            # Nonempty bands and fixed logical lengths leave only one possible
            # partition. Never carry surplus characters to the next line.
            merged += part
            if len(merged) < len(expected) and len(bands) > len(lines):
                continue
            if merged != expected:
                return False
        line += 1
        merged = ""
        if diag is not None:
            diag["matched"] = line
    return line == len(lines) and not merged


def outgoing_mask(px, chat):
    # Keep only a binary bubble mask, never the previous frame or its messages.
    b,g,r=chat.crop(px).astype(np.int16).transpose(2,0,1)
    return (b>=243)&(b-r>=32)&(g>=206)&(g-r>=13)


def old_bubble(prior, current, x, y, right, end):
    """Reject a stationary card or an old card simply lifted by incoming traffic."""
    if prior is None:
        return False
    candidate = current[y:end, x:right]
    # Compare only plausible previous positions, never count copies. A bottom
    # insertion can evict an identical top card without increasing that count.
    h = end - y
    row = int(candidate.sum(axis=1).argmax())

    def positions(mask, first, stop):
        if stop <= first:
            return
        strip = mask[first+row:stop+row, x:right]
        for offset in np.flatnonzero((strip == candidate[row]).all(axis=1)):
            top = first + int(offset)
            if np.array_equal(candidate, mask[top:top+h, x:right]):
                yield top

    for previous in positions(prior, y, len(prior)-h+1):
        shift = previous - y
        if np.array_equal(current[:end, x:right], prior[shift:end+shift, x:right]):
            return True
        # The bottom slot may be reused. Require the old tail to have moved
        # above it with all intervening rows intact, not just a similar card.
        for top in positions(current, 0, y-h+1):
            if current[top+h:y, x:right].any():
                continue
            delta = previous - top
            if np.array_equal(current[:top+h], prior[delta:previous+h]):
                return False
        return True
    return False


def card_echo(reader, px, geo, text, diag=None, *, prior=None, current=None):
    """Last outgoing notice only. The generic timeline can discard isolated cards."""
    import cv2
    chat=geo.chat
    line_count=len(text.split("\n"))
    if diag is None:
        diag = {}
    if not (2<=line_count<=(21 if text.startswith("【UV工单提醒 · ") else 12)):
        diag["code"] = "wrap_mismatch"
        return False
    diag["code"] = "blue_candidate_rejected"
    mask = outgoing_mask(px, chat) if current is None else current
    stats=cv2.connectedComponentsWithStats(mask.astype(np.uint8))[2][1:]
    bubbles=[(int(y+h),int(x),int(y),int(x+w),int(area)) for x,y,w,h,area in stats
             if w>=32 and h>=20 and 8<=chat.width-x-w<=25 and area>=500]
    diag["cards"]=len(bubbles)
    if not bubbles:return False
    end,x,y,right,area=max(bubbles)
    diag["bounds"]=[x,y,right-x,end-y,chat.height-end]
    min_h=84 if line_count==4 else max(40,line_count*18)
    if not (min_h<=end-y and 96<=right-x<=680 and x>54 and y>=2 and end<=chat.height-2
            and area>.45*(end-y)*(right-x)):return False
    box=Box(chat.left+x,chat.top+y,chat.left+right,chat.top+end)
    if old_bubble(prior, mask, x, y, right, end):
        diag["code"] = "old_bubble"
        return False
    icon = chat.crop(px)[y:end,x-53:x].astype(np.int16)
    failed = int(((icon[:,:,2]-icon[:,:,0]>55)&(icon[:,:,2]>188)).sum())
    diag["adjacentRed"] = failed
    if failed >= 6:
        diag["code"] = "red_alert"
        return False
    diag["code"] = "wrap_mismatch"
    if not exact_lines(reader, px, box, text, diag=diag):
        return False
    # Keep the original height envelope, measured in visible rows.
    bands = diag["bands"]
    return end-y <= (135 if bands == 4 else bands*38+30)


def draft_matches(reader, px, entry, text):
    if "\n" in text:
        return exact_lines(reader, px, entry, text, draft=True)
    tile = entry.crop(px)
    ink = tile.min(2) < 235
    yy, xx = np.nonzero(ink)
    if (
        not len(xx)
        or xx.min() > 24
        or yy.max() > 43
        or yy.max() - yy.min() > 28
        or xx.max() > entry.width - 4
        or xx.max() - xx.min() > len(text) * 21 + 10
    ):
        return False
    x = int(xx.max())
    end = x + 1
    # Only trim an isolated end caret, never a glyph or another line.
    if ink[:, x].sum() >= 19 and not ink[:, x - 1].sum():
        end = x
    line = Box(
        entry.left + max(0, int(xx.min()) - 5),
        entry.top + max(0, int(yy.min()) - 5),
        entry.left + end,
        entry.top + int(yy.max()) + 6,
    )
    full = Box(entry.left, line.top, min(entry.right, entry.left + end + 6), line.bottom)
    if not (exact(reader, px, line, text) or exact(reader, px, full, text)):
        return False
    return True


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

    def action(self, frame, g, op, *, require_change=True):
        offer = self.offer
        if not offer or offer[0] != g:
            return {"state": "expired"}
        now = time.monotonic()
        start = offer[3]
        recovering = op == "Y"
        if recovering:
            op = "V"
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
        reader = FrameOCR(self.ocr, px) if op == "V" else self.ocr
        state, entry, _ = composer(px, geo, reader, "",notice_draft=(op=="D" or recovering) and "\n" in text)
        lines = text.split("\n")
        width = max(sum(10 if ch.isdigit() else 17 for ch in line) for line in lines)
        if text.startswith("【UV工单提醒 · "):
            width = min(width, 350)  # Long UV lines can wrap in the editor and bubble.
        if entry is None or entry.width < width + 35 or (len(lines)>1 and entry.bottom-entry.top<100):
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
            if not draft_matches(self.ocr, px, entry, text):
                return {"state": "draft"}
            if require_change:
                self.before_notice = (offer[1], outgoing_mask(px, geo.chat))
            return dict(common, state="ready", guard=common["entry"])
        if op == "V":
            if recovering and state == "draft":
                # Require the original ticket, unchanged entire outbound mask, bottom
                # of chat and positive OCR of our retained draft. Never reset baseline.
                ticket, prior = getattr(self, "before_notice", (None, None))
                thumb = w.detect_scroll_thumb(px, geo.chat, 1.)
                if (ticket == offer[1] and prior is not None
                        and (not thumb or geo.chat.bottom - thumb.bottom <= 22)
                        and np.array_equal(prior, outgoing_mask(px, geo.chat))
                        and draft_matches(self.ocr, px, entry, text)):
                    return dict(common, state="retained")
            if state != "empty":
                return dict(state="busy", vCode="editor_non_empty")
            thumb = w.detect_scroll_thumb(px, geo.chat, 1.)
            if thumb and geo.chat.bottom - thumb.bottom > 22:
                return dict(state="missing", vCode="not_at_bottom")
            ticket, prior = getattr(self, "before_notice", (None, None))
            current = outgoing_mask(px, geo.chat)
            if require_change:
                if ticket != offer[1] or prior is None or prior.shape != current.shape:
                    return dict(state="missing", vCode="baseline_invalid")
                if np.count_nonzero(prior != current) < 100:
                    return dict(state="missing", vCode="mask_change_low")
            else:
                prior = None
            multiline = "\n" in text
            diag = {}
            matched = multiline and card_echo(reader, px, geo, text, diag, prior=prior, current=current)
            if not matched:
                if multiline and diag["code"] != "blue_candidate_rejected":
                    code = diag["code"]
                    return dict(state="failed" if code == "red_alert" else "missing", vCode=code)
                # Only a localization failure permits the timeline fallback.
                # Never override a red icon, stale receipt or failed full OCR.
                rows, away, _, _ = w.read_chat(px, reader, geo.chat)
                if away:
                    return dict(state="missing", vCode="not_at_bottom")
                rejected = dict(state="missing", vCode="blue_candidate_rejected")
                if not rows:
                    return rejected
                m = rows[-1].message
                if m.direction != "OUTBOUND" or m.kind != "TEXT":
                    return rejected
                x, right = m.box.left-geo.chat.left, m.box.right-geo.chat.left
                y, end = m.box.top-geo.chat.top, m.box.bottom-geo.chat.top
                if not (0 <= x < right <= geo.chat.width and 0 < y < end < geo.chat.height
                        and current[y:end,x:right].mean() > .45):
                    return rejected
                if diag.get("bounds"):
                    top = diag["bounds"][1]
                    if end <= top:
                        return rejected
                if old_bubble(prior, current, x, y, right, end):
                    return dict(state="missing", vCode="old_bubble")
                icon = px[m.box.top:m.box.bottom,max(geo.chat.left,m.box.left-53):m.box.left].astype(np.int16)
                if ((icon[:,:,2]-icon[:,:,0]>55)&(icon[:,:,2]>188)).sum() >= 6:
                    return dict(state="failed", vCode="red_alert")
                if multiline:
                    diag["code"] = "wrap_mismatch"
                    if not exact_lines(reader, px, m.box, text, diag=diag):
                        return dict(state="missing", vCode=diag["code"])
                elif norm(m.text or "") != norm(text) and not exact(reader, px, m.box, text):
                    return dict(state="missing", vCode="ocr_mismatch")
            self.receipts[g] = (text, time.monotonic())
            self.incoming.pop(g, None)
            self.offer = None
            return dict(common, state="received")
        return {"state": "busy"}


if __name__ == "__main__":
    serve(relay, factory=ReplyRooms, archive="Lab19Archive", inspect_action=ReplyRooms.action)
