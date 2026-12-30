"""Single-use refresh mailbox shared by console request threads via SQLite."""

import secrets
import sqlite3
import time
from contextlib import closing

import purchase as p
import qianniu_print as printing
from contract22 import check

KEY = "qianniuRefresh"
TIMEOUT = 28000
ERRORS = {
    "missing": "未找到千牛订单标签页",
    "multiple": "存在多个千牛订单标签页，请只保留一个",
    "login": "千牛登录失效，请人工登录并重新配对",
    "qr": "千牛需要扫码登录，请人工处理",
    "slider": "千牛触发滑块验证，请人工处理",
    "captcha": "千牛触发安全验证，请人工处理",
    "stopped": "扩展已停报，请人工检查并重新配对",
    "error": "千牛页面异常或加载失败，请人工检查",
    "incomplete": "千牛页面结构异常，无法核实清单",
    "empty": "千牛空表，无法核实订单总数",
    "conflict": "千牛页面会话冲突，请检查标签页",
    "cooldown": "千牛刷新冷却中，请至少间隔 60 秒",
}
EXPIRED = "千牛刷新超时（28 秒），未发送，请检查本地桥和扩展"


def millis():
    return time.time_ns() // 1000000


def start(db):
    now = millis()
    previous = p.cfg(db, KEY)
    check(not previous or now - previous["command"]["requested_at"] >= 60000, ERRORS["cooldown"])
    command = {"refresh_nonce": secrets.token_hex(16), "requested_at": now}
    p.put(db, KEY, {"command": command, "status": "pending"})
    return command


def exchange(db, result):
    job = p.cfg(db, KEY)
    now = millis()
    if not job or now >= job["command"]["requested_at"] + TIMEOUT:
        check(result is None, EXPIRED)
        return {"ok": True}
    command = job["command"]
    if result is None:
        if job["status"] != "pending":
            return {"ok": True}
        p.put(db, KEY, dict(job, status="claimed"))
        return {"ok": True, "command": command}
    check(job["status"] == "claimed" and type(result) is dict and result["command"] == command)
    state = result["state"]
    if state in ERRORS:
        check(set(result) == {"command", "state"})
    else:
        check(state == "stable" and set(result) == {"command", "state", "snapshot"})
        s = result["snapshot"]
        check(s["state"] in ("visible", "complete"))
        check(command["requested_at"] < s["captured_at"] <= now)
        printing.receive(db, s, refreshed=True)
        job["capture"] = s["captured_at"]
    p.put(db, KEY, dict(job, status=state))
    return {"ok": True}


def exchange_at(path, result):
    # Idle bridge polls must not run unrelated scheduler/queue maintenance.
    with closing(sqlite3.connect(path, timeout=2)) as db, db:
        db.row_factory = sqlite3.Row
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='config'").fetchone():
            check(result is None)
            return {"ok": True}
        db.execute("BEGIN IMMEDIATE")
        return exchange(db, result)


def trial(path, body, actor):
    deadline = time.monotonic() + TIMEOUT / 1000
    with p.store(path) as db:
        printing.check_trial(db, body)
        command = start(db)
    # Release BEGIN IMMEDIATE so the relay and ordinary device polls can proceed.
    while time.monotonic() < deadline:
        time.sleep(0.2)
        with closing(sqlite3.connect(path, timeout=1)) as reader:
            reader.row_factory = sqlite3.Row
            job = p.cfg(reader, KEY)
            check(
                job["command"] == command and millis() < command["requested_at"] + TIMEOUT, EXPIRED
            )
            status = job["status"]
            if status in ("pending", "claimed"):
                continue
            check(status == "stable", ERRORS.get(status, ERRORS["error"]))
        with p.store(path) as db:
            check(millis() < command["requested_at"] + TIMEOUT and p.cfg(db, KEY) == job, EXPIRED)
            current = p.cfg(db, "qianniuSnapshot")
            check(
                current["captured_at"] == job["capture"]
                and current["state"] in ("visible", "complete"),
                "千牛快照已变化，未发送",
            )
            if not current["count"]:
                return {
                    "ok": True,
                    "job_id": None,
                    "nothing_to_print": True,
                    "qianniuPrintReminder": printing.snapshot(db),
                }
            check(current["rows"], "本页无待打明细，分页总数未核实，未发送")
            check(
                printing.local(current["captured_at"] // 1000).date()
                == printing.local(p.clock()).date(),
                "千牛快照已跨日，未发送",
            )
            cfg = printing.check_trial(db, body)
            job_id = printing.enqueue(db, cfg, p.clock(), actor, True)
            return {"ok": True, "job_id": job_id, "qianniuPrintReminder": printing.snapshot(db)}
    raise ValueError(EXPIRED)
