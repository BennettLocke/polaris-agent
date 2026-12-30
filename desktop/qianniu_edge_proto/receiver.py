"""Loopback-only read-only order collector. All state expires with this process."""

import argparse
import hmac
import http.client
import json
import re
import secrets
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

if __package__:
    from . import uplink
else:
    import uplink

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
    if msg.get("filter") == "fusion":
        return validate_live(msg)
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


LIVE_FIELDS = {"order", "parcel", "sku", "qty", "printing", "status", "paid", "due"}
TABLE_CLASSES = {
    "next-table",
    "next-table-header",
    "next-table-body",
    "next-table-lock-left",
    "next-table-lock-right",
    "next-table-fixed-left",
    "next-table-fixed-right",
    "order-card",
    "order-item",
}
DOM_COUNTS = {"nextRowCount", "roleRowCount", "iframeCount", "cardCount"}
TABLE_COUNTS = {"thCount", "trCount", "tbodyTrCount", "tdMaxInRow"}


safe_spec = uplink.safe_spec


def validate_structure(diag):
    for field in DOM_COUNTS:
        integer(diag[field], 0, 9999)
    tables = diag["tableSummaries"]
    check(type(tables) is list and len(tables) == min(diag["tablesCount"], 12))
    for table in tables:
        check(type(table) is dict and set(table) == TABLE_COUNTS | {"topClasses"})
        for field in TABLE_COUNTS:
            integer(table[field], 0, 9999)
        names = table["topClasses"]
        check(type(names) is list and len(names) <= len(TABLE_CLASSES))
        check(all(isinstance(n, str) and n in TABLE_CLASSES for n in names))


REASONS = {
    "table": "dom_busy no_table no_header columns multiple_bodies multiple_tables table_busy no_rows card_shape",
    "pagination": "invalid_pager multiple_pagers empty_row single_cell no_pager row_limit",
    "rows": "row_shape order_id cell",
}


def diagnostic_text(diag):
    text = (
        f"{diag['stage']}/{diag['reason']} "
        f"tablesCount={diag['tablesCount']} rowsCount={diag['rowsCount']}"
    )
    if "tableSummaries" in diag:
        text += " " + json.dumps(
            {k: diag[k] for k in sorted(DOM_COUNTS | {"tableSummaries"})}, separators=(",", ":")
        )
    return text


def validate_live(msg):
    base = {"filter", "session", "state"}
    check(
        isinstance(msg.get("session"), str)
        and re.fullmatch(
            r"[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}", msg["session"]
        )
    )
    if msg.get("state") == "hidden":
        check(set(msg) == base)
        return
    if msg.get("state") in ("loading", "empty", "incomplete"):
        if "diagnostic" in msg:
            base.add("diagnostic")
            diag = msg["diagnostic"]
            fields = {"stage", "reason", "tablesCount", "rowsCount"}
            check(type(diag) is dict)
            extended = "tableSummaries" in diag
            if extended:
                fields |= DOM_COUNTS | {"tableSummaries"}
            check(set(diag) == fields)
            check(isinstance(diag["stage"], str) and diag["stage"] in REASONS)
            check(diag["reason"] in REASONS[diag["stage"]].split())
            integer(diag["tablesCount"], 0, 999)
            integer(diag["rowsCount"], 0, 9999)
            if extended:
                validate_structure(diag)
        check(set(msg) == base)
        return
    if msg.get("state") == "visible":
        if "total" in msg:
            base.add("total")
            integer(msg["total"], 1, 10000)
        check(set(msg) == base | {"page", "rows"})
        integer(msg["page"], 1, 100)
        check(type(msg["rows"]) is list and 0 < len(msg["rows"]) <= 100)
        for row in msg["rows"]:
            check(type(row) is dict and set(row) == {"order", "sku", "qty", "printing"})
            integer(row["order"], 1, 100000)
            if row["qty"] is not None:
                integer(row["qty"], 1, 999)
            check(row["sku"] is None or safe_spec(row["sku"]))
            check(row["printing"] in ("unprinted", "printed", "partial", "issued", "unknown"))
        return
    check(
        set(msg) == base | {"page", "size", "pages", "total", "rows"} and msg["state"] == "orders"
    )
    for key in ("page", "size", "pages"):
        integer(msg[key], 1, 100)
    integer(msg["total"], 1, 10000)
    check(type(msg["rows"]) is list and 0 < len(msg["rows"]) <= 100)
    for row in msg["rows"]:
        check(type(row) is dict and set(row) == LIVE_FIELDS)
        integer(row["order"], 1, 100000)
        if row["parcel"] is not None:
            integer(row["parcel"], 1, 100000)
        if row["qty"] is not None:
            integer(row["qty"], 1, 999)
        sku = row["sku"]
        check(sku is None or (safe_spec(sku)))
        check(row["printing"] in ("none", "printed", "partial", "issued", "unknown"))
        check(row["status"] in ("pending", "skip", "unknown"))
        for key in ("paid", "due"):
            date = row[key]
            if date is not None:
                check(isinstance(date, str) and re.fullmatch(r"20\d\d-\d\d-\d\d", date))
                datetime.strptime(date, "%Y-%m-%d")


