"""Read-only ERP source, separate persistent outbox. Pilot restricted to three rooms."""

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from flask import g, request, jsonify
import preview
import feishu_alert as alerts

if not Path(__file__).with_name("contract22.py").is_file():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop/lab22"))
from contract22 import ROOMS, VERSION, SAMPLES, ACTIONS, check, render, line, matches_stored, watchdog_summary


import parallel22 as parallel
import notify23 as center
import duty24 as duty
import discovery25 as discovery
import assurance33 as assurance
import insights35 as insights
import reminder37 as reminder
import channel38 as channel38


def clock():
    return int(time.time())


def enc(o):
    return json.dumps(o, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def digest(o):
    return hashlib.sha256(enc(o).encode()).hexdigest()


DEMO = "TEST2201"
# Admin ops that may carry the whole global staff list (see console.py, nginx.inc).
STAFF_OPS = ("learning35", "staff35", "group25")
STAFF_BODY = 512 * 1024


def defaults():
    return [
        {
            "room": i,
            "name": name,
            "enabled": True,
            "vendors": [],
            "staff": [],
            "priority": 2,
            "format": "简短",
            "role": "测试群",
        }
        for i, name in enumerate(ROOMS, 1)
    ]


@contextmanager
def store(path):
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS config(k TEXT PRIMARY KEY,v TEXT NOT NULL)")
            db.execute("""CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, batch TEXT, ord TEXT, rev INTEGER, state TEXT,
            created INTEGER, until INTEGER, updated INTEGER, grant_at INTEGER DEFAULT 0, data TEXT,actor INTEGER, reason TEXT DEFAULT '')""")
            db.execute("CREATE INDEX IF NOT EXISTS jobs_by_order ON jobs(ord,rev)")
            db.execute("CREATE INDEX IF NOT EXISTS jobs_ready ON jobs(state,created)")
            db.execute(
                "CREATE TABLE IF NOT EXISTS trace(t INTEGER, id TEXT,op TEXT, actor INTEGER)"
            )
            parallel.init(db)
            center.init(db)
            assurance.init(db)
            insights.init(db)
            insights.migrate_staff(db)
            alerts.init(db)
            reminder.init(db)
            channel38.init(db)
            center.recover_route_cases(db)
            for old in db.execute("""SELECT j.*, e.kind ekind FROM jobs j JOIN editor36 e ON j.id=e.job
                    WHERE j.state='queued' AND e.deadline<=?""", (clock(),)).fetchall():
                timeout_reason = {
                    "wecom_restore_failed": "企微窗口恢复超时，核对后处理",
                    "composer_not_visible": "未检测到输入框超时，核对后处理",
                    "editor_clear_failed": "输入框清空失败超时，核对后处理",
                    "ambiguous": "发送结果回读超时，核对后处理",
                }.get(old["ekind"] or "", "输入框占用超时，核对后处理")
                transition(db, old, "review", timeout_reason)
            for status, new, timeout, reason in (
                ("queued", "expired", 0, "超过有效期"),
                ("reserved", "review", 90, "输入未确认"),
                ("submitted", "review", 90, "提交后未回读"),
            ):
                col = "until" if status == "queued" else "updated"
                for old in db.execute(f"SELECT * FROM jobs WHERE state=? AND {col}<=?",
                                      (status,clock()-timeout)).fetchall():
                    transition(db,old,new,reason)
            center.tick(db)
            duty.tick(db)
            yield db
    finally:
        db.close()


def cfg(db, key, default=None):
    row = db.execute("SELECT v FROM config WHERE k=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def put(db, key, value):
    if key=="directory25":parallel.align_routes(db,value)
    if key=="routes22":assurance.remember(db,value,clock())
    db.execute("INSERT OR REPLACE INTO config VALUES(?,?)", (key, enc(value)))


def log(db, key, op, user=0):
    db.execute("INSERT INTO trace VALUES(?,?,?,?)", (clock(), key, op, user))


def rooms(db):
    return cfg(db, "rooms", defaults())


def configure(db, body, user, vendors):
    rows = body["rooms"]
    check(body["base"] == cfg(db, "revision", 1), "群配置已变化，请刷新")
    check(isinstance(rows, list) and len(rows) == 3)
    taken = set()
    clean = []
    for i, row in enumerate(rows, 1):
        check(row["room"] == i and row["name"] == ROOMS[i - 1], "群名不在测试范围")
        check(
            type(row["enabled"]) is bool
            and row["format"] in ("简短", "核对")
            and type(row["priority"]) is int
            and row["priority"] in (1, 2, 3)
        )
        check(row["role"] in ("采购测试", "测试群", "只读"))
        ids = row["vendors"]
        check(
            isinstance(ids, list) and all(type(x) is int and x in vendors for x in ids),
            "请选择有效的供应商",
        )
        check(not taken.intersection(ids) and len(set(ids)) == len(ids), "同一供应商只能绑定一个群")
        taken.update(ids)
        clean.append(
            dict(
                room=i,
                name=ROOMS[i - 1],
                enabled=row["enabled"],
                vendors=ids,
                priority=row["priority"],
                format=row["format"],
                staff=[],
                role=row["role"],
            )
        )
    if rooms(db) != clean:
        check(
            not db.execute("SELECT 1 FROM jobs WHERE state IN ('reserved','submitted')").fetchone(),
            "有任务正在发送，稍后再保存",
        )
        db.execute(
            "UPDATE jobs SET state='cancelled',updated=?,reason='群设置已改，需重新创建' WHERE state='queued'",
            (clock(),),
        )
        routes = parallel.profiles(db)
        for k, value in routes.items():
            if value.get("formal"):
                check(not any(int(k) in r["vendors"] for r in clean),"已有正式进货群的厂家不能同时绑定测试群")
                continue
            if not any(
                int(k) in r["vendors"]
                and r["name"] == value["group"]
                and r["enabled"]
                and r["role"] != "只读"
                for r in clean
            ):
                value["mode"] = "off"
        put(db, "routes22", routes)
        put(db, "rooms", clean)
        put(db, "revision", body["base"] + 1)
        log(db, "groups", "config", user)


def suppliers(transaction):
    with transaction() as q:
        q("START TRANSACTION READ ONLY")
        return {
            int(x["id"]): x["name"]
            for x in q(
                """SELECT id,name FROM party WHERE kind IN ('supplier','both') AND deleted_at IS NULL AND status='active' ORDER BY id"""
            ).fetchall()
        }


def source(transaction, order):
    if order == DEMO:
        return [
            dict(
                id=i,
                code=a,
                qty=b,
                unit=c,
                vendor=-i,
                title="模拟商品" + str(i),
                color="",
                stamp="demo",
            )
            for i, (a, b, c) in enumerate(SAMPLES, 1)
        ]
    check(
        isinstance(order, str) and re.fullmatch(r"[a-zA-Z0-9_-]{2,80}", order), "请输入完整销售单号"
    )
    with transaction() as q:
        q("START TRANSACTION READ ONLY")
        rows = q(
            """SELECT i.id,i.sku_no_snapshot AS code,i.quantity AS qty,u.name AS unit,
        CASE WHEN p.id IS NOT NULL THEN COALESCE(NULLIF(s.default_supplier_id,0),p.default_supplier_id) END vendor,
        i.title_snapshot AS title,i.color_snapshot AS color,o.updated_at AS stamp
        FROM sales_order o JOIN sales_order_item i ON i.sales_order_id=o.id
        LEFT JOIN product_sku s ON s.id=i.sku_id AND s.sku_no=i.sku_no_snapshot AND s.deleted_at IS NULL AND s.status='active'
        LEFT JOIN product_spu p ON p.id=s.spu_id AND p.deleted_at IS NULL AND p.status='active'
        LEFT JOIN product_unit u ON i.unit_id=u.id AND u.is_enabled=1
        WHERE o.sales_no=? AND o.status IN ('confirmed','completed') AND o.deleted_at IS NULL AND o.canceled_at IS NULL
        ORDER BY i.line_no LIMIT 101""",
            order,
        ).fetchall()
    check(rows and len(rows) <= 100, "单号不存在、已取消或明细超过 100 行")
    return [dict(x, qty=str(x["qty"]), stamp=str(x["stamp"])) for x in rows]


def match(groups, vendor):
    choices = [
        x
        for x in groups
        if (vendor and (vendor in x["vendors"] or vendor == -x["room"]))
        and x["enabled"]
        and x["role"] != "只读"
    ]
    check(len(choices) == 1, "供应商缺失、未绑定或目标群暂停，请核对群管理")
    return choices[0]


def plan(db, body, items, vendors):
    order = body["order"]
    kind = body["kind"]
    check(kind in ACTIONS)
    check(body["stamp"] == digest(items), "原单已修改，请重新读取")
    prior = db.execute(
        "SELECT * FROM jobs WHERE ord=? ORDER BY rev DESC,created DESC", (order,)
    ).fetchall()
    rev = (prior[0]["rev"] if prior else 0) + 1
    check(rev == body["rev"], "同一销售单已创建任务，请先刷新")
    check(
        not any(x["state"] in ("queued", "reserved", "submitted", "review") for x in prior),
        "原单仍有未完成或待核对任务",
    )
    done = [x for x in prior if x["state"] in ("confirmed", "verified") or x["reason"]=="已人工发送"]
    check(
        (not done and kind == "进货") or (done and kind != "进货"),
        "已发单请使用追加、更正或取消，首次请选择进货",
    )
    groups = rooms(db)
    selected = body["lines"]
    check(isinstance(selected, list) and 1 <= len(selected) <= 40, "请选择 1 至 40 行")
    seen = set()
    batches = {}
    for pair in selected:
        check(
            type(pair) == list and len(pair) == 2 and type(pair[0]) is int and pair[0] not in seen
        )
        key, qty = pair
        seen.add(key)
        row = next((i for i in items if i["id"] == key), None)
        check(
            row and (row["vendor"] in vendors or order == DEMO), "请先在 ERP 核对商品和厂家的绑定"
        )
        if order == DEMO:
            check(qty == row["qty"], "联调样例只用预设数量")
        match(groups, row["vendor"])
        line(row["code"], qty, row["unit"])
        batches.setdefault(row["vendor"], []).append([row["code"], qty, row["unit"]])
    parts = []
    for vendor, lines in batches.items():
        dest = match(groups, vendor)
        part = None
        for entry in lines:
            if part and len(part["items"]) < 4:
                more = dict(part, ref="0000", items=part["items"] + [entry])
                if kind in ("更正", "取消"):
                    more["original"] = "0000"
                try:
                    render(more)
                except ValueError:
                    pass
                else:
                    part["items"].append(entry)
                    continue
            part = dict(
                vendor=vendor,
                room=dest["room"],
                priority=dest["priority"],
                format=dest["format"],
                kind=kind,
                items=[entry],
            )
            parts.append(part)
    start = cfg(db, "seq", 2200)
    for n, p in enumerate(parts, 1):
        ref = start + n
        check(ref <= 9999, "试点单号用尽，请暂停")
        p["ref"] = str(ref)
        p["text"] = render(p)
        if kind in ("取消", "更正"):
            linked = next(
                (
                    json.loads(x["data"])
                    for x in done
                    if json.loads(x["data"])["vendor"] == p["vendor"]
                    and json.loads(x["data"])["room"] == p["room"]
                    and [a[0] for a in p["items"]] == [b[0] for b in json.loads(x["data"])["items"]]
                ),
                None,
            )
            check(linked and linked["kind"] != "取消", "须与已发的原群、厂家和款号一致")
            p["original"] = linked["ref"]
            p["text"] = render(p)
    return parts


def create(db, body, items, vendors, user):
    parts = plan(db, body, items, vendors)
    base = cfg(db, "revision", 1)
    token = digest([parts, body["stamp"], base, body["order"], body["rev"]])
    if body["op"] == "preview":
        return dict(parts=parts, token=token)
    check(not cfg(db, "paused", False), "队列暂停中")
    check(body.get("token") == token, "预览已变化，请再次核对")
    batch = secrets.token_hex(8)
    for part in parts:
        key = secrets.token_hex(16)
        part.update(stamp=body["stamp"], id=key, config=base)
        db.execute(
            """INSERT INTO jobs(id,batch,ord,rev,state,created,until,updated,data,actor)
            VALUES(?,?,?,?,'queued',?,?,?,?,?)""",
            (
                key,
                batch,
                body["order"],
                body["rev"],
                clock(),
                clock() + 1800,
                clock(),
                enc(part),
                user,
            ),
        )
        log(db, key, "queued", user)
    put(db, "seq", cfg(db, "seq", 2200) + len(parts))
    return {"batch": batch, "count": len(parts)}


def statistics(db):
    # Beijing calendar day, including receipts beyond the last 100 rows.
    now=clock()
    start=(now+28800)//86400*86400-28800
    return dict(db.execute("""SELECT COUNT(*) total,
        COALESCE(SUM(state IN ('confirmed','verified') OR reason='已人工发送'),0) sent,
        COALESCE(SUM(state IN ('queued','reserved','submitted')),0) waiting,
        COALESCE(SUM(state='review'),0) review,
        COALESCE(SUM(state IN ('unsent','lookup_failed','expired')),0) failed
        FROM jobs WHERE created>=? AND created<?""",(start,start+86400)).fetchone())


def snapshot(db):
    return dict(
        today=statistics(db),
        assurance=assurance.snapshot(db),
        week34=insights.week(db,clock()),learning35=insights.summary(db,clock()),
        parallel=parallel.info(db),
        center=center.snapshot(db),
        duty=duty.state(db),
        discovery=discovery.state(db),
        workReminder=reminder.snapshot(db),
        channel38=channel38.snapshot(db),
        rooms=[dict(r,staff=insights.staff(db)) for r in rooms(db)],
        base=cfg(db, "revision", 1),
        paused=cfg(db, "paused", False),
        device=cfg(db, "device", {}),
        now=clock(),
        jobs=[
            dict(dict(x), data=json.loads(x["data"]), tag=digest(json.loads(x["data"])))
            for x in db.execute("""SELECT j.*,e.since editorSince,e.due editorDue,e.closed editorClosed,
                e.attempt editorAttempt,e.kind editorKind
                FROM jobs j LEFT JOIN editor36 e ON e.job=j.id ORDER BY j.rowid DESC LIMIT 100""")
        ],
    )


def check_binding(db, task):
    check(task["config"] == cfg(db, "revision", 1), "群配置已变化")
    if task.get("supplier"):
        dest = parallel.destination(db, task["vendor"])
        check(dest["room"] == task["room"] and dest["name"] == task["supplier"]["group"])
        check(0 < task["supplier"]["revision"] <= dest["revision"], "厂家群待核实")
    if task.get("work_reminder"):
        dest = reminder.resolve_destination(db, reminder.settings(db))
        wr = task["work_reminder"]
        check(dest["room"] == task["room"] and dest["group"] == wr["group"]
              and dest["formal"] == wr["formal"] and dest["revision"] == wr["revision"])
    if task.get("channel_reply"):
        cr = task["channel_reply"]
        dest = channel38.resolve_destination(db, task["room"], cr["group"], cr["revision"], require_enabled=True)
        check(dest is not None, "北极星问答目标群已关闭或状态变更")


def manual_sent(db, b, user):
    row = db.execute("SELECT * FROM jobs WHERE id=?", (b["id"],)).fetchone()
    check(row and row["state"] == b["state"], "状态已变化，请刷新核对")
    task = json.loads(row["data"])
    check(task["room"] == b["room"] and digest(task) == b["tag"]
          and row["rev"] == b["rev"] and task["config"] == cfg(db, "revision", 1),
          "明细、群绑定或版本已变更")
    check("vendor" in task and not task.get("trial"), "仅适用于厂家通知")
    if row["state"] in ("reserved", "submitted"):
        transition(db, row, "review", "已冻结，先核实是否有在途发送及客户端草稿")
        log(db, row["id"], "manualFreeze", user)
        return
    check(row["state"] in ("queued", "review"))
    if row["grant_at"]:
        check(clock() - row["grant_at"] > 90, "授权可能在途，请稍后复核")
    check_binding(db, task)
    parallel.reconcile(db, row, task, user)
    new = "cancelled" if row["state"] == "queued" else "verified"
    transition(db, row, new, "已人工发送")
    db.execute("""UPDATE fault232 SET state='已处理',revision=revision+1,updated=?,actor=?
                  WHERE job=? AND state='待处理'""", (clock(), user, row["id"]))
    log(db, row["id"], "manualSent", user)


def manage(db, b, user):
    if b["op"] == "editorHandled":
        row = db.execute("SELECT * FROM jobs WHERE id=?", (b["id"],)).fetchone()
        check(row and digest(json.loads(row["data"])) == b["tag"])
        check(db.execute("UPDATE editor36 SET closed=? WHERE job=? AND since=? AND closed=0",
                         (clock(), row["id"], b["since"])).rowcount, "告警状态已变化")
        log(db, row["id"], "editorHandled", user)
        return snapshot(db)
    if b["op"] == "manualSent":
        manual_sent(db, b, user)
        return snapshot(db)
    if b["op"] == "pause":
        check(type(b["value"]) is bool)
        if center.session(db):
            check(b["value"],"请先停止当前联调")
            center.stop(db)
        put(db, "paused", b["value"])
        duty.tick(db)
        log(db, "queue", "pause" if b["value"] else "resume", user)
    else:
        action = b["op"]
        key = b["id"]
        required, new = {
            "cancel": ("queued", "cancelled"),
            "verified": ("review", "verified"),
            "unsent": ("review", "unsent"),
        }[action]
        check(
            db.execute(
                "UPDATE jobs SET state=?,updated=?,reason='人工核实' WHERE state=? AND id=?",
                (new, clock(), required, key),
            ).rowcount
            == 1,
            "状态已变化，请刷新核对",
        )
        alerts.close(db, key, clock())
        log(db, key, action, user)
        updated_row = db.execute("SELECT * FROM jobs WHERE id=?", (key,)).fetchone()
        center.transition(db, updated_row, new)
        reminder.on_job_transition(db, updated_row, new, "人工核实")
        channel38.on_job_transition(db, updated_row, new, "人工核实")
    return snapshot(db)


def transition(db, row, state, reason=""):
    db.execute(
        "UPDATE jobs SET state=?,updated=?,reason=? WHERE id=?", (state, clock(), reason, row["id"])
    )
    if state in ("confirmed", "verified", "cancelled", "unsent", "expired"):
        alerts.close(db, row["id"], clock())
    log(db, row["id"], state)
    center.transition(db,row,state)
    reminder.on_job_transition(db, row, state, reason)
    channel38.on_job_transition(db, row, state, reason)


RETRY_BACKOFF = (5, 10, 15, 30)
RETRY_REASONS = {
    "editor_busy": "输入框占用，等待复查",
    "wecom_restore_failed": "企微窗口恢复失败，等待复查",
    "composer_not_visible": "未检测到输入框，等待复查",
    "editor_clear_failed": "输入框清空失败，等待复查",
    "ambiguous": "发送结果不明，即将自动回读气泡",
}
REVIEW_REASONS = {
    "suspected": "疑似已人工发送，需核对",
    "history_gap": "聊天历史不足，无法确认是否已发",
}
EDITOR_KINDS = set(RETRY_REASONS) | set(REVIEW_REASONS) | {"healed"}


def editor_event(db, row, b, incident, now):
    kind = b["kind"]
    check(kind in EDITOR_KINDS and b["phase"] in ("sample", "E", "V", "restore"))
    check(re.fullmatch("[a-f0-9]{32}", b["eventId"]) and type(b["since"]) is int
          and type(b["attempt"]) is int and 0 <= b["attempt"] <= 100)
    if not db.execute("INSERT OR IGNORE INTO editor_events36 VALUES(?,?,?,?,?)",
                      (b["eventId"], row["id"], kind, b["phase"], now)).rowcount:
        return dict(ok=True)
    check(row["state"] in ("queued", "reserved", "submitted"))
    check(b["attempt"] == (incident["attempt"] if incident else 0))
    if incident:
        check(incident["station"] == b["station"] and now >= incident["due"])
    if kind == "healed":
        log(db, row["id"], "INFO editor healed")
        # Close the incident when E and history checks have passed at take.
        return dict(ok=True)
    since = incident["since"] if incident else now
    deadline = min(since + 600, row["until"] - 25)
    due = min(now + RETRY_BACKOFF[min(b["attempt"], len(RETRY_BACKOFF) - 1)], deadline)
    db.execute("""INSERT INTO editor36(job,station,since,attempt,due,deadline,kind)
        VALUES(?,?,?,?,?,?,?) ON CONFLICT(job) DO UPDATE SET due=excluded.due,attempt=excluded.attempt,kind=excluded.kind""",
        (row["id"], b["station"], since, b["attempt"] + 1, due, deadline, kind))
    if kind == "ambiguous" and row["state"] == "submitted" and row["grant_at"] > 0 and deadline > now:
        db.execute("UPDATE jobs SET state='queued',updated=?,reason=? WHERE id=?",
                   (now, RETRY_REASONS["ambiguous"], row["id"]))
    elif kind not in RETRY_REASONS or deadline <= now or row["state"] != "queued":
        transition(db, row, "review", REVIEW_REASONS.get(kind, "疑似已发、历史不足或故障超时，需核对"))
    else:
        db.execute("UPDATE jobs SET reason=? WHERE id=?", (RETRY_REASONS[kind], row["id"]))
    log(db, row["id"], kind)
    return dict(ok=True)


def qianniu_event(db, b):
    # store() holds BEGIN IMMEDIATE. Never pass through configurable center.target.
    device_info = cfg(db, "device", {})
    check(device_info.get("qianniu") and device_info["station"] == b["station"])
    event = dict(eventId=b["eventId"], result=b["result"])
    task = dict(kind="内部通知", room=4, origin="内部", vendor=0, priority=1, qianniu=event)
    task["text"] = render(task)
    key = digest(["qianniu", b["station"], event["eventId"]])[:32]
    old = db.execute("SELECT data FROM jobs WHERE id=?", (key,)).fetchone()
    if old:
        check(json.loads(old["data"]).get("qianniu") == event)
    else:
        now = clock()
        task.update(id=key, config=cfg(db, "revision", 1), ref=str(int(key[:8], 16) % 9000 + 1000))
        db.execute("""INSERT INTO jobs(id,batch,ord,rev,state,created,until,updated,data,actor)
                      VALUES(?,?,?,1,'queued',?,?,?,?,0)""",
                   (key, key, "qianniu-" + key, now, now + 86400, now, enc(task)))
        log(db, key, "queued", 0)
    return dict(ok=True, eventId=event["eventId"], jobId=key)


def receive_watchdog(db, event, now):
    check(type(event) is dict and set(event)=={"room","state","code","duration_sec","failures","summary"})
    check(all(type(event[k]) is int and 0<=event[k]<10**9 for k in ("room","duration_sec","failures")))
    check(1<=event["room"]<=204 and event["summary"]==watchdog_summary(event["state"],event["code"]))
    check(event["failures"]>=2 if event["state"]=="failed" else
          event["duration_sec"]>=180 and event["failures"]==0)
    history=cfg(db,"watchdog",[])
    if not any(now-r["at"]<900 and all(r[k]==event[k] for k in ("room","state","code")) for r in history):
        put(db,"watchdog",[dict(event,at=now)]+history[:99])


def device(db, b, lookup):
    op = b["op"]
    current = clock()
    if op=="scan25":return discovery.observe(db,b,lookup.erp)
    if op in ("dutyNew","dutyCheck","dutyStop"):
        return duty.signal(db,b)
    if op == "poll":
        if "watchdog" in b:
            receive_watchdog(db,b["watchdog"],current)
        if "desk" in b:
            check(b["desk"] in duty.HEALTH and type(b.get("current")) is int and 0<=b["current"]<=204)
            put(db,"desk24",dict(status=b["desk"],room=b["current"],at=current))
        center.recovered(db)
        put(db, "device", dict(version=b["worker"], at=current, station=b["station"],editor36=b.get("editor36") is True,ops33=b.get("ops33") is True,health33=assurance.telemetries(b),ops31=b.get("ops31") is True,supplier30=b.get("supplier30") is True,cards29=b.get("cards29") is True,reminderCycle=b.get("reminderCycle") is True,qianniu=b.get("qianniu") is True,channel38=b.get("channel38") is True))
        channel38.deliver_pending(db, current)
    else:
        row = db.execute("SELECT * FROM jobs WHERE id=?", (b["id"],)).fetchone()
        check(row, "任务不存在")
        task = json.loads(row["data"])
        check(task["room"] == b["room"] and b["tag"] == digest(task), "任务版本不一致")
        state = row["state"]
        incident = db.execute("SELECT * FROM editor36 WHERE job=?", (row["id"],)).fetchone()
        if op in ("editorEvent", "checkTake", "checkSubmit"):
            check(cfg(db, "device", {}).get("editor36") and task["config"] == cfg(db, "revision", 1))
        if op == "editorEvent":
            return editor_event(db, row, b, incident, current)
        if op in ("take", "checkTake", "missing", "multiple", "unresolved") and incident:
            check(incident["due"] <= current < incident["deadline"] and
                  b.get("attempt") == incident["attempt"], "等待输入复核")
        if op in ("confirmed", "uncertain"):
            # A confirmed click can be reconciled after connectivity returns.
            if state in ("confirmed", "verified", "unsent"):
                return dict(ok=True)
            check(state in ("submitted", "review", "reserved") or (state == "queued" and row["grant_at"] > 0))
            if op == "confirmed":
                check(row["grant_at"] > 0)
                transition(db, row, "confirmed")
                put(db, "cool", current + int(task.get("gap",30)))
            else:
                transition(db, row, "review", "草稿或气泡待核对")
            return dict(ok=True)
    pilot=center.session(db)
    if cfg(db,"paused",False) and not pilot:
        return dict(ok=False,reason="paused")
    if op!="poll" and pilot and row["batch"]!=pilot["batch"]:
        return dict(ok=False,reason="paused")
    if op in ("found","missing","multiple","unresolved","take"):
        check(not db.execute("SELECT 1 FROM retries33 WHERE id=? AND due>?",(row["id"],current)).fetchone(),"等待重新定位")
    if op in ("found","missing","multiple","unresolved"):
        check(state=="queued" and current<row["until"] and row["grant_at"]==0)
        check(not task.get("trial") or pilot.get("batch")==row["batch"])
        if assurance.retry(db,row,task,op):return dict(ok=True,deferred=True)
        if op=="found":
            check(task["kind"]=="群定位" and task.get("manual")=="search")
            center.verify(db,row,task)
            transition(db,row,"located")
            put(db,"cool",current+int(task.get("gap",30)))
        else:
            transition(db,row,"lookup_failed",dict(missing="群聊未找到",multiple="存在同名群",unresolved="搜索结果不确定")[op])
        return {"ok":True}
    if op == "checkSubmit":
        return dict(ok=state == "reserved" and current-row["updated"] <= 22)
    if op == "checkTake":
        check_binding(db, task)
        return dict(ok=state == "queued" and row["until"] > current + (0 if "duty" in task else 25))
    if op != "submit" and (
        cfg(db, "cool", 0) > current
        or db.execute("SELECT 1 FROM jobs WHERE state IN ('reserved','submitted')").fetchone()
    ):
        return dict(ok=False, reason="busy")
    if op == "poll":
        row = db.execute("""SELECT * FROM jobs WHERE state='queued'
            AND ((? IS NULL AND COALESCE(json_extract(data,'$.trial'),0)=0) OR batch=?)
            AND NOT EXISTS(SELECT 1 FROM retries33 WHERE id=jobs.id AND due>?)
            AND NOT EXISTS(SELECT 1 FROM editor36 WHERE job=jobs.id AND (due>? OR NOT ? OR station<>?))
            AND (json_type(data,'$.report33') IS NULL OR ?)
            AND (json_type(data,'$.work_reminder') IS NULL OR ?)
            AND (json_type(data,'$.channel_reply') IS NULL OR ?)
            AND (json_type(data,'$.qianniu') IS NULL OR ?)
            ORDER BY (json_type(data,'$.report33') IS NOT NULL OR json_type(data,'$.work_reminder') IS NOT NULL OR json_type(data,'$.channel_reply') IS NOT NULL), (created+COALESCE(json_extract(data,'$.priority'),2)*20),rowid LIMIT 1""",
            (pilot.get("batch"),pilot.get("batch"),current,current,b.get("editor36") is True,b["station"],b.get("ops33") is True,b.get("reminderCycle") is True,b.get("channel38") is True,b.get("qianniu") is True)).fetchone()
        if not row:
            has_pending = bool(db.execute("SELECT 1 FROM jobs WHERE state IN ('queued','reserved','submitted')").fetchone())
            return dict(ok=True, job=None, hasPending=has_pending)
        task = json.loads(row["data"])
    else:
        check(
            (op == "take" and state == "queued")
            or (op == "submit" and state == "reserved" and current - row["updated"] <= 22),
            "过期或已锁定",
        )
    if "supplier" in task and not cfg(db,"device",{}).get("supplier30"):
        return dict(ok=False,reason="upgrade")
    if "more" in task and op=="poll" and not b.get("cards29"):
        return dict(ok=False,reason="upgrade")
    # Never start pasting a notice when it cannot finish its reservation safely.
    if op in ("take","submit") and row["until"]<=current+(25 if op=="take" and "duty" not in task else 0):
        transition(db,row,"expired","发送前剩余时间不足，未点击发送")
        return dict(ok=False,reason="expired")
    try:
        check(
            row["until"] > current
            and cfg(db, "revision", 1) == task["config"]
        )
        check(matches_stored(task))
        if "center31" in task:
            if not cfg(db,"device",{}).get("ops31"):return dict(ok=False,reason="upgrade")
            check(task["center31"]==center.target(db),"内部群已更改")
        if "work_reminder" in task:
            if not cfg(db,"device",{}).get("reminderCycle"):return dict(ok=False,reason="upgrade")
            reminder.verify(db,row,task)
        elif "qianniu" in task:
            info = cfg(db, "device", {})
            check(info.get("qianniu") and info["station"] == b["station"])
            check(row["id"] == digest(["qianniu", b["station"], task["qianniu"]["eventId"]])[:32])
        elif "channel_reply" in task:
            if not cfg(db,"device",{}).get("channel38"):return dict(ok=False,reason="upgrade")
            channel38.verify(db,row,task)
        elif "report33" in task:
            check(cfg(db,"device",{}).get("ops33"))
            assurance.verify_report(db,row,task)
        elif "duty" in task: duty.verify(db,row,task)
        else: center.verify(db,row,task)
        if "qianniu" in task or "work_reminder" in task or "channel_reply" in task or "report33" in task or "duty" in task or "event" in task or "alert" in task or task.get("trial"):
            pass
        elif op != "poll" and "receipt" in task:
            assurance.check_owner(db,task)
            parallel.verify(db, task, lookup.erp)
        elif op != "poll" and row["ord"] != DEMO:
            src, vs = lookup(row["ord"])
            check(digest(src) == task["stamp"] and task["vendor"] in vs)
    except ValueError:
        transition(db, row, "review", "原单、有效期或群配置有变化")
        return dict(ok=False)
    if op == "poll":
        keys = {"id", "kind", "items", "ref", "original", "format", "room", "text", "receipt","more","event","trial","alert","manual","duty","supplier","center31","report33","work_reminder","channel_reply","qianniu"}
        retry = db.execute("SELECT since,attempt,kind FROM editor36 WHERE job=?", (row["id"],)).fetchone()
        editor_retry = (
            dict(
                since=retry["since"],
                attempt=retry["attempt"],
                kind=retry["kind"] or "",
                ambiguous=bool(retry["kind"] == "ambiguous" or row["grant_at"] > 0),
            )
            if retry
            else None
        )
        # The desktop matches the offered revision against its live directory.
        # Keep the stored job and its opaque acknowledgement tag immutable.
        offered={k:v for k,v in task.items() if k in keys}
        if "supplier" in task:
            dest=parallel.destination(db,task["vendor"])
            offered["supplier"]=dict(task["supplier"],revision=dest["revision"])
        return dict(
            editorRetry=editor_retry,
            ok=True,
            hasPending=True,
            job=dict(offered, tag=digest(task)),
        )
    if op == "take":
        check(task["kind"]!="群定位")
        transition(db, row, "reserved")
        alerts.close(db, row["id"], current)
    elif op == "submit":
        transition(db, row, "submitted")
        db.execute("UPDATE jobs SET grant_at=? WHERE id=?", (current, row["id"]))
        put(db, "cool", current + 30)
    else:
        raise ValueError("无效请求")
    return dict(ok=True)


def register(app, file, transaction, require):
    path = (
        str(file) + ".orders"
        if file
        else str(
            Path(os.environ.get("STATE_DIRECTORY", "/var/lib/polaris-knowledge"))
            / "purchase.sqlite3"
        )
    )

    def lookup(order):
        items = source(transaction, order)
        return items, ({} if order == DEMO else suppliers(transaction))

    lookup.erp = transaction

    @app.route("/api/polaris/purchase", methods=["POST", "GET"])
    def admin():
        try:
            if request.method == "GET":
                vs = suppliers(transaction)
                with store(path) as db:
                    return jsonify(**snapshot(db), vendors=vs)
            b = g.body
            op = b["op"]
            if op in ("learning35","staff35","learnPage35","deliveries34"):
                with store(path) as db:
                    if op=="learnPage35":return jsonify(insights.page(db,b))
                    if op=="deliveries34":return jsonify(insights.deliveries(db,b))
                    if op=="staff35":return jsonify(insights.edit_staff(db,b,g.actor))
                    return jsonify(insights.configure(db,b,g.actor))
            if op=="group25":
                # Legacy per-group editor; it now edits the single global list.
                with store(path) as db:
                    return jsonify(discovery.configure(db,b,g.actor))
            if op in ("dutySave","dutyTrial"):
                with store(path) as db:
                    return jsonify(duty.configure(db,b,g.actor))
            if op in ("reminderSave","reminderPreview","reminderTest"):
                return jsonify(reminder.admin(path,b,g.actor))
            if op == "channelSave":
                with store(path) as db:
                    return jsonify(channel38.configure(db,b,g.actor))
            if op in ("manualPreview","manualStart","caseAction","casePreview","caseRetry","caseList"):
                return jsonify(center.handle(path,transaction,b,g.actor))
            if op in ("center23","trial23","trialProof23"):
                vs=suppliers(transaction) if op!="center23" else {}
                with store(path) as db:
                    return jsonify(center.admin(db,b,g.actor,vs))
            if op in parallel.OPS:
                return jsonify(parallel.admin(path, transaction, b, g.actor))
            if op in ("read", "preview", "create"):
                order = b["order"].strip().upper()
                b["order"] = order
                items, vs = lookup(order)
                with store(path) as db:
                    if op == "read":
                        rev = db.execute(
                            "SELECT COALESCE(MAX(rev),0)+1 FROM jobs WHERE ord=?", (order,)
                        ).fetchone()[0]
                        return jsonify(order=order, stamp=digest(items), rev=rev, lines=items)
                    return jsonify(create(db, b, items, vs, g.actor))
            if op == "config":
                vs = suppliers(transaction)
                with store(path) as db:
                    configure(db, b, g.actor, vs)
                    return jsonify(snapshot(db))
            with store(path) as db:
                return jsonify(manage(db, b, g.actor))
        except ValueError as e:
            return jsonify(error=str(e)[:85]), 400
        except (KeyError, TypeError, AttributeError):
            return jsonify(error="字段不完整，请刷新核对"), 400

    @app.post("/api/polaris-agent/purchase")
    def push():
        auth = request.headers.get("Authorization", "")
        require(re.fullmatch(r"Bearer [A-Za-z0-9_-]{48}", auth), 401)
        settings = preview.settings()
        require(
            g.sid == settings["station"]
            and hmac.compare_digest(
                hashlib.sha256(auth[7:].encode()).hexdigest(), settings["digest"]
            ),
            401,
        )
        b = g.body
        require(
            b.get("worker") in ("0.25.0",VERSION)
            and b.get("op") in ("editorEvent","checkTake","checkSubmit","observe35","scan25","qianniu","channel38","dutyNew","dutyCheck","dutyStop","poll", "take", "submit", "confirmed", "uncertain","found","missing","multiple","unresolved")
        )
        require(
            set(b)
            == (
                {"op","worker","station","room","id","tag","kind","phase","since","attempt","eventId"} if b["op"]=="editorEvent"
                else {"op","worker","station","room","id","tag","attempt"} if "attempt" in b and b["op"] in ("checkTake","take","missing","multiple","unresolved")
                else {"op","worker","station","room","group","revision","config","events"} if b["op"]=="observe35"
                else {"op","worker","station","eventId","result"} if b["op"]=="qianniu"
                else {"op","worker","station","scan","events"} if b["op"]=="scan25"
                else {"op","worker","station","room","group","revision","token","sender","text","at"} if b["op"]=="channel38"
                else ({"op","worker","station","room","anchor","window"}|({"revision"} if type(b.get("room")) is int and b["room"]>4 else set())) if b["op"].startswith("duty")
                else ({"op","worker","station","desk","current"} | ({"watchdog"} if "watchdog" in b else set()) | ({"editor36"} if b.get("editor36") is True else set()) | ({"cards29"} if b.get("cards29") is True else set()) | ({"supplier30"} if b.get("supplier30") is True and b.get("cards29") is True else set()) | ({"ops31"} if b.get("ops31") is True and b.get("supplier30") is True else set()) | ({"ops33","health33"} if b.get("ops33") is True and b.get("ops31") is True else set()) | {k for k in ("reminder37", "reminderCycle") if b.get(k) is True} | ({"qianniu"} if b.get("qianniu") is True else set()) | ({"channel38"} if b.get("channel38") is True else set())) if b["op"]=="poll" and "desk" in b
                else ({"op", "worker", "station"} | ({"editor36"} if b.get("editor36") is True else set()) | {k for k in ("reminder37", "reminderCycle") if b.get(k) is True} | ({"qianniu"} if b.get("qianniu") is True else set()) | ({"channel38"} if b.get("channel38") is True else set())) if b["op"] == "poll"
                else {"op", "worker", "station", "room", "id", "tag"}
            )
        )
        with transaction(file) as q:
            if not file:
                q("START TRANSACTION READ ONLY")
            require(
                q(
                    """SELECT station FROM polaris_device WHERE station=? AND revoked=0 AND paused=0
                AND local_pause=0 AND desktop='online' AND seen>=? AND applied=revision""",
                    g.sid,
                    clock() - 90,
                ).fetchone(),
                403,
            )
        try:
            if b["op"]=="channel38":
                with store(path) as db:
                    res = channel38.receive(db, b)
                if res.get("accepted"):
                    channel38.notify_worker()
                return app.response_class(enc(res), mimetype="application/json")
            with store(path) as db:
                if b["op"]=="qianniu":return jsonify(qianniu_event(db,b))
                if b["op"]=="observe35":return jsonify(insights.receive(db,b))
                result=device(db,b,lookup)
                if b["op"]=="poll":
                    result.update(qianniu=True,editor36=True,reminderCycle=True,channel38=True,duty=duty.state(db,True,request.headers.get("X-Global-Staff")=="1"),cards29=True,supplier30=True,ops31=True,ops33=True,ops351=True,ops352=True,ops353=True)
                    result["watchdogAck"]=True
                    result["duty"]["learning35"]=insights.policy(db,result["duty"]["now"])
                    result["duty"]["channel38"]=channel38.policy(db)
                return app.response_class(enc(result),mimetype="application/json")
        except (ValueError, KeyError, TypeError):
            return jsonify(ok=False), 409
