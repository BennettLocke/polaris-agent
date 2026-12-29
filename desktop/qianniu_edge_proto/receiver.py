"""Loopback-only fake order collector. All state expires with this process."""

import argparse
import hmac
import json
import re
import secrets
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

LIMIT = 65536
TTL = 300
ZONE = timezone(timedelta(hours=8))
ALERTS = ("login", "qr", "slider", "captcha", "error")
SPECS = {"RED": "红色 M", "BLUE": "蓝色 L", "WHITE": "白色 S"}
FIELDS = {
    "sku": SPECS,
    "orderState": ("pending", "refund", "cancel", "pickup", "unknown"),
    "printState": ("none", "printed", "partial", "unknown"),
    "numberState": ("none", "issued", "unknown"),
    "merge": ("ok", "conflict"),
}
IDS = ("shop", "order", "parcel", "line")
PAGE = {"revision", "updated", "page", "size", "total", "pages", "rows", "filter"}
ROW = set(IDS) | set(FIELDS) | {"qty", "due", "paid"}


def check(ok):
    if not ok:
        raise ValueError("invalid snapshot")


def integer(value, low, high):
    check(type(value) is int and low <= value <= high)


def day(stamp):
    return datetime.fromtimestamp(stamp, ZONE).date().isoformat()


def validate(msg, now):
    check(type(msg) is dict)
    if set(msg) == {"alert"}:
        check(msg["alert"] in ALERTS)
        return
    check(set(msg) == PAGE and msg["filter"] == "ship")
    integer(msg["revision"], 1, 2**53 - 1)
    integer(msg["updated"], 1, now)
    integer(msg["page"], 1, 100)
    integer(msg["size"], 1, 100)
    integer(msg["pages"], 1, 100)
    integer(msg["total"], 0, 10000)
    check(type(msg["rows"]) is list and len(msg["rows"]) <= 100)
    for row in msg["rows"]:
        check(type(row) is dict and set(row) == ROW)
        for key, prefix in zip(IDS, "SOPL"):
            check(isinstance(row[key], str) and re.fullmatch(prefix + r"[0-9]{1,6}", row[key]))
        for key, choices in FIELDS.items():
            check(isinstance(row[key], str) and row[key] in choices)
        integer(row["qty"], 1, 999)
        for key in ("paid", "due"):
            val = row[key]
            if val is not None:
                check(isinstance(val, str) and re.fullmatch(r"20\d\d-\d\d-\d\d", val))
                datetime.strptime(val, "%Y-%m-%d")


def aggregate(rows, today):
    groups = defaultdict(dict)
    locations = defaultdict(set)
    conflicts = set()
    for row in rows:
        shop, order, parcel, line = (row[k] for k in IDS)
        key = shop, parcel
        locations[shop, order, line].add(key)
        prior = groups[key].setdefault((order, line), row)
        if prior != row:
            conflicts.add(key)
    for keys in locations.values():
        if len(keys) > 1:
            conflicts.update(keys)
    counts = Counter()
    review = []
    paid = []
    packages = 0
    for i, (key, lines) in enumerate(groups.items(), 1):
        code = f"B{i:03}"
        items = list(lines.values())
        states = {(r["orderState"], r["printState"], r["numberState"]) for r in items}
        if key in conflicts or len(states) != 1 or any(r["merge"] != "ok" for r in items):
            review.append(code + " 合拆单或记录冲突")
            continue
        state, printing, number = states.pop()
        if state in ("refund", "cancel", "pickup") or printing == "printed":
            continue
        if state != "pending" or printing != "none" or number != "none":
            reason = (
                "部分打印"
                if printing == "partial"
                else "已取号未打"
                if number == "issued" and printing == "none"
                else "状态不明"
            )
            review.append(code + " " + reason)
            continue
        dates = {r["due"] for r in items}
        if None in dates:
            review.append(code + " 缺截止时间")
            continue
        if min(dates) > today:
            continue
        if max(dates) > today:
            review.append(code + " 合单跨发货日")
            continue
        packages += 1
        if any(r["paid"] == today for r in items):
            paid.append(code)
        for r in items:
            counts[SPECS[r["sku"]]] += r["qty"]
    return {
        "待打印包裹数": packages,
        "分规格件数": dict(counts),
        "需人工核对": review,
        "其中今日付款": paid,
    }


