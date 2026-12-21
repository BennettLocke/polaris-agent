"""Live v0.21 worker for the already running three-room Lab19 supervisor."""

import json
import os
import sys
import threading
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path.cwd())]
from cloud21 import WORKER, Sync

sync = None
if __name__ == "__main__":
    from preview_link import connect

    sync = Sync(Path(os.environ["PROGRAMDATA"]) / "Polaris-B" / "Lab19" / "run")

    relay = connect()

from advice import DUE, MENTION, QUESTION, normalize, staff_key
from flow18 import Advisor, serve
from flow19 import ReplyRooms, eligible
from knowledge21 import canonical, classify, decision, unpack
from rehearsal import STOCKS


def live_dir():
    return Path(os.environ["PROGRAMDATA"]) / "Polaris-B" / "Lab19"


class Book:
    def __init__(self, slot, channel=None):
        self.channel = channel
        self.path = channel.path if channel else slot / "control" / "knowledge21.json"
        self.folder = slot / "run"
        self.last = None
        self.stamp = 0
        self.cards = []
        self.version = ""

    def refresh(self):
        try:
            if self.channel and not self.channel.current():
                raise ValueError("offline")
            raw = self.path.read_bytes()
            if raw != self.last:
                self.cards, self.version = unpack(raw)
                self.last = raw
                self.stamp = 0
            if self.channel:
                if self.channel.version != self.version:
                    raise ValueError("rollover")
                self.channel.loaded = self.version
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.cards, self.version, self.last = [], "", None
            if self.channel:
                self.channel.loaded = ""
        if time.monotonic() - self.stamp > 15 or not self.stamp:
            status = {
                "worker": WORKER,
                "version": self.version,
                "count": len(self.cards),
                "at": int(time.time()),
            }
            tmp = self.folder / "knowledge21.tmp"
            tmp.write_text(json.dumps(status), "utf8")
            tmp.replace(self.folder / "knowledge21.json")
            self.stamp = time.monotonic()
        return bool(self.version)

    def log(self, event):
        if self.channel:
            self.channel.queue(event)
        p = self.folder / "knowledge21.jsonl"
        if p.exists() and p.stat().st_size > 4 * 1024 * 1024:
            p.replace(p.with_suffix(".previous"))
        with p.open("a", encoding="utf8") as journal:
            journal.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")


class KnowledgeAdvisor(Advisor):
    def __init__(self, link, book):
        super().__init__(link)
        self.book = book

    def drop(self, g):
        entry = self.jobs.pop(g, None)
        if entry:
            entry["cancel"] = True

    def check_online(self, entry, card):
        # Same paired HTTPS channel as v0.19. Send no question, document, or addressee.
        try:
            items = self.gateway.catalog()
            if not items or (card["sku"] and not any(x[0] == card["sku"] for x in items)):
                raise ValueError("catalog")
            if entry.get("cancel"):
                return
            entry["until"] = time.time() + 70
            entry["elapsed"] = int((time.monotonic() - entry["start"]) * 1000)
            entry["ready"] = 2
        except (OSError, ValueError, AttributeError, LookupError, RuntimeError, TypeError):
            entry["ready"] = 3

    def step(self, history, g, numbers, state, items=()):
        code = numbers.get("judge" + str(g))
        if code not in (MENTION, DUE) or not items:
            return super().step(history, g, numbers, state, items)
        row = items[-1]
        route, card = decision(row.message.text or "", self.book.cards, g)
        if route in ("model", "erp"):
            if self.jobs.get(g, {}).get("kb"):
                self.drop(g)
            return super().step(history, g, numbers, state, items)
        if (
            not card
            or not self.gateway
            or not eligible(row, code)
            or history.badges.get(g)
            or state not in ("append", "same", "idle")
            or numbers.get("tailHold")
            or numbers.get("blind")
        ):
            self.drop(g)
            return "需要人工核对", {"pState": 4}
        store = history.stores[g - 1]
        ctx = store.data["groups"][str(g)]
        if str(g) in store.restoring or ctx.get("advice", {}).get("code") != code:
            return "", {"pState": 4}
        key = store.tag("faq21", g, ctx["total"], store.signature(g, row), self.book.version)
        job = self.jobs.get(g, {})
        if job.get("key") != key:
            self.drop(g)
            job = {
                "key": key,
                "kb": self.book.version,
                "id": card["id"],
                "rev": card["revision"],
                "ready": 1,
                "start": time.monotonic(),
                "card": {"draft": card["answer"]},
            }
            self.jobs[g] = job
            threading.Thread(target=self.check_online, args=(job, card), daemon=True).start()
        if job["ready"] != 2:
            return "", {"pState": job["ready"]}
        if job["until"] <= time.time():
            return "", {"pState": 5}
        self.info = {
            "stock": STOCKS.index("skip") + 1,
            "source": 4,
            "latency": job["elapsed"],
            "context": 0,
            "sku": card["sku"],
            "withdrawn": 0,
            "retry": 0,
            "kbId": card["id"],
            "kbRev": card["revision"],
            "kbHash": self.book.version,
        }
        return "标准话术 · " + card["title"] + "\r\n" + card["answer"], {"pState": 2, "pReady": 1}


