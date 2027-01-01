"""Three read-only rooms, independent deadlines and local-only previews."""

import contextlib
import io
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(Path.cwd())]
if __name__ == "__main__" and os.environ.get("POLARIS_LAB_OFFLINE") != "1":
    from preview_link import connect

    relay = connect()
else:
    relay = None

import adaptive
import watch as w
from advice import ANSWERED, DUE, MENTION, REVIEW, mention
from groups import Registry
# watch prepends the base runtime. Prefer the search guards bundled with this reader.
sys.path.insert(0, str(HERE))
from inspect02 import NAMES, ExactTarget, single
from integrated import History
from reader17 import Rooms
from rehearsal import Session


def overlap(before, after):
    # A restart boundary needs several distinct, unambiguous message/author pairs.
    matches = [
        n
        for n in range(3, min(len(before), len(after) - 1) + 1)
        if before[-n:] == after[:n] and len({x[0] for x in after[:n]}) >= 3
    ]
    return matches[0] if len(matches) == 1 else 0


class Timeline(History):
    def __init__(self, root, registry):
        self.root = Path(root)
        super().__init__(root, registry, 5)
        self.last = {}
        for g in registry.enabled:
            try:
                self.last[g] = int((self.root / f"seen-{g}").read_text("ascii"))
            except (OSError, ValueError):
                self.last[g] = 0
        self.meta = {}
        self.trials = {}
        self.badges = {g: 1 for g in registry.enabled if self.flag(g).exists()}

    def flag(self, g):
        return self.root / f"unconfirmed-{g}"

    def unread(self, g):
        if g in self.registry.enabled and g not in self.badges:
            self.flag(g).touch()
            self.badges[g] = 1

    def observe(self, g, rows, state, layout, marks, bottom):
        if g not in (1, 2, 3) or g not in self.registry.enabled:
            raise ValueError("scope")
        store = self.stores[g - 1]
        key = str(g)
        prev = store.data["groups"].get(key, {})
        old = prev.get("ids", [])
        ids = [store.signature(g, x) for x in rows]
        now = int(time.time())
        delay = now - self.last[g] if self.last.get(g) else 0
        self.trial = self.trials.get(g)
        trial = self.trial
        restored = key in store.restoring
        proof = False
        if (
            bottom
            and state not in ("scroll", "reframe")
            and prev.get("layout") == layout
            and ids != old
            and old
            and rows
            and trial
            and trial[0] == (g, layout, ids, marks)
        ):
            n = overlap(old, ids)
            if (
                n
                and not prev.get("bridge")
                and self.last.get(g)
                and 0 <= delay <= 300
                and all(
                    x.message.direction == "OUTBOUND"
                    or (x.message.sender_name and x.source == "label" and x.score >= 0.88)
                    for x in rows[n:]
                )
            ):
                # Ledger.link still verifies geometry and pixel alignment.
                store.restoring.discard(key)
                self.trial = (trial[0], "append")
                proof = restored
        out = super().observe(g, rows, state, layout, marks, bottom)
        self.trials[g] = self.trial
        confirmed = bottom and bool(rows) and not out.get("checking") and not out.get("blind")
        if confirmed and (
            delay >= 10 or not self.last.get(g) or out["fresh"] or out["lost"] or restored
        ):
            p = self.root / f"seen-{g}"
            tmp = p.with_suffix(".tmp")
            tmp.write_text(str(now), "ascii")
            tmp.replace(p)
            self.last[g] = now
        # A badge is evidence to re-read, never authority to append a message.
        badge = self.badges.get(g, 0)
        if badge and not out.get("checking") and bottom and state != "scroll":
            if out.get("fresh"):
                self.badges.pop(g, None)
                self.flag(g).unlink(missing_ok=True)
                badge = 0
            elif badge == 1:
                self.badges[g] = badge = 2
            elif badge == 2:
                self.badges[g] = badge = 3
        self.meta = {
            "badgeCheck": badge,
            "resumeFresh": int(proof and out["fresh"] > 0),
            "openGaps": out.get("holes" + key, 0),
            "rescanned": int(confirmed and delay > 55),
            "remaining": out.get("left" + key, 0),
            "needsBack": int(bool(out.get("scanGap"))),
        }
        return out