class Batch:
    def __init__(self):
        self.revision = 0
        self.pages = {}
        self.alert = None
        self.changed = False

    def accept(self, msg, now):
        validate(msg, now)
        if self.alert:
            return False
        if "alert" in msg:
            self.alert = msg["alert"]
            self.pages.clear()
            return True
        rev = msg["revision"]
        if rev < self.revision:
            return False
        if rev > self.revision:
            self.changed = False
            self.pages.clear()
            self.revision = rev
        page = msg["page"]
        if page in self.pages:
            if self.pages[page] != msg:
                self.changed = True
            return False
        self.pages[page] = msg
        return True

    def summary(self, now):
        result = {"标题": "今日待打印汇总清单", "状态": "清单不全"}
        if self.alert:
            return dict(result, 状态="异常停读 " + self.alert)
        if not self.pages:
            return result
        first = next(iter(self.pages.values()))
        updated = min(p["updated"] for p in self.pages.values())
        result["最早页更新时间"] = datetime.fromtimestamp(updated, ZONE).isoformat()
        if now - updated > TTL or day(now) != day(updated):
            return dict(result, 状态="数据过期")
        size, total, n = (first[k] for k in ("size", "total", "pages"))
        if (
            self.changed
            or not total
            or n != (total + size - 1) // size
            or set(self.pages) != set(range(1, n + 1))
        ):
            return result
        rows = []
        seen = set()
        for i in range(1, n + 1):
            page = self.pages[i]
            if any(page[k] != first[k] for k in ("size", "total", "pages", "updated")):
                return result
            if len(page["rows"]) != min(size, total - (i - 1) * size):
                return result
            keys = {tuple(row[k] for k in IDS) for row in page["rows"]}
            if seen & keys:
                return result
            seen.update(keys)
            rows.extend(page["rows"])
        return dict(result, 状态="分页已核齐", **aggregate(rows, day(now)))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(3)

    def respond(self, status, body=b"", mime="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        return self.headers.get_all("Host") == [f"127.0.0.1:{self.server.server_port}"]

    def paired(self):
        auth = self.headers.get_all("Authorization", [])
        return len(auth) == 1 and hmac.compare_digest(
            auth[0].encode(), b"Bearer " + self.server.token.encode()
        )

    def do_GET(self):
        if not self.local():
            return self.respond(403)
        if self.path == "/summary":
            if not self.paired():
                return self.respond(403)
            with self.server.lock:
                summary = self.server.batch.summary(int(time.time()))
            return self.respond(200, json.dumps(summary, ensure_ascii=False, indent=2).encode())
        if self.path not in ("/fake/page1.html", "/fake/page2.html"):
            return self.respond(404)
        html = (Path(__file__).parent / "fixtures" / self.path.split("/")[-1]).read_text(
            encoding="utf8"
        )
        stamp = self.server.started
        for key, val in {"STAMP": stamp, "TODAY": day(stamp), "LATE": day(stamp - 86400)}.items():
            html = html.replace("{{" + key + "}}", str(val))
        self.respond(200, html.encode(), "text/html")

    def do_POST(self):
        if not (
            self.local()
            and self.path == "/snapshot"
            and self.headers.get_all("Origin") == [self.server.origin]
            and self.paired()
        ):
            return self.respond(403)
        lengths = self.headers.get_all("Content-Length", [])
        if (
            self.headers.get_all("Content-Type") != ["application/json"]
            or "Transfer-Encoding" in self.headers
            or len(lengths) != 1
            or not re.fullmatch("[0-9]{1,8}", lengths[0])
        ):
            return self.respond(400)
        size = int(lengths[0])
        if size > LIMIT:
            return self.respond(413)
        try:
            msg = json.loads(self.rfile.read(size).decode())
            with self.server.lock:
                accepted = self.server.batch.accept(msg, int(time.time()))
        except (ValueError, RecursionError):
            return self.respond(400)
        self.respond(204 if accepted else 409)


def server(extension_id, port=0):
    check(re.fullmatch("[a-p]{32}", extension_id))
    http = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    http.origin = "chrome-extension://" + extension_id
    http.token = secrets.token_hex(32)
    http.batch = Batch()
    http.lock = threading.Lock()
    http.started = int(time.time())
    return http


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("extension_id")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    with server(args.extension_id, args.port) as http:
        base = f"http://127.0.0.1:{http.server_port}"
        print(
            base + "/fake/page1.html", base + "/summary", "配对码", http.token, sep="\n", flush=True
        )
        http.serve_forever()
