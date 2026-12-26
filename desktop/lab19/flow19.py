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


def exact_lines(reader, px, box, text, *, draft=False, diag=None):
    """Only a scrolled draft can omit a prefix. Receipts always need every line."""
    lines = text.split("\n")
    if not (2 <= len(lines) <= 12):
        return False
    ink = box.crop(px).min(2) < (232 if draft else 163)
    rows = np.flatnonzero(ink.any(axis=1))
    if not len(rows) or (not draft and rows[0] < 1) or rows[-1] >= ink.shape[0] - 1:
        return False
    bands = np.split(rows, np.flatnonzero(np.diff(rows) > 3) + 1)
    if diag is not None: diag["bands"] = len(bands)
    if len(bands) > len(lines):
        return False
    if draft and rows[0] == 0:
        # Ignore only the top fragment, never the last line.
        bands = bands[1:]
    if draft and 3 <= len(bands) < len(lines):
        gaps = np.diff([b[0] for b in bands])
        pitch = np.median(gaps)
        if not (15 <= pitch <= 35 and max(abs(gaps - pitch)) <= 5 and bands[0][0] <= pitch + 4
                and ink.shape[0] - rows[-1] <= pitch and pitch * len(lines) > ink.shape[0] - 8):
            return False
        lines = lines[-len(bands):]
    if len(bands) != len(lines):
        return False
    for expected, band in zip(lines, bands):
        top, bottom = int(band[0]), int(band[-1]) + 1
        if not 9 <= bottom - top <= 27:
            return False
        cols = np.flatnonzero(ink[top:bottom].any(axis=0))
        x, end = int(cols[0]), int(cols[-1]) + 1
        if x > 24 or end >= box.width - 2 or end - x > len(expected) * 21 + 10:
            return False
        if draft and ink[top:bottom, end-1].sum() >= 19 and not ink[top:bottom, end-2].any():
            end -= 1
        def crop(pad):
            return Box(box.left + max(0,x-pad), box.top + max(0,top-3),
                       box.left + min(box.width,end+pad), min(box.bottom,box.top+bottom+3))
        if not (exact(reader, px, crop(4), expected) or exact(reader, px, crop(1), expected)):
            if draft:
                return False
            # Text in a blue bubble can break into multiple OCR tokens. Check
            # the complete isolated line at higher resolution on a white matte.
            import cv2
            tile = crop(3).crop(px).copy()
            tile[tile.min(axis=2)>169]=255
            tile=cv2.resize(tile,None,fx=2,fy=2,interpolation=cv2.INTER_CUBIC)
            tile=cv2.copyMakeBorder(tile,6,6,9,9,cv2.BORDER_CONSTANT,value=(255,255,255))
            area=Box(0,0,tile.shape[1],tile.shape[0])
            candidates=reader.read(tile,area,single_line=True)
            if len(candidates)!=1 or candidates[0].score<.92 or norm(candidates[0].text)!=norm(expected):
                if diag is not None:
                    diag["failedLine"]=lines.index(expected)+1
                    diag["tokens"]=[(len(z.text),round(float(z.score),3),norm(z.text)==norm(expected)) for z in candidates]
                return False
        if diag is not None: diag["matched"] = diag.get("matched",0)+1
    return True


def outgoing_mask(px, chat):
    # Keep only a binary bubble mask, never the previous frame or its messages.
    b,g,r=chat.crop(px).astype(np.int16).transpose(2,0,1)
    return (b>=243)&(b-r>=32)&(g>=206)&(g-r>=13)


def card_echo(reader, px, geo, text, diag=None):
    """Last outgoing notice only. The generic timeline can discard isolated cards."""
    import cv2
    chat=geo.chat
    line_count=len(text.split("\n"))
    if not (2<=line_count<=12):
        return False
    b,g,r=chat.crop(px).astype(np.int16).transpose(2,0,1)
    mask=((b>=243)&(b-r>=32)&(g>=206)&(g-r>=13)).astype(np.uint8)
    stats=cv2.connectedComponentsWithStats(mask)[2][1:]
    bubbles=[(int(y+h),int(x),int(y),int(x+w),int(area)) for x,y,w,h,area in stats
             if w>=32 and h>=20 and 8<=chat.width-x-w<=25 and area>=500]
    if diag is not None:diag["cards"]=len(bubbles)
    if not bubbles:return False
    end,x,y,right,area=max(bubbles)
    if diag is not None:diag["bounds"]=[x,y,right-x,end-y,chat.height-end]
    min_h=84 if line_count==4 else max(40,line_count*18)
    max_h=135 if line_count==4 else line_count*38+30
    if not (min_h<=end-y<=max_h and 96<=right-x<=680 and x>54 and y>=2 and end<=chat.height-2
            and area>.45*(end-y)*(right-x)):return False
    box=Box(chat.left+x,chat.top+y,chat.left+right,chat.top+end)
    red=(r[:,x-53:x]-b[:,x-53:x]>55)&(r[:,x-53:x]>188)
    failed=int(red[y:end].sum())
    if diag is not None:diag["adjacentRed"]=failed
    return failed<6 and exact_lines(reader,px,box,text,diag=diag)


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
        if not offer or offer[0] != g or time.monotonic() - offer[3] > 25:
            return {"state": "expired"}
        geo = self.guard(frame, g)
        if not geo:
            return {"state": "title"}
        px = frame.pixels
        text = offer[2]
        state, entry, _ = composer(px, geo, self.ocr, "",notice_draft=op=="D" and "\n" in text)
        lines = text.split("\n")
        width = max(sum(10 if ch.isdigit() else 17 for ch in line) for line in lines)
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
        if op == "V" and state == "empty":
            # Two distinct ERP orders can now have identical visible bodies. An
            # unchanged old outgoing bubble alone cannot acknowledge this order.
            if require_change:
                ticket, prior = getattr(self, "before_notice", (None, None))
                current = outgoing_mask(px, geo.chat)
                if (ticket != offer[1] or prior is None or prior.shape != current.shape
                        or np.count_nonzero(prior != current) < 100):
                    return {"state": "missing"}
            rows, away, _, _ = w.read_chat(px, self.ocr, geo.chat)
            if not away and "\n" in text and card_echo(self.ocr,px,geo,text):
                self.receipts[g]=(text,time.monotonic())
                self.incoming.pop(g,None)
                self.offer=None
                return dict(common,state="received")
            if not away and rows:
                m = rows[-1].message
                if (
                    m.direction == "OUTBOUND"
                    and m.kind == "TEXT"
                    and (exact_lines(self.ocr, px, m.box, text) if "\n" in text else
                         (norm(m.text or "") == norm(text) or exact(self.ocr, px, m.box, text)))
                ):
                    left = m.box.left
                    icon = px[
                        m.box.top : m.box.bottom, max(geo.chat.left, left - 52) : left
                    ].astype(np.int16)
                    if ((icon[:, :, 2] - icon[:, :, 0] > 55) & (icon[:, :, 2] > 188)).sum() >= 6:
                        return {"state": "failed"}
                    self.receipts[g] = (text, time.monotonic())
                    self.incoming.pop(g, None)
                    self.offer = None
                    return dict(common, state="received")
            return {"state": "missing"}
        return {"state": "busy"}


if __name__ == "__main__":
    serve(relay, factory=ReplyRooms, archive="Lab19Archive", inspect_action=ReplyRooms.action)
