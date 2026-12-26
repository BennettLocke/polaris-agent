"""One local transaction per host turn. Only Lab22's authenticated relay uploads events."""
import hashlib
import json
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

if __package__:
    from .safety import Config, FirstReply, Ledger
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from safety import Config, FirstReply, Ledger

REPLY = "在的亲亲"
SHOP = "肆计包装"
AGENT = "北极星"


def flush(folder, call, clock=time.time):
    path = folder / "reception.sqlite"
    if not path.exists():
        return
    with closing(sqlite3.connect(path, timeout=.2)) as db:
        # A killed helper may already have pressed Return. Escalate, never replay.
        row = db.execute("""SELECT id, coalesce(result,'unknown') FROM receptions
            WHERE delivered=0 AND (result IS NOT NULL OR started<?)
            ORDER BY started LIMIT 1""", (clock()-90,)).fetchone()
        if not row:
            return
        reply = call("qianniu", dict(eventId=row[0], result=row[1]))
        if reply.get("ok") is True and reply.get("eventId") == row[0]:
            with db:
                db.execute("UPDATE receptions SET delivered=1 WHERE id=?", (row[0],))


def eligible(view, buyer):
    return (view["nickname"] == view["chatNick"] == buyer and view["single"]
            and view["last"] == "buyer" and view["fresh"] and not view["served"]
            and view["round"] and view["message"] and not view["draft"])


def acknowledged(view, before, buyer):
    return (view["nickname"] == view["chatNick"] == buyer and not view["draft"]
            and view["last"] == "right" and view["text"] == REPLY
            and view["bubbles"] == before["bubbles"] + 1 and not view["red"])


def confirmed(view, before, target):
    receipt = f"由{AGENT}转交给{target.removesuffix('()')}"
    return (view["systems"].count(receipt) > before["systems"].count(receipt)
            and before["listed"] and view["gone"] and view["listReadable"])


class Risk(Exception):
    pass


class ConfigChanged(Exception):
    pass