def live_summary(rows, today):
    groups = defaultdict(list)
    parcels = defaultdict(set)
    for row in rows:
        groups[row["order"]].append(row)
        parcels[row["parcel"]].add(row["order"])
    review, packages, paid = [], [], []
    counts = Counter()
    for i, lines in enumerate(groups.values(), 1):
        code = f"B{i:03}"
        first = lines[0]
        parcel = first["parcel"]
        reasons = []
        if len({(r["status"], r["printing"], r["parcel"], r["due"]) for r in lines}) > 1:
            reasons.append("合拆单或状态冲突")
        elif first["status"] == "skip" or first["printing"] == "printed":
            continue
        if len({(r["sku"], r["qty"]) for r in lines}) < len(lines):
            reasons.append("疑似重复子单")
        if first["printing"] != "none":
            reasons.append(
                {"partial": "部分打印", "issued": "已取号未打"}.get(
                    first["printing"], "打印或取号状态不明"
                )
            )
        if first["status"] != "pending":
            reasons.append("交易状态不明")
        if not parcel or len(parcels[parcel]) != 1:
            reasons.append("包裹归属待确认")
        if not first["due"]:
            reasons.append("缺发货期限")
        if any(not r["sku"] or not r["qty"] for r in lines):
            reasons.append("规格或数量不明")
        items = "、".join(f"{r['sku'] or '规格待核'} × {r['qty'] or '?'}" for r in lines)
        if reasons:
            review.append(f"{code} {items}（{'、'.join(reasons)}）")
        elif first["due"] <= today:
            packages.append(f"{code} {items}")
            if any(r["paid"] == today for r in lines):
                paid.append(code)
            for r in lines:
                counts[r["sku"]] += r["qty"]
    return {
        "待打印包裹数": len(packages),
        "分规格件数": dict(counts),
        "包裹明细": packages,
        "需人工核对": review,
        "其中今日付款": paid,
    }


def checklist(summary):
    lines = ["今日待打印快递清单", summary["状态"]]
    if "提示" in summary:
        lines.append(summary["提示"])
    if "诊断" in summary:
        lines.append(diagnostic_text(summary["诊断"]))
    if summary.get("结构原因"):
        lines.append("结构原因 " + json.dumps(summary["结构原因"], sort_keys=True))
    if "当前页明细" in summary:
        lines.extend(summary["当前页明细"])
    if summary.get("当前页明细"):
        return "\n".join(lines)
    if "待打印包裹数" not in summary:
        return "\n".join(lines + ["需人工核对，暂不报总数。"])
    items = summary.get("包裹明细")
    if items is None:
        items = [f"{sku} × {qty}" for sku, qty in summary["分规格件数"].items()]
    lines.extend(f"{i}. {item}" for i, item in enumerate(items, 1))
    lines.append(f"已核实总包裹数 {summary['待打印包裹数']}（不含待核对项）")
    review = summary["需人工核对"]
    lines.append(f"需人工核对 {len(review)} 项")
    return "\n".join(lines + review)


