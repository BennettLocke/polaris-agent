"""Optional latest-only B relay. No disk spool, redirects, proxy or response logging."""

import http.client
import json
import re
import threading
import time
from datetime import datetime, timedelta, timezone

URL = "https://ai.513sjbz.com/api/polaris-agent/purchase"
ZONE = timezone(timedelta(hours=8))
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


# Standalone receiver and bundled contract22 have separate deployment roots.
def safe_spec(value):
    if type(value) is not str or not re.fullmatch(
        r"[一-鿿A-Za-z0-9 +()（）\[\]【】,，、.:：;；_/×*·%\-]{1,80}", value
    ):
        return False
    if value != value.strip() or "  " in value or not re.search("[一-鿿A-Za-z]", value):
        return False
    compact = re.sub("[^一-鿿A-Za-z0-9]", "", value)
    if re.search(
        r"收件|收货|收信|寄件|买家|客户姓名|地址|住址|电话|手机|旺旺|淘宝号|账号|备注|留言|联系|姓名|身份证|证件号|邮编|门牌|小区|单元|街道|先生|女士|微信|快递|物流|运单|订单|交易编号|[省市县路街巷村镇栋楼室]|区.{0,15}[0-9]|[0-9]号|https?|www|[0-9]{7}|[0-9](?:[^一-鿿A-Za-z0-9]*[0-9]){9}|打印状态",
        value,
        re.IGNORECASE,
    ) or re.search(
        r"收件|收货|地址|电话|手机|旺旺|备注|留言|联系|姓名|买家|身份证|微信|订单", compact
    ):
        return False
    return not re.fullmatch("[一-鿿]{1,3}", value) or bool(re.search("[茶盒袋罐装包纸膜色]", value))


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
    complete = msg["page"] == 1 and (
        (state == "visible" and bool(msg.get("total")))
        or (state == "orders" and msg["pages"] == 1 and msg["total"] <= msg["size"])
    )
    today = day(captured // 1000)
    for row in rows:
        code = codes.setdefault(row["order"], f"B{len(codes) + 1:03}")
        printing = row["printing"]
        if printing == "printed" or row.get("status") == "skip":
            complete = False
            continue
        sku = row["sku"] if safe_spec(row["sku"]) and row["sku"] != "规格待核" else "unknown"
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
        if sku == "unknown" or not row["qty"] or printing != "unprinted":
            complete = False
        items.append({"code": code, "sku": sku, "qty": row["qty"] or 0, "printing": printing})
    complete = (
        complete
        and len(rows) <= 15
        and len(rows) == len(codes) == msg["total"]
        and (state == "visible" or len({r["parcel"] for r in rows}) == len(rows))
    )
    return dict(
        out,
        state="complete" if complete else "visible",
        page=msg["page"],
        count=len(codes),
        rows=items[:15],
    )


def transport(snapshot, msg):
    """Relay-only metadata, never part of the desktop work reminder."""
    if snapshot["state"] not in ("complete", "visible", "hidden") or "session" not in msg:
        return snapshot
    wire = dict(snapshot, source=msg["session"].replace("-", ""))
    if msg.get("total") and snapshot["state"] != "hidden":
        wire["total"] = msg["total"]
    return wire


def validate_wire(s):
    s = s.copy()
    if "source" in s:
        source = s.pop("source")
        if (
            type(source) is not str
            or not re.fullmatch("[a-f0-9]{32}", source)
            or s.get("state") not in ("complete", "visible", "hidden")
        ):
            raise ValueError
    if "total" in s:
        total = s.pop("total")
        if (
            s["state"] not in ("visible", "complete")
            or type(total) is not int
            or not 1 <= s["count"] <= total <= 10000
        ):
            raise ValueError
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
            or not safe_spec(r["sku"])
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

    def post(s, *, refresh=False):
        if refresh:
            body = {"op": "qianniuRefresh", "result": s}
        else:
            validate_wire(s)
            body = {"op": "qianniuSnapshot", "snapshot": s}
        data = json.dumps(
            {"station": "ec2b1005", "worker": "0.25.1", **body},
            ensure_ascii=False,
            separators=(",", ":"),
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
            if response.status != 200:
                raise OSError
            reply = json.loads(response.read(512))
            if reply.get("ok") is not True:
                raise OSError
            return reply.get("command")
        finally:
            conn.close()

    return post


class Relay:
    def __init__(self, post, stale_minutes=20):
        self.post = post
        self.ttl = stale_minutes * 60
        self.latest = None
        self.pending_hidden = None
        self.wake = threading.Event()
        self.retry = 0
        self.next_attempt = 0
        self.last = None
        self.heartbeat = 0

    def offer(self, s):
        validate_wire(s)
        if (
            s["state"] == "hidden"
            and s.get("source")
            and self.latest
            and self.latest.get("source") == s["source"]
            and self.latest["state"] in ("complete", "visible")
            and self.latest != self.last
        ):
            # Never coalesce an unsent order change into a visibility event.
            self.pending_hidden = s
            return
        if not self.latest or s["captured_at"] > self.latest["captured_at"]:
            self.pending_hidden = None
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
            s = dict(captured_at=s["captured_at"], state="stale", page=0, count=0, rows=[])
            if self.last == s:
                return
        if (
            self.last
            and (not s.get("source") or self.last == s)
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
            pending = self.pending_hidden
            if self.latest is s and pending:
                self.offer(pending)

    def run(self):
        while True:
            self.wake.wait(5)
            self.wake.clear()
            self.step(int(time.time()))