class Advisor(Session):
    def __init__(self, link):
        super().__init__(link)
        self.info = {}
        self.retries = {}
        self.stale = set()

    def step(self, history, g, numbers, state, items=()):
        code = numbers.get("judge" + str(g), 0)
        invalid = (
            state in ("gap", "shift", "reframe")
            or code in (REVIEW, ANSWERED)
            or numbers.get("tailHold")
        )
        existing = self.jobs.get(g)
        if getattr(history, "badges", {}).get(g):
            if existing:
                self.jobs.pop(g, None)
                existing["cancel"] = True
            return "", {"pState": 4}

        # Never continue a previous mention through an unidentified sender,
        # a file or another customer's ordinary remark.
        if existing and numbers.get("fresh") and items and code in (MENTION, DUE):
            tail = items[-1]
            if (
                tail.message.kind != "TEXT"
                or tail.source != "label"
                or tail.score < 0.88
                or not tail.message.sender_name
                or (
                    code == MENTION
                    and not mention(tail.message)
                    and (
                        len(items) < 2 or items[-2].message.sender_name != tail.message.sender_name
                    )
                )
            ):
                invalid = True
                self.stale.add(g)
                self.jobs.pop(g, None)
                existing["cancel"] = True
                self.info = {"withdrawn": 1}
                return "", {"pState": 4}
        if g in self.stale and code in (MENTION, DUE) and not numbers.get("fresh"):
            self.info = {"withdrawn": 1}
            return "", {"pState": 4}
        if code not in (MENTION, DUE, ANSWERED):
            self.stale.discard(g)
        if invalid and existing:
            existing["cancel"] = True
            self.jobs.pop(g, None)
        if existing and code == ANSWERED:
            self.stale.add(g)
        if code in (MENTION, DUE) and not invalid:
            self.stale.discard(g)
        if (
            existing
            and self.jobs.get(g) is existing
            and existing.get("result", ("", {}))[1].get("pState") == 3
        ):
            key = existing["key"]
            count = self.retries.get(g, ("", 0))
            used = count[1] if count[0] == key else 0
            if used < 2 and time.monotonic() - existing["start"] > 15 * (2**used):
                self.retries[g] = (key, used + 1)
                self.jobs.pop(g, None)
        text, facts = super().step(history, g, numbers, state, items)
        entry = self.jobs.get(g, {})
        card = entry.get("card", {}) if facts.get("pReady") else {}
        self.info = {
            "stock": facts.get("pStock", 0),
            "source": facts.get("pSource", 0),
            "latency": facts.get("pWait", 0),
            "context": facts.get("pContext", 0),
            "sku": card.get("sku", ""),
            "withdrawn": int(g in self.stale),
            "retry": self.retries.get(g, ("", 0))[1],
        }
        return text, facts


class Live(Rooms):
    def __init__(self, ocr, root, link):
        self.ocr = ocr
        self.root = root
        self.ledger = root / "no-outbox"
        self.registry = Registry(NAMES, (1, 2, 3))
        config = root.parent / "Reader-v08"
        if (config / "groups.dat").is_file():
            saved = Registry.load(config)
            if tuple(saved.names[:3]) != NAMES or not {1, 2, 3}.issubset(saved.enabled):
                raise ValueError("group settings")
            self.registry.staff = {g: saved.staff.get(g, ()) for g in (1, 2, 3)}
        root.mkdir(parents=True, exist_ok=True)
        self.history = Timeline(root, self.registry)
        self.preview = Advisor(link)
        self.readers = {g: adaptive.Adaptive(ocr, self.registry) for g in (1, 2, 3)}

    def commit(self, out):
        self.preview.info = {}
        value = super().commit(out)
        value.update(self.history.meta)
        value.update(self.preview.info)
        g = value["group"]
        if value["unread"] != g:
            self.history.unread(value["unread"])
        if value["badgeCheck"] == 2 and value["readState"] != "checking":
            # Re-run OCR once, preserving layout and the committed chronology.
            self.readers[g].chat_key = None
            value["readState"] = "checking"
        v = out["visible"]
        value["scan"] = int(
            out.get("canScan")
            and value["readState"] != "checking"
            and (value["needsBack"] or v.get("longCut"))
        )
        return value

    def guard(self, frame, g):
        geo, mask = adaptive.locate(frame.pixels)
        if (
            not geo
            or mask != 15
            or frame.dpi != 96
            or g not in self.readers
            or not single(self.ocr, frame.pixels, geo.title, self.registry.names[g - 1])
        ):
            return None
        return geo

    def label(self, frame, g, dest):
        geo = self.guard(frame, g)
        if not geo or dest not in self.readers or dest == g:
            return {"state": "scope"}
        x, y, *_ = adaptive.selector(frame.pixels, geo.listing, self.ocr, g, ExactTarget(dest), {})
        if not x or not y:
            return {"state": "missing"}
        return {
            "state": "label",
            "group": g,
            "dest": dest,
            "x": int(x),
            "y": int(y),
            "guard": frame.physical(
                w.Box(geo.listing.left + 62, y - 11, geo.listing.right, y + 11)
            ),
        }

    def back(self, frame, g):
        if frame.scan != g or not self.guard(frame, g):
            return {"state": "title"}
        obs = self.readers[g]
        out = obs.sample(frame)
        if out.get("state") != "back" or out["group"] != g:
            return {"state": "position"}
        v = out["visible"]
        return {
            "state": "back",
            "group": g,
            "home": v["backHome"],
            "moved": v["backMove"],
            "advanced": v["backAdvanced"],
            "uncertain": v["backUncertain"],
            "title": out["titleBox"],
            "chat": out["chatBox"],
        }


