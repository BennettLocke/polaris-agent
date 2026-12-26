"""One local transaction per host turn. Only Lab22's authenticated relay uploads events."""
import hashlib
import json
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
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


class Reception:
    def __init__(self, folder, config, probe):
        self.folder = folder
        self.engine = FirstReply(config, Ledger(folder / "reception.sqlite"))
        self.probe = probe
        self.previous = None

    def read(self, op, **args):
        view = self.probe(op, **args)
        if view.get("reason") in ("security_popup", "slider", "offline"):
            raise Risk(view["reason"])
        if view.get("blocked"):
            raise RuntimeError("unverified")
        return view

    def tick(self):
        c = self.engine.config
        if (not c.enabled or c.dry_run or self.engine.halted or not c.allow_buyers
                or not c.transfer_target or c.transfer_target.strip() != c.transfer_target):
            return
        token = None
        result = "unknown"
        try:
            frame = self.read("frame")
            if (frame["layout"] != "separate" or frame["anyOverlap"]
                    or frame["matched"] != 1 or frame["shop"] != SHOP or frame["agent"] != AGENT):
                self.previous = None
                return
            names = [r["buyer"] for r in frame["rows"]]
            if not frame["idle"]:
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
            self.read("select", buyer=buyer)
            before = self.read("chat", buyer=buyer)
            if not eligible(before, buyer):
                return
            token = self.engine.ledger.reserve_round(SHOP, buyer, before["round"], c.cooldown_seconds)
            if not token:
                return
            self.read("reply", buyer=buyer, message=before["message"], round=before["round"])
            after = self.read("chat", buyer=buyer)
            if not acknowledged(after, before, buyer) or not after["listed"]:
                return
            target = c.transfer_target
            self.read("open", buyer=buyer)
            popup = self.read("popup", buyer=buyer, target=target)
            if popup["matches"] != 1 or not popup["online"]:
                self.read("cancel", buyer=buyer)
                return
            self.read("transfer", buyer=buyer, target=target)
            receipt = False
            for _ in range(3):
                view = self.read("receipt", buyer=buyer)
                receipt |= confirmed(dict(view, gone=True, listReadable=True), after, target)
                if receipt and view["listReadable"] and view["gone"]:
                    result = "success"
                    break
        except Risk as exc:
            self.engine.observe(str(exc))
        except Exception:
            if not token:
                self.engine.observe("error")
        finally:
            if token:
                self.engine.observe("ok" if result == "success" else "error")
                with closing(sqlite3.connect(self.engine.ledger.path)) as db, db:
                    db.execute("UPDATE receptions SET result=? WHERE id=?", (result, token))


def serve(folder):
    path = folder / "qianniu.json"
    armed = folder / "armed"
    session = armed.read_bytes()
    config = Config(**json.loads(path.read_text("utf-8-sig")))
    helper = Path(__file__).with_name("Observer.exe")

    def probe(op, **args):
        if (armed.read_bytes() != session or (folder / "drain").exists()
                or Config(**json.loads(path.read_text("utf-8-sig"))) != config):
            raise Risk("offline")
        output = subprocess.run([str(helper), "--reception"], timeout=8, check=True,
                                input=json.dumps(dict(op=op, **args)).encode(),
                                capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        return json.loads(output.stdout.decode("utf-8-sig"))

    worker = Reception(folder, config, probe)
    for line in sys.stdin:
        if line.strip() != "tick":
            break
        worker.tick()
        print("halted" if worker.engine.halted else "done", flush=True)


if __name__ == "__main__":
    serve(Path(sys.argv[1]))
