"""B station snapshots and low-priority, independently verified work reminders."""

import re
import secrets
import time
from datetime import datetime

import purchase as p
import reminder37 as shared
from contract22 import ROOMS, check, print_text, render, split_print_upload

KEY = "qianniuPrintReminder"
DEFAULT = {
    "enabled": False,
    "target_group": "",
    "time": "17:00",
    "stale_minutes": 20,
    "send_warnings": False,
    "note": "",
    "revision": 0,
}


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS qianniu_print_runs(
        id TEXT PRIMARY KEY, job_id TEXT UNIQUE, target_group TEXT, is_test INTEGER,
        status TEXT, error TEXT, created_at INTEGER, updated_at INTEGER,
        preview_text TEXT, revision INTEGER)""")


def settings(db):
    return p.cfg(db, KEY, DEFAULT.copy())


def groups(db):
    names = [r["name"] for r in p.rooms(db) if r["enabled"] and r["role"] != "只读"]
    return names + [
        r["name"]
        for r in p.discovery.catalog(db).values()
        if p.discovery.verified(r) and r["mode"] == "工作群" and r["duty"] is False
    ]


def resolve_destination(db, cfg):
    name = cfg["target_group"]
    check(name, "请先绑定千牛提醒目标群")
    # Reuse only existing verified work groups. No new classification or binding proof here.
    return shared.resolve_destination(
        db, dict(cfg, formal=name not in ROOMS, proved=name in groups(db))
    )


MAX_SKEW = 120000
CLOCK_ERROR = "B 工位与服务器时钟偏移超过 120 秒，请校准时间后再试"


def millis():
    return time.time_ns() // 1000000


def receive(db, s, *, normalized=None):
    # Reject invalid wire values even when the browser or bridge was bypassed.
    if isinstance(s, dict) and s.get("state") in ("blocked", "stopped"):
        s = dict(s, state="error")
    s, source, total = split_print_upload(s)
    check(normalized is not None or s["state"] != "complete" or s["count"])
    check(all(r["sku"] != "规格待核" for r in s["rows"]), "请使用 unknown 标记缺失规格")
    now = p.clock()
    raw = s["captured_at"]
    check(s["state"] != "missing" and raw >= 946684800000)
    old = p.cfg(db, "qianniuSnapshot")
    page = p.cfg(db, "qianniuPage", {})
    hidden = (
        s["state"] == "hidden"
        and source
        and source == page.get("source")
        and old
        and old["state"] in ("visible", "complete")
    )
    # Compare B timestamps before normalization so retries cannot renew a capture.
    previous = p.cfg(db, "qianniuSourceTime", old["captured_at"] if old else None)
    if old and raw <= previous:
        check(raw == previous and normalized is None)
        replay = dict(s, captured_at=old["captured_at"], received_at=old["received_at"])
        if s["state"] == "stale":
            p.put(db, "qianniuSnapshot", replay)
        elif hidden:
            check(page["hidden"])
        else:
            check(source == page.get("source", "") and total == page.get("total"))
            check(replay == old and (not page.get("hidden") or old["state"] == "hidden"))
        return {"ok": True, "received_at": old["received_at"]}
    if normalized is None:
        now_ms = millis()
        check(raw <= now_ms + MAX_SKEW, CLOCK_ERROR)
        if hidden:
            # Advance only the replay watermark. Never extend either snapshot clock.
            p.put(db, "qianniuSourceTime", raw)
            p.put(db, "qianniuPage", dict(page, hidden=True))
            return {"ok": True, "received_at": old["received_at"]}
        normalized = min(raw, now_ms)
        if old and normalized <= old["captured_at"]:
            # A slow B clock may follow a server-normalized refresh.
            normalized = min(now_ms, old["captured_at"] + raw - previous)
    check(not old or normalized > old["captured_at"])
    s = dict(s, captured_at=normalized)
    p.put(db, "qianniuSourceTime", raw)
    p.put(db, "qianniuPage", {"source": source, "hidden": s["state"] == "hidden", "total": total})
    p.put(db, "qianniuSnapshot", dict(s, received_at=now))
    return {"ok": True, "received_at": now}


def local(ts):
    return datetime.fromtimestamp(ts, shared.TZ)


def compose(db, cfg, now, test):
    s = p.cfg(db, "qianniuSnapshot")
    captured = s["captured_at"] // 1000 if s else None
    stale = (
        not s
        or s["state"] == "stale"
        or (p.cfg(db, "qianniuPage", {}).get("source") and now - captured >= 300)
        or not 0 <= now - captured < cfg["stale_minutes"] * 60
        or local(now).date() != local(captured).date()
    )
    if stale:
        data = {
            "state": "stale" if s else "missing",
            "captured_at": s["captured_at"] if s else 1,
            "count": 0,
            "page": 0,
            "rows": [],
        }
    else:
        data = {k: v for k, v in s.items() if k != "received_at"}
    payload = {
        "qianniu_print": data,
        "is_test": test,
        "note": cfg["note"],
        "updated": local(captured).strftime("%Y-%m-%d %H:%M") if s else "未收到",
    }
    return payload, stale, data["state"] != "complete"


def coverage(db, payload):
    s = payload["qianniu_print"]
    if s["state"] not in ("visible", "complete"):
        return ""
    total = p.cfg(db, "qianniuPage", {}).get("total")
    if total is None:
        return ""
    suffix = "本页已读齐" if s["page"] == 1 and s["count"] == total else "未自动翻页"
    return f"第 {s['page']} 页可见 {s['count']} 笔 / 共 {total} 笔（{suffix}）"


def snapshot(db):
    cfg = settings(db)
    payload, stale, warning = compose(db, cfg, p.clock(), False)
    runs = db.execute("SELECT * FROM qianniu_print_runs ORDER BY rowid DESC LIMIT 10")
    return {
        "config": cfg,
        "groups": groups(db),
        "snapshot": p.cfg(db, "qianniuSnapshot"),
        "hidden": p.cfg(db, "qianniuPage", {}).get("hidden", False),
        "coverage": coverage(db, payload),
        "is_stale": stale,
        "warning": warning,
        "state": payload["qianniu_print"]["state"],
        "preview_text": print_text(payload),
        "runs": [dict(r) for r in runs],
    }


def enqueue(db, cfg, now, actor, test):
    payload, _, warning = compose(db, cfg, now, test)
    key = "qn-test-" + secrets.token_hex(12) if test else "qn-" + local(now).strftime("%Y%m%d-%H%M")
    if db.execute("SELECT 1 FROM qianniu_print_runs WHERE id=?", (key,)).fetchone():
        return
    job = None
    reason = ""
    try:
        check(
            payload["qianniu_print"]["state"] != "complete" or payload["qianniu_print"]["count"],
            "没有待打印订单",
        )
        check(not warning or cfg["send_warnings"], "数据需核对，请先允许发送异常或不全提醒")
        dest = resolve_destination(db, cfg)
        check(not p.cfg(db, "paused") and not p.center.session(db), "请先恢复普通队列")
        device = p.cfg(db, "device", {})
        check(device.get(KEY) and 0 <= now - device["at"] <= 22, "B 工位离线或未升级千牛提醒")
        seq = p.cfg(db, "seq", 2200) + 1
        check(seq <= 9999, "通知编号已用尽")
        payload.update({k: dest[k] for k in ("group", "formal", "revision")})
        task = shared.make_task(payload, dest["room"], seq)
        job = secrets.token_hex(16)
        task.update(id=job, config=p.cfg(db, "revision", 1))
        db.execute(
            """INSERT INTO jobs(id,batch,ord,rev,state,created,until,updated,data,actor)
            VALUES(?,?,?,1,'queued',?,?,?,?,?)""",
            (job, secrets.token_hex(8), key, now, now + 300, now, p.enc(task), actor),
        )
        p.put(db, "seq", seq)
        p.log(db, job, "queued", actor)
    except ValueError as exc:
        if test:
            raise
        reason = str(exc)[:80]
    db.execute(
        "INSERT INTO qianniu_print_runs VALUES(?,?,?,?,?,?,?,?,?,?)",
        (
            key,
            job,
            cfg["target_group"],
            int(test),
            "queued" if job else "skipped",
            reason,
            now,
            now,
            print_text(payload),
            cfg["revision"],
        ),
    )
    p.log(db, key, "qianniuPrintTest" if test else "qianniuPrintSchedule", actor)
    return job


def tick(path, now):
    with p.store(path) as db:
        cfg = settings(db)
        if cfg["enabled"] and local(now).strftime("%H:%M") == cfg["time"]:
            enqueue(db, cfg, now, 0, False)


def verify(db, row, task):
    run = db.execute("SELECT * FROM qianniu_print_runs WHERE job_id=?", (row["id"],)).fetchone()
    cfg = settings(db)
    check(run and run["revision"] == cfg["revision"] and (run["is_test"] or cfg["enabled"]))
    check(not run["is_test"] or cfg["target_group"] == "北极星测试群")
    dest = resolve_destination(db, cfg)
    payload, _, warning = compose(db, cfg, p.clock(), bool(run["is_test"]))
    check(not warning or cfg["send_warnings"])
    payload.update({k: dest[k] for k in ("group", "formal", "revision")})
    check(
        task["room"] == dest["room"]
        and payload == task["work_reminder"]
        and render(task) == task["text"] == run["preview_text"],
        "千牛清单或目标群已变更",
    )


def on_job_transition(db, row, state, reason=""):
    db.execute(
        "UPDATE qianniu_print_runs SET status=?,error=?,updated_at=? WHERE job_id=?",
        (state, reason[:80], p.clock(), row["id"]),
    )


def check_trial(db, b):
    cfg = settings(db)
    check(
        set(b) <= {"op", "revision", "confirmFormal"}
        and type(b.get("confirmFormal", False)) is bool
    )
    check(type(b["revision"]) is int and b["revision"] == cfg["revision"], "设置已变更，请刷新")
    check(cfg["target_group"] == "北极星测试群", "试发仅限北极星测试群")
    resolve_destination(db, cfg)
    device = p.cfg(db, "device", {})
    now = p.clock()
    check(device.get(KEY) and 0 <= now - device["at"] <= 22, "B 工位离线或未升级千牛提醒")
    check(not p.cfg(db, "paused") and not p.center.session(db), "请先恢复普通队列")
    check(
        not db.execute(
            "SELECT 1 FROM qianniu_print_runs WHERE is_test=1 AND created_at>?", (now - 60,)
        ).fetchone(),
        "试发间隔至少 60 秒",
    )
    return cfg


def admin(db, b, actor):
    cfg = settings(db)
    op = b["op"]
    now = p.clock()
    if op == "qianniuPrintPreview":
        check(set(b) <= {"op", "is_test"} and type(b.get("is_test", False)) is bool)
        payload, stale, warning = compose(db, cfg, now, b.get("is_test", False))
        return {
            "ok": True,
            "preview_text": print_text(payload),
            "coverage": coverage(db, payload),
            "is_stale": stale,
            "warning": warning,
        }
    check(type(b["revision"]) is int and b["revision"] == cfg["revision"], "设置已变更，请刷新")
    check(op == "qianniuPrintSave" and set(b) == set(DEFAULT) | {"op"})
    check(type(b["enabled"]) is bool and type(b["send_warnings"]) is bool)
    check(
        type(b["time"]) is str and re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", b["time"]),
        "请填写北京时间 HH:MM",
    )
    check(
        type(b["stale_minutes"]) is int and 5 <= b["stale_minutes"] <= 30, "过期阈值为 5 至 30 分钟"
    )
    check(
        type(b["note"]) is str and re.fullmatch("[一-鿿，。！、]{0,24}", b["note"]),
        "附言限 24 个汉字或中文标点",
    )
    check(
        (not b["enabled"] and b["target_group"] == "") or b["target_group"] in groups(db),
        "请选择可用测试群或已核实工作群",
    )
    for row in db.execute("""SELECT j.* FROM jobs j JOIN qianniu_print_runs r ON j.id=r.job_id
        WHERE j.state IN ('queued','reserved','submitted')""").fetchall():
        check(row["state"] == "queued", "千牛提醒正在发送，请稍后修改")
        p.transition(db, row, "cancelled", "千牛提醒配置已变更")
    new = {k: b[k] for k in DEFAULT}
    new["revision"] += 1
    p.put(db, KEY, new)
    p.log(db, KEY, op, actor)
    return {"ok": True, "qianniuPrintReminder": snapshot(db)}