def serve(link, *, factory=Live, archive="Lab18Archive", inspect_action=None):
    pipe = sys.stdin.buffer

    def reply(value):
        sys.__stdout__.write(json.dumps(value, ensure_ascii=True, separators=(",", ":")) + "\n")
        sys.__stdout__.flush()

    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        rooms = factory(
            w.LocalTextRecognizer(),
            Path(os.environ["LOCALAPPDATA"]) / "Polaris" / archive,
            link,
        )
        while True:
            request = pipe.read(3)
            if len(request) != 3:
                return
            op, g, d = request
            try:
                if op == ord("J") and hasattr(rooms, "clicked"):
                    reply(rooms.clicked(g, d))
                    continue
                if op == ord("U") and hasattr(rooms, "lookup_failure"):
                    reply(rooms.lookup_failure(g, d, "unstable"))
                    continue
                if op == ord("G") and hasattr(rooms, "authorize"):
                    reply(rooms.authorize(g))
                    continue
                if op == ord("X") and hasattr(rooms, "report_fault"):
                    failures = {
                        11: "red_alert", 12: "editor_not_empty", 13: "window_changed", 14: "submit_timeout",
                        17: "editor_focus_lost",
                        18: "title_mismatch",
                        19: "editor_busy",
                        20: "menu_open",
                        21: "ime_composing",
                        22: "observer_error",
                        23: "reader_error",
                        24: "ticket_mismatch",
                        25: "alert_unchanged",
                        26: "input_changed",
                        27: "editor_changed",
                        28: "receipt_error",
                    }
                    if d in (7, 8) or d in failures:
                        reply(rooms.finish_delivery(g, d == 8, failures.get(d)))
                    else:
                        reply(rooms.report_fault(g, d))
                    continue
                frame = adaptive.receive(pipe)
                if op==ord("H") and hasattr(rooms,"editor_gate") and not frame.scan:
                    reply(rooms.editor_gate(frame,g,d))
                elif op==ord("P") and hasattr(rooms,"page25"):
                    reply(rooms.page25(frame,g,d))
                elif op in b"SFQq" and hasattr(rooms, "search"):
                    panel = adaptive.receive(pipe) if op in b"Qq" else None
                    reply(rooms.search(frame, g, d, chr(op), panel))
                elif inspect_action is not None and op in b"EDV" and not frame.scan:
                    reply(inspect_action(rooms,frame,g,chr(op)))
                elif op == ord("L") and not frame.scan:
                    reply(rooms.label(frame, g, d))
                elif op == ord("B") and g in rooms.readers:
                    v = rooms.back(frame, g)
                    reply(v)
                    if v.get("home") and frame.returning and pipe.read(1) == b"Y":
                        obs = rooms.readers[g]
                        store = rooms.history.stores[g - 1]
                        count = store.backfill(g, obs.recovered)
                        reply(
                            {
                                "state": "restored",
                                "group": g,
                                "backfill": count,
                                "openGaps": store.data["groups"][str(g)].get("holes", 0),
                            }
                        )
                elif op == ord("R") and (g==0 or g in rooms.readers or hasattr(rooms,"page25") and 5<=g<=204) and not frame.scan:
                    if hasattr(rooms, "clicked") and not d:
                        rooms.search_state = {}
                    gate, observed = rooms.sample(frame, g)
                    reply(gate)
                    if observed is None:
                        continue
                    if pipe.read(1) != b"Y":
                        if gate["group"] in rooms.readers:rooms.readers[gate["group"]].reset()
                        continue
                    reply(rooms.commit(observed))
                else:
                    reply({"state": "scope"})
            except Exception as exc:  # noqa: BLE001 - no chat data in diagnostics
                reply({"state": "error", "error": type(exc).__name__})


if __name__ == "__main__":
    serve(relay)
