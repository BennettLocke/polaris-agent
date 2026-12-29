"""Optional latest-only B relay. No disk spool, redirects, proxy or response logging."""

import http.client
import json
import re
import threading
import time
from datetime import datetime, timedelta, timezone

URL = "https://ai.513sjbz.com/api/polaris-agent/purchase"
ZONE = timezone(timedelta(hours=8))
SPEC = "坑涧肉桂-SJ00900;100个;55MM×150MM"
WARNINGS = (
    "hidden",
    "loading",
    "empty",
    "incomplete",
    "login",
    "qr",
    "slider",
    "captcha",
    "error",
    "conflict",
    "stale",
)


def day(ts):
    return datetime.fromtimestamp(ts, ZONE).date().isoformat()


def project(msg, captured, conflict=False):
    """Only called after the receiver has validated the original Edge schema."""
    state = "conflict" if conflict else msg.get("alert", msg.get("state"))
    out = {"captured_at": captured, "state": state, "page": 0, "count": 0, "rows": []}
    if state in WARNINGS:
        return out
    if state not in ("visible", "orders"):
        raise ValueError("unsupported source")
    codes = {}
    items = []
    rows = msg["rows"]
    complete = (
        state == "orders" and msg["page"] == msg["pages"] == 1 and msg["total"] <= msg["size"]
    )
    today = day(captured // 1000)
    for row in rows:
        code = codes.setdefault(row["order"], f"B{len(codes) + 1:03}")
        printing = row["printing"]
        if printing == "printed" or row.get("status") == "skip":
            complete = False
            continue
        sku = "SJ00900" if row["sku"] == SPEC else "unknown"
        if state == "orders":
            if not (
                row["status"] == "pending"
                and row["due"]
                and row["due"] <= today
                and row["parcel"]
                and printing == "none"
            ):
                complete = False
                if printing == "none":
                    printing = "unknown"
            elif printing == "none":
                printing = "unprinted"
        if sku == "unknown" or not row["qty"]:
            complete = False
        items.append({"code": code, "sku": sku, "qty": row["qty"] or 0, "printing": printing})
    complete = (
        complete
        and len(rows) <= 15
        and len(rows) == len(codes) == msg["total"]
        and len({r["parcel"] for r in rows}) == len(rows)
    )
    return dict(
        out,
        state="complete" if complete else "visible",
        page=msg["page"],
        count=len(codes),
        rows=items[:15],
    )


def validate_wire(s):
    if (
        set(s) != {"captured_at", "state", "page", "count", "rows"}
        or type(s["captured_at"]) is not int
    ):
        raise ValueError
    if (
        s["state"] not in (*WARNINGS, "visible", "complete")
        or not all(type(s[k]) is int and 0 <= s[k] <= 100 for k in ("page", "count"))
        or type(s["rows"]) is not list
        or len(s["rows"]) > 15
    ):
        raise ValueError
    if s["state"] in WARNINGS and (s["page"] or s["count"] or s["rows"]):
        raise ValueError
    for r in s["rows"]:
        if (
            type(r) is not dict
            or set(r) != {"code", "sku", "qty", "printing"}
            or not re.fullmatch("B[0-9]{3}", r["code"])
            or not 1 <= int(r["code"][1:]) <= s["count"]
            or r["sku"] not in ("SJ00900", "unknown")
            or type(r["qty"]) is not int
            or not 0 <= r["qty"] <= 999
            or r["printing"] not in ("unprinted", "unknown", "partial", "issued")
        ):
            raise ValueError


def sender(url, token_file):
    if url != URL:
        raise ValueError("invalid uplink URL")
    key = token_file.read_text("ascii").strip()
    if not re.fullmatch("[A-Za-z0-9_-]{48}", key):
        raise ValueError("unpaired")

    def post(s):
        validate_wire(s)
        data = json.dumps(
            {"station": "ec2b1005", "worker": "0.25.1", "op": "qianniuSnapshot", "snapshot": s}
        ).encode()
        conn = http.client.HTTPSConnection("ai.513sjbz.com", timeout=4)
        try:
            conn.request(
                "POST",
                "/api/polaris-agent/purchase",
                data,
                {"Authorization": "Bearer " + key, "Content-Type": "application/json"},
            )
            response = conn.getresponse()
            if response.status != 200 or json.loads(response.read(512)).get("ok") is not True:
                raise OSError
        finally:
            conn.close()

    return post


class Relay:
    def __init__(self, post, stale_minutes=20):
        self.post = post
        self.ttl = stale_minutes * 60
        self.latest = None
        self.wake = threading.Event()
        self.retry = 0
        self.next_attempt = 0
        self.last = None
        self.heartbeat = 0

    def offer(self, s):
        validate_wire(s)
        if not self.latest or s["captured_at"] > self.latest["captured_at"]:
            self.latest = s
            self.wake.set()

    def step(self, now):
        s = self.latest
        if not s or now < self.next_attempt:
            return
        captured = s["captured_at"] // 1000
        if now < captured:
            return
        if now - captured >= self.ttl or day(now) != day(captured):
            s = dict(s, state="stale", page=0, count=0, rows=[])
            if self.last == s:
                return
        if (
            self.last
            and now < self.heartbeat
            and dict(s, captured_at=self.last["captured_at"]) == self.last
        ):
            return
        try:
            self.post(s)
        except (OSError, http.client.HTTPException, ValueError, AttributeError):
            self.retry = min(300, self.retry * 2 or 5)
            self.next_attempt = now + self.retry
            print("qianniu uplink unavailable", flush=True)
        else:
            self.retry = 0
            self.last = s
            self.heartbeat = now + 120

    def run(self):
        while True:
            self.wake.wait(5)
            self.wake.clear()
            self.step(int(time.time()))