class KnowledgeRooms(ReplyRooms):
    def __init__(self, ocr, root, link, slot=None):
        super().__init__(ocr, root, link)
        self.book = Book(slot or live_dir(), sync if slot is None else None)
        self.preview = KnowledgeAdvisor(link, self.book)
        self.tracked = {}
        self.chains = {}
        self.offer_version = None

    def approved(self, text, v, job):
        if v["source"] != 4:
            return super().approved(text, v, job)
        g = v["group"]
        route, card = decision(self.readers[g].items[-1].message.text, self.book.cards, g)
        return bool(
            route == "faq"
            and self.book.version
            and job.get("kb") == self.book.version
            and card["id"] == job.get("id")
            and card["revision"] == job["rev"]
            and card["answer"] == text
        )

    def capture(self, g, v):
        rows = self.readers[g].items
        store = self.history.stores[g - 1]
        staff = {staff_key(x) for x in self.registry.staff.get(g, ())}
        total = store.data["groups"][str(g)]["total"]
        now = time.time()
        for i, row in enumerate(rows[-v["fresh"] :]):
            m = row.message
            actor = normalize(m.sender_name) + (
                "@" + row.suffix if getattr(row, "suffix", "") else ""
            )
            if m.direction == "OUTBOUND" or staff_key(actor) in staff:
                self.chains.pop(g, None)
                continue
            if (
                m.direction != "INBOUND"
                or m.kind != "TEXT"
                or not m.text
                or not m.sender_name
                or row.source != "label"
                or row.score < 0.88
                or m.status in ("OCR_PARTIAL", "SKU_UNCERTAIN")
            ):
                continue
            facts = classify(m.text)
            route, card = decision(m.text, self.book.cards, g)
            if not (
                QUESTION.search(m.text) or "@" in m.text or facts["topics"] != ["other"] or card
            ):
                continue
            token = store.tag(
                "v19-incoming", g, total - v["fresh"] + i + 1, store.signature(g, row)
            )
            last = self.chains.get(g)
            who = store.tag("author", g, actor)
            if (
                last
                and last[0] == who
                and now - last[1] < 45
                and "@" not in m.text
                and not QUESTION.search(m.text)
            ):
                case = last[2]
            else:
                case = token
            self.chains[g] = (who, now, case)
            # No arbitrary OCR text, identities, prices or company documents in the journal.
            event = dict(
                at=datetime.now().astimezone().isoformat(timespec="seconds"),
                g=g,
                id=token[:12],
                case=case[:16],
                route=route,
                topicId=card["id"] if card else "",
                revision=card["revision"] if card else 0,
                variant=store.tag("variant", canonical(m.text))[:16],
                **facts,
            )
            self.book.log(event)

    def commit(self, out):
        g = out["group"]
        started = g in self.baseline
        valid = self.book.refresh()
        # OCR can drop the separator after an actual blue mention. Restore only
        # a measured visual gap followed by an exact, in-scope test FAQ.
        rows = self.readers[g].items
        for i, row in enumerate(rows):
            m = row.message
            if (
                m.method == "AT_GAP"
                and m.text.startswith("@北极星")
                and len(m.text) > 4
                and not m.text[4].isspace()
                and decision(m.text, self.book.cards, g)[0] == "faq"
            ):
                rows[i] = replace(row, message=replace(m, text="@北极星 " + m.text[4:]))
        current = self.book.version
        if self.tracked.get(g) != current:
            self.incoming.pop(g, None)
            self.tracked[g] = current
        v = super().commit(out)
        if v["readState"] == "checking":
            return v
        if started and v["fresh"] and not (v["openGaps"] or v["possible"] or v["hold"]):
            self.capture(g, v)
        if not valid:
            self.incoming.pop(g, None)
            self.offer = None
            v.pop("ticket", None)
            v.pop("reply", None)
        self.offer_version = current if v.get("source") == 4 and self.offer else None
        return v

    def action(self, frame, g, op):
        if self.offer and self.book.channel and op in ("E", "D"):
            channel = self.book.channel
            if (
                (op == "D" and not channel.update())
                or not channel.current()
                or channel.version != self.book.version
            ):
                self.offer = None
                return {"state": "offline"}
        if self.offer and self.offer_version and op in ("E", "D"):
            if not self.book.refresh() or self.offer_version != self.book.version:
                self.offer = None
                return {"state": "revoked"}
            job = self.preview.jobs.get(g, {})
            if not self.approved(self.offer[2], {"source": 4, "group": g}, job):
                self.offer = None
                return {"state": "expired"}
        return super().action(frame, g, op)


if __name__ == "__main__":
    try:
        serve(
            relay,
            factory=KnowledgeRooms,
            archive="Lab19Archive",
            inspect_action=KnowledgeRooms.action,
        )
    finally:
        sync.close()