class Batch:
    def __init__(self):
        self.hidden = False
        self.diagnostic = None
        self.session = None
        self.started = None
        self.state = None
        self.mixed = False
        self.revision = 0
        self.pages = {}
        self.alert = None
        self.changed = False

    def accept(self, msg, now):
        if msg == {"filter": "fusion", "state": "hidden"} and not self.alert:
            self.hidden = True
            return True
        validate(msg, now)
        if msg.get("state") == "hidden" and not self.alert:
            if self.session and self.session != msg["session"]:
                self.mixed = True
                return False
            self.hidden = True
            return True
        self.hidden = False
        if self.alert:
            return False
        if "alert" in msg:
            self.alert = msg["alert"]
            self.pages.clear()
            return True
        if msg["filter"] == "fusion":
            if self.revision or (self.session and self.session != msg["session"]):
                self.mixed = True
                return False
            self.session = msg["session"]
            self.state = msg["state"]
            self.diagnostic = msg.get("diagnostic")
            if self.state == "visible":
                self.started = self.started or now
                self.pages = {msg["page"]: msg}
                return True
            if self.state != "orders":
                # A slow page transition must hide totals while preserving earlier pages.
                if self.state != "loading":
                    self.pages.clear()
                return True
            if any(p["state"] == "visible" for p in self.pages.values()):
                self.pages.clear()
            if self.started is None:
                self.started = now
            page = msg["page"]
            if page in self.pages and self.pages[page] != msg:
                self.changed = True
            self.pages[page] = msg
            return True
        if self.session:
            self.mixed = True
            return False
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
        if self.hidden:
            return dict(result, 状态="页面已隐藏，请人工核对千牛页面")
        if self.mixed:
            return result
        if self.state == "visible":
            if now - self.started > TTL or day(now) != day(self.started):
                return dict(result, 状态="数据过期")
            labels = {
                "unprinted": "快递单未打",
                "printed": "快递单已打",
                "partial": "部分打印",
                "issued": "已取号未打",
                "unknown": "打印状态不明",
            }
            page = next(iter(self.pages.values()))
            codes = {}
            lines = []
            for row in page["rows"]:
                code = codes.setdefault(row["order"], f"B{len(codes) + 1:03}")
                lines.append(
                    f"{code} {row['sku'] or '规格待核'} × {row['qty'] or '?'}（{labels[row['printing']]}）"
                )
            total = page.get("total")
            covered = page["page"] == 1 and total == len(codes)
            suffix = "本页已读齐" if covered else "未自动翻页"
            coverage = f"共 {total} 笔（{suffix}）" if total else "分页总数待核对"
            if covered:
                result["状态"] = "本页订单已读齐，仍需核对包裹"
            reasons = Counter()
            for row in page["rows"]:
                if not row["sku"]:
                    reasons["spec_missing_or_unsafe"] += 1
                if not row["qty"]:
                    reasons["quantity_missing_or_ambiguous"] += 1
            return dict(
                result,
                结构原因=dict(reasons),
                当前页明细=lines,
                提示=f"第 {page['page']} 页可见 {len(codes)} 笔 / {coverage}，包裹数待核对",
            )
        if self.diagnostic:
            result["诊断"] = self.diagnostic
        elif self.session and self.state != "orders":
            result["提示"] = "旧版快照无诊断，请重新加载扩展后打开订单页"
        if self.session and self.state != "orders":
            return dict(
                result,
                状态={"loading": "加载中", "empty": "空表，未核实总数", "incomplete": "清单不全"}[
                    self.state
                ],
            )
        if not self.pages:
            return result
        first = next(iter(self.pages.values()))
        updated = self.started or min(p["updated"] for p in self.pages.values())
        result["首次采集时间" if self.session else "最早页更新时间"] = datetime.fromtimestamp(
            updated, ZONE
        ).isoformat()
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
            fields = (
                ("size", "total", "pages")
                if self.session
                else ("size", "total", "pages", "updated")
            )
            if any(page[k] != first[k] for k in fields):
                return result
            if self.session:
                keys = {row["order"] for row in page["rows"]}
                count = len(keys)
            else:
                keys = {tuple(row[k] for k in IDS) for row in page["rows"]}
                count = len(page["rows"])
            if count != min(size, total - (i - 1) * size):
                return result
            if seen & keys:
                return result
            seen.update(keys)
            rows.extend(page["rows"])
        summarize = live_summary if self.session else aggregate
        return dict(result, 状态="分页已核齐", **summarize(rows, day(now)))