class Reception:
    def __init__(self, folder, config, probe):
        self.folder = folder
        self.last_skip = {}
        self.engine = FirstReply(config, Ledger(folder / "reception.sqlite"),
                                 alert=lambda data: self.log("halted", reason=data["reason"]))
        self.probe = probe
        self.previous = None

    def log(self, event, **fields):
        # Only local reason codes, counts and pseudonymous IDs. Never dump a probe or config.
        if event == "skip":
            key = fields["skip_reason"]
            now = time.monotonic()
            if now - self.last_skip.get(key, -60) < 60:
                return
            self.last_skip[key] = now
        try:
            with (self.folder / "qianniu-events.jsonl").open("a", encoding="utf8") as out:
                print(json.dumps(dict(at=datetime.now(timezone.utc).isoformat(), event=event,
                                      **fields)), file=out)
        except OSError:
            pass

    def read(self, op, **args):
        self.op = op
        try:
            view = self.probe(op, **args)
        except subprocess.TimeoutExpired:
            if op == "frame":
                return {"skip_reason": "frame_timeout"}
            raise
        if view.get("reason") in ("security_popup", "slider", "offline"):
            raise Risk(view["reason"])
        if op == "frame":
            return view
        if op == "select" and view.get("skip_reason") == "lock_busy":
            return view
        if view.get("blocked") or view.get("skip_reason"):
            raise RuntimeError("unverified")
        return view

    def tick(self):
        c = self.engine.config
        if (not c.enabled or c.dry_run or self.engine.halted or not c.allow_buyers
                or not c.transfer_target or c.transfer_target.strip() != c.transfer_target):
            return
        token = None
        interrupted = False
        result = "unknown"
        try:
            frame = self.read("frame")
            why = frame.get("skip_reason")
            if why not in ("window_changed", "capture_unavailable", "frame_timeout", "window_count", "overlap",
                           "layout", "window_geometry", "focus", "occluded", "lock_busy"):
                if why or frame.get("blocked"):
                    why = "window_unverified"
                elif frame["layout"] != "separate" or frame["anyOverlap"]:
                    why = "overlap" if frame["anyOverlap"] else "layout"
                elif frame["matched"] != 1 or frame["shop"] != SHOP or frame["agent"] != AGENT:
                    self.previous = None
                    why = "identity"
            if why:
                metrics = {k: frame[k] for k in ("matched", "scale", "anyOverlap")
                           if type(frame.get(k)) in (int, float, bool)}
                if frame.get("layout") in ("separate", "unknown", "overlap"):
                    metrics["layout"] = frame["layout"]
                rect = frame.get("rect")
                if isinstance(rect, list) and len(rect) == 4 and all(type(x) is int for x in rect):
                    metrics["rect"] = rect
                self.log("skip", skip_reason=why, **metrics)
                return
            names = [r["buyer"] for r in frame["rows"]]
            if not frame["idle"]:
                self.log("skip", skip_reason="user_active")
                self.previous = set(names)
                return
            old, self.previous = self.previous, set(names)
            if old is None:
                return
            candidates = [n for n in names if n not in old and names.count(n) == 1
                          and self.engine.allowed(n)]
            if not candidates:
                return
            buyer = candidates[0]
            # Leave other edges pending for the next host turn.
            self.previous.difference_update(candidates[1:])
            if self.read("select", buyer=buyer).get("skip_reason"):
                self.previous.discard(buyer)
                self.log("skip", skip_reason="lock_busy")
                return
            before = self.read("chat", buyer=buyer)
            if not eligible(before, buyer):
                self.log("skip", skip_reason="served" if before["served"] else "ineligible")
                return
            ref = hashlib.sha256(buyer.encode()).hexdigest()[:12]
            self.log("hit", buyer_id=ref)
            token = self.engine.ledger.reserve_round(SHOP, buyer, before["round"], max(7200, c.cooldown_seconds))
            if not token:
                self.log("skip", skip_reason="reserved_or_cooldown")
                return
            self.read("reply", buyer=buyer, message=before["message"], round=before["round"])
            after = self.read("chat", buyer=buyer)
            if not acknowledged(after, before, buyer) or not after["listed"]:
                self.op = "reply_unconfirmed"
                return
            self.log("reply", buyer_id=ref)
            target = c.transfer_target
            self.read("open", buyer=buyer)
            popup = self.read("popup", buyer=buyer, target=target)
            if popup["matches"] != 1 or not popup["online"]:
                self.read("cancel", buyer=buyer)
                self.op = "target_unavailable"
                return
            self.read("transfer", buyer=buyer, target=target)
            receipt = False
            for _ in range(3):
                view = self.read("receipt", buyer=buyer)
                receipt |= confirmed(dict(view, gone=True, listReadable=True), after, target)
                if receipt and view["listReadable"] and view["gone"]:
                    self.log("transfer", buyer_id=ref)
                    result = "success"
                    break
        except ConfigChanged:
            self.previous = None
            interrupted = True
            self.log("skip", skip_reason="config_changed")
        except Risk as exc:
            self.engine.observe(str(exc))
        except Exception:
            if not token:
                self.log("error", reason=self.op)
                self.engine.observe("error")
        finally:
            if token:
                if result != "success":
                    self.log("unknown", reason=self.op, buyer_id=ref)
                # Keep the reservation and escalate uncertain delivery, without counting
                # an operator's config change as an execution failure.
                if not interrupted:
                    self.engine.observe("ok" if result == "success" else "error")
                with closing(sqlite3.connect(self.engine.ledger.path)) as db, db:
                    db.execute("UPDATE receptions SET result=? WHERE id=?", (result, token))


def serve(folder):
    path = folder / "qianniu.json"
    armed = folder / "armed"
    session = armed.read_bytes()

    def snapshot():
        try:
            return path.read_bytes()
        except OSError:
            return None

    raw = object()

    def reload_config():
        nonlocal raw
        current = snapshot()
        if raw == current:
            return
        raw = current
        worker.previous = None
        try:
            config = Config(**json.loads((current or b"").decode("utf-8-sig")))
        except (TypeError, ValueError, RecursionError):
            worker.engine.config = Config()
            worker.log("config_invalid", reason="missing_or_invalid")
            return
        worker.engine.config = config
        worker.log("config_reload", enabled=config.enabled, dry_run=config.dry_run,
                   buyers=len(config.allow_buyers))

    helper = Path(__file__).with_name("Observer.exe")

    def probe(op, **args):
        if armed.read_bytes() != session or (folder / "drain").exists():
            raise Risk("offline")
        if snapshot() != raw:
            raise ConfigChanged()
        output = subprocess.run([str(helper), "--reception"], timeout=8, check=True,
                                input=json.dumps(dict(op=op, **args)).encode(),
                                capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        return json.loads(output.stdout.decode("utf-8-sig"))

    worker = Reception(folder, Config(), probe)
    worker.log("startup")
    for line in sys.stdin:
        if line.strip() != "tick":
            break
        reload_config()
        worker.tick()
        print("halted" if worker.engine.halted else "done", flush=True)


if __name__ == "__main__":
    serve(Path(sys.argv[1]))