FAILURES = (*ALERTS, "missing", "multiple", "stopped", "cooldown", "incomplete", "empty")


def refresh(http, msg):
    """One authenticated pull or completion. Never hold the batch lock across HTTPS."""
    check(http.relay is not None and type(msg) is dict)
    if not msg:
        command = http.relay.post(None, refresh=True)
        if not command:
            return {}
        check(type(command) is dict and set(command) == {"requested_at", "refresh_nonce"})
        check(re.fullmatch("[0-9a-f]{32}", command["refresh_nonce"]))
        integer(command["requested_at"], 1, 4102444799999)
        with http.lock:
            http.command = command
            http.claimed_at = int(time.time() * 1000)
        return command
    with http.lock:
        command = http.command
        check(command and msg["command"] == command)
        now = int(time.time() * 1000)
        check(http.claimed_at <= now < http.claimed_at + 28000)
        state = msg["state"]
        result = {"command": command, "state": state}
        if state in FAILURES:
            check(set(msg) == {"command", "state"})
            if state in ALERTS:
                http.batch.accept({"alert": state}, now // 1000)
                http.relay.offer(uplink.project({"alert": state}, now))
        else:
            check(state == "stable" and set(msg) == {"command", "state", "page"})
            page = msg["page"]
            check(type(page) is dict and page.get("filter") == "fusion")
            stamp = page.pop("captured_at")
            integer(stamp, http.claimed_at + 1, now)
            check(page["state"] in ("orders", "visible", "zero"))
            if page["state"] == "zero":
                check(set(page) == {"filter", "session", "state"})
                page["state"] = "empty"
                snapshot = {
                    "captured_at": stamp,
                    "state": "complete",
                    "count": 0,
                    "page": 1,
                    "rows": [],
                }
            else:
                snapshot = None
            # Only a validated post-reload document may replace a prior session.
            batch = Batch()
            check(batch.accept(page, now // 1000))
            if http.batch.alert or http.batch.session == batch.session or http.batch.revision:
                result["state"] = "conflict"
            else:
                result.update(claimed_at=http.claimed_at, reported_at=now)
                result["snapshot"] = snapshot or uplink.project(page, stamp)
                result["snapshot"] = uplink.transport(result["snapshot"], page)
                uplink.validate_wire(result["snapshot"])
                http.batch = batch
                # The passive relay must not keep retrying the retired document.
                http.relay.latest = None
                http.relay.pending_hidden = None
        http.command = None
    http.relay.post(result, refresh=True)
    return {}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(3)

    def respond(self, status, body=b"", mime="application/json", *, reason="ok"):
        # Never log raw URLs, headers, bodies, identifiers or exception messages.
        stamp = datetime.now(ZONE).isoformat(timespec="seconds")
        print(f"{stamp} {self.command} {status} {reason}", flush=True)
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
            return self.respond(403, reason="host")
        if self.path in ("/summary", "/checklist"):
            if not self.paired():
                return self.respond(403, reason="auth")
            with self.server.lock:
                summary = self.server.batch.summary(int(time.time()))
            if self.path == "/checklist":
                return self.respond(200, checklist(summary).encode(), "text/plain")
            return self.respond(200, json.dumps(summary, ensure_ascii=False, indent=2).encode())
        if self.path not in ("/fake/page1.html", "/fake/page2.html"):
            return self.respond(404, reason="path")
        html = (Path(__file__).parent / "fixtures" / self.path.split("/")[-1]).read_text(
            encoding="utf8"
        )
        stamp = self.server.started
        for key, val in {"STAMP": stamp, "TODAY": day(stamp), "LATE": day(stamp - 86400)}.items():
            html = html.replace("{{" + key + "}}", str(val))
        self.respond(200, html.encode(), "text/html")

    def do_POST(self):
        if not self.local() or self.path not in ("/snapshot", "/refresh"):
            return self.respond(403, reason="endpoint")
        if self.headers.get_all("Origin") != [self.server.origin]:
            return self.respond(403, reason="origin")
        if not self.paired():
            return self.respond(403, reason="auth")
        lengths = self.headers.get_all("Content-Length", [])
        if (
            self.headers.get_all("Content-Type") != ["application/json"]
            or "Transfer-Encoding" in self.headers
            or len(lengths) != 1
            or not re.fullmatch("[0-9]{1,8}", lengths[0])
        ):
            return self.respond(400, reason="headers")
        size = int(lengths[0])
        if size > LIMIT:
            return self.respond(413, reason="size")
        try:
            msg = json.loads(self.rfile.read(size).decode())
            if self.path == "/refresh":
                reply = refresh(self.server, msg)
                return self.respond(200, json.dumps(reply).encode(), reason="refresh")
            with self.server.lock:
                now = int(time.time())
                check(type(msg) is dict)
                stamp = (
                    msg.pop("captured_at", None) if isinstance(self.server.batch, Batch) else None
                )
                if stamp is not None:
                    integer(stamp, 1, int(time.time() * 1000))
                    check(msg.get("filter") == "fusion" or "alert" in msg)
                if self.server.relay:
                    check(stamp is not None)
                accepted = self.server.batch.accept(msg, now)
                if self.server.relay and (accepted or self.server.batch.mixed):
                    wire = uplink.project(msg, stamp, self.server.batch.mixed)
                    self.server.relay.offer(uplink.transport(wire, msg))

        except (OSError, http.client.HTTPException):
            return self.respond(503, reason="offline")
        except (ValueError, RecursionError, KeyError, TypeError, AttributeError):
            return self.respond(400, reason="schema")
        reason = diagnostic_text(msg["diagnostic"]) if "diagnostic" in msg else "snapshot"
        self.respond(204 if accepted else 409, reason=reason if accepted else "batch_conflict")


def server(extension_id, port=0):
    check(re.fullmatch("[a-p]{32}", extension_id))
    http = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    http.origin = "chrome-extension://" + extension_id
    http.token = secrets.token_hex(32)
    http.batch = Batch()
    http.command = None
    http.relay = None
    http.lock = threading.Lock()
    http.started = int(time.time())
    return http


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("extension_id")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--uplink-url")
    parser.add_argument("--token-file", type=Path)
    parser.add_argument("--stale-minutes", type=int, choices=range(5, 31), default=20)
    args = parser.parse_args()
    if bool(args.uplink_url) != bool(args.token_file):
        parser.error("uplink URL and token file must be supplied together")
    with server(args.extension_id, args.port) as http:
        if args.uplink_url:
            http.relay = uplink.Relay(
                uplink.sender(args.uplink_url, args.token_file), args.stale_minutes
            )
            threading.Thread(target=http.relay.run, daemon=True).start()
        base = f"http://127.0.0.1:{http.server_port}"
        print(
            base + "/fake/page1.html",
            base + "/summary",
            base + "/checklist",
            "配对码",
            http.token,
            sep="\n",
            flush=True,
        )
        http.serve_forever()
