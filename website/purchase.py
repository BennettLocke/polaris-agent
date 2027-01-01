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
from contract22 import CENTER, ROOMS, VERSION, SAMPLES, ACTIONS, check, render, line, matches_stored, watchdog_summary



import parallel22 as parallel
import notify23 as center
import duty24 as duty
import discovery25 as discovery
import assurance33 as assurance
import insights35 as insights
import reminder37 as reminder
import bag_reminder
import qianniu_print
import qianniu_refresh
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
            db.execute("""CREATE TABLE IF NOT EXISTS delivery_events(
                event_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, response TEXT NOT NULL)""")
            parallel.init(db)
            center.init(db)
            assurance.init(db)
            insights.init(db)
            insights.migrate_staff(db)
            alerts.init(db)
            reminder.init(db)
            bag_reminder.init(db)
            qianniu_print.init(db)
            channel38.init(db)
            center.recover_route_cases(db)
            # Quarantine grants left queued by older clients before any poll or expiry.
            for old in db.execute("SELECT * FROM jobs WHERE grant_at>0 AND state IN ('queued','reserved')").fetchall():
                transition(db, old, "review", "已授权，禁止重复发送")
            for old in db.execute("""SELECT j.*, e.kind ekind FROM jobs j JOIN editor36 e ON j.id=e.job
                    WHERE j.state='queued' AND e.deadline<=?""", (clock(),)).fetchall():
                timeout_reason = {
                    "draft_ocr_mismatch": "草稿核验超时，核对后处理",
                    "send_failed": "发送前检查超时，核对后处理",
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
                    if new == "review":
                        alerts.review_timeout(db, old["id"], clock())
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
        for job in db.execute("SELECT * FROM jobs WHERE state='queued'").fetchall():
            transition(db, job, "cancelled", "群设置已改，需重新创建")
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
        put(db, "groupRevision", body["base"] + 1)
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


DRAFT_SKIPPED = "草稿核验未通过（连续3次）——已自动清空输入框并跳过，不影响后续任务"

ERRORS = {
    "send_failed": ("发送连续失败", "客户端多次未能完成发送。", "检查企微窗口和群记录，再决定是否补发。"),
    "unconfirmed": ("未收到发送回执", "客户端无法确定是否送达。", "先核对原群记录，避免重复发送。"),
    "draft_ocr_mismatch": ("草稿回读校验未通过", "识别出的草稿与原文不一致。", "检查输入框和原群消息，确认未发后再补发。"),
    "editor_busy": ("企微输入框被占用", "输入框里仍有内容，无法安全粘贴。", "保存草稿并清空输入框，再核对群内记录。"),
    "route_rev": ("群配置版本过期", "任务记录的群配置与当前绑定不一致。", "核对厂家和目标群，重新预览后再发送。"),
    "timeout": ("等待发送超时", "在规定时间内没有收到完整回执。", "请先检查原群是否已收到，避免重复发送。"),
    "window_not_found": ("未找到企微窗口", "工位无法定位企业微信主窗口。", "登录企微并保持一个主窗口打开。"),
    "wecom_offline": ("企业微信离线", "工位暂时无法连接企微。", "检查网络和登录状态，恢复后核对原群。"),
    "human_interrupted": ("发送被人工操作打断", "发送期间检测到键盘或鼠标操作。", "暂停操作，检查原群回执和剩余草稿。"),
    "clipboard_failed": ("剪贴板写入失败", "消息未能可靠复制到输入框。", "关闭占用剪贴板的程序并检查草稿。"),
    "wecom_restore_failed": ("企微窗口恢复失败", "窗口无法恢复到可操作状态。", "解锁桌面并打开企微主窗口。"),
    "composer_not_visible": ("找不到输入框", "聊天输入区域不可见。", "恢复正常窗口布局并回到聊天底部。"),
    "editor_clear_failed": ("输入框清理失败", "无法确认旧草稿已清空。", "保存需要的内容，再手动清空输入框。"),
    "ambiguous": ("发送结果待核对", "未能确认群内是否已有这条消息。", "按时间和正文核对原群，切勿直接重复发送。"),
    "ledger_conflict": ("本机发送账本冲突", "已有同单记录，已禁止自动重发。", "请核对原群记录和发送回执。"),
    "draft_unverified": ("未确认草稿已清空", "授权前失去输入框，无法核实草稿。", "核对原群草稿和发送记录。"),
    "suspected": ("可能已发送", "群内发现相似消息。", "核对内容、时间及发送人后再处理。"),
    "history_gap": ("聊天记录不足", "可见记录不足以确认发送结果。", "查看更早的群消息并核对回执。"),
    "missing": ("群聊未找到", "企微搜索不到目标群。", "确认群全名和工位账号是否仍在群内。"),
    "multiple": ("存在同名群", "多个搜索结果与目标群同名。", "区分群名并重新核实绑定。"),
    "unresolved": ("无法确认目标群", "搜索结果不足以唯一定位群聊。", "核实群名和成员后再重发。"),
    "expired": ("通知已过期", "任务已超过有效发送时间。", "核对业务是否仍需通知，再决定是否重新发送。"),
    "unsent": ("已确认未发送", "原消息未送达。", "仍需通知时请核对目标和内容后重新发送。"),
    "binding": ("厂家群待核实", "厂家或目标群尚未通过匹配校验。", "在进货管理中核对厂家和群绑定。"),
    "商品资料异常": ("商品资料异常", "进货明细未通过校验。", "请核对商品、数量、单位和厂家。"),
    "设备离线": ("工位心跳中断", "已超过设备连接等待时间。", "检查电源、网络和通知程序。"),
    "企微外框尺寸或位置异常": ("企微外框尺寸或位置异常", "窗口已最小化、偏移或尺寸不合适。", "等待自动复位，或在 B 工位一键平铺三窗。"),
    "企微底部输入框缺失或被遮挡": ("企微底部输入框缺失或被遮挡", "当前页面可能是系统通知或只读会话。", "请切回可发言的聊天群，关闭底部弹窗并清除遮挡。"),
    "企微输入框自愈连续失败 3 次，已熔断保号": ("企微输入框自愈连续失败 3 次，已熔断保号", "已停止自动点击，避免高频操作触发企微风控。", "请人工切回可发言群并清除底部遮挡，检测到输入框恢复后自动解除熔断。"),
    "设备恢复": ("设备已恢复", "工位曾中断连接。", "检查中断期间的待发记录。"),
}
ALIASES = {
    "群配置变化":"route_rev", "厂家群待核实":"binding",
    "群聊未找到":"missing", "存在同名群":"multiple", "搜索结果不确定":"unresolved",
    "超过有效期":"expired", "通知已过期":"expired", "发送前剩余时间不足，未点击发送":"expired",
    "未找到厂家":"binding", "厂家归属冲突":"binding", "厂家未绑定群":"binding",
    "确认未发送":"unsent", "发送待核对":"ambiguous", "输入未确认":"ambiguous",
    "提交后未回读":"ambiguous", "草稿或气泡待核对":"ambiguous",
}


def explain(raw, state=""):
    if raw == DRAFT_SKIPPED:
        return dict(code="draft_ocr_mismatch", title=raw, reason="本次未提交发送。",
                    action="请核对目标群和原文，按需重新发送或标为完成。")
    code = ALIASES.get(raw, raw)
    title, reason, action = ERRORS.get(code, ERRORS.get(state, (
        "需要人工核对", raw if re.search("[一-龥]", raw) else "系统未能确认任务结果。",
        "请核对原单、群绑定及群内消息，再决定是否补发。")))
    return dict(code=code or state, title=title, reason=reason, action=action)


FAILURES = ("review", "expired", "lookup_failed", "unsent")


def job_view(x):
    part = json.loads(x["data"])
    job = dict(x, data=part, tag=digest(part))
    if x["state"] in FAILURES:
        job["problem"] = explain(x["reason"] if x["reason"] == DRAFT_SKIPPED else x["editorKind"] or x["reason"], x["state"])
    if part.get("qianniu"):
        job["target"] = CENTER
    return job


def complete(db, ids, actor, case_ids=None):
    case_ids = [] if case_ids is None else case_ids
    check(isinstance(ids,list) and isinstance(case_ids,list) and 0 < len(ids)+len(case_ids) <= 100
          and all(isinstance(k,str) and 0 < len(k) <= 100 for k in ids+case_ids), "请选择 1 至 100 条异常")
    count = 0
    for key in dict.fromkeys(ids):
        row = db.execute("SELECT * FROM jobs WHERE id=?", (key,)).fetchone()
        if db.execute("SELECT 1 FROM resend WHERE previous=?", (key,)).fetchone():
            continue
        if not row or row["state"] not in FAILURES or (row["grant_at"] and clock()-row["grant_at"] <= 90):
            continue
        cases = db.execute("SELECT * FROM fault232 WHERE job=? AND state='待处理'", (key,)).fetchall()
        if any(db.execute("SELECT 1 FROM jobs WHERE id=? AND state IN ('reserved','submitted')",
                          (case["alert"],)).fetchone() for case in cases):
            continue
        for case in cases:
            center.close_case(db, case, "已处理", actor)
        # Closing a task does not prove delivery and must not emit a sent event.
        log(db, key, "complete-" + row["state"] + "-" + row["reason"], actor)
        transition(db, row, "cancelled", "已人工结单")
        db.execute("UPDATE editor36 SET closed=? WHERE job=? AND closed=0", (clock(), key))
        count += 1
    # An unbound receipt can have a fault before a queue job exists.
    for code in dict.fromkeys(case_ids):
        case = db.execute("""SELECT f.* FROM fault232 f LEFT JOIN jobs a ON a.id=f.alert
            WHERE f.code=? AND f.state='待处理' AND f.job IS NULL
            AND COALESCE(a.state,'') NOT IN ('reserved','submitted')""", (code,)).fetchone()
        if case:
            center.close_case(db, case, "已处理", actor)
            count += 1
    return dict(ok=True, completed=count, skipped=len(ids)+len(case_ids)-count)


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
        qianniuPrintReminder=qianniu_print.snapshot(db),
        bagReminder=bag_reminder.snapshot(db),
        channel38=channel38.snapshot(db),
        rooms=[dict(r,staff=insights.staff(db)) for r in rooms(db)],
        base=cfg(db, "revision", 1),
        paused=cfg(db, "paused", False),
        device=cfg(db, "device", {}),
        now=clock(),
        jobs=[
            job_view(x)
            for x in db.execute("""SELECT j.*,EXISTS(SELECT 1 FROM resend WHERE previous=j.id) resubmitted,e.since editorSince,e.due editorDue,e.closed editorClosed,
                e.attempt editorAttempt,e.kind editorKind
                FROM jobs j LEFT JOIN editor36 e ON e.job=j.id ORDER BY j.rowid DESC LIMIT 100""")
        ],
    )


def reminder_module(task):
    if "qianniu_print" in task.get("work_reminder", {}):
        return qianniu_print
    return bag_reminder if task.get("work_reminder", {}).get("bag_silkscreen") is True else reminder


def current_config(db, task):
    revision = cfg(db, "revision", 1)
    if any(k in task for k in ("work_reminder", "channel_reply", "qianniu")):
        return cfg(db, "groupRevision", revision) <= task["config"] <= revision
    return task["config"] == revision


def check_binding(db, task):
    check(current_config(db, task), "群配置已变化")
    if task.get("supplier"):
        dest = parallel.destination(db, task["vendor"])
        check(dest["room"] == task["room"] and dest["name"] == task["supplier"]["group"])
        check(0 < task["supplier"]["revision"] <= dest["revision"], "厂家群待核实")
    if task.get("work_reminder"):
        module = reminder_module(task)
        dest = module.resolve_destination(db, module.settings(db))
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
    if b["op"] == "batchComplete":
        return complete(db, b["job_ids"], user, b.get("case_ids"))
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
        reminder_module(json.loads(updated_row["data"])).on_job_transition(db, updated_row, new, "人工核实")
        channel38.on_job_transition(db, updated_row, new, "人工核实")
    return snapshot(db)


def transition(db, row, state, reason=""):
    db.execute(
        "UPDATE jobs SET state=?,updated=?,reason=? WHERE id=?", (state, clock(), reason, row["id"])
    )
    if state in ("confirmed", "verified", "cancelled", "unsent", "expired"):
        alerts.close(db, row["id"], clock())
    if state == "review" and row["grant_at"]:
        alerts.isolate(db, row["id"], "delivery", clock())
    elif state == "lookup_failed" and assurance.lookup_alert(json.loads(row["data"])):
        alerts.isolate(db, row["id"], "lookup", clock())
    log(db, row["id"], state)
    center.transition(db,row,state)
    reminder_module(json.loads(row["data"])).on_job_transition(db, row, state, reason)
    channel38.on_job_transition(db, row, state, reason)


RETRY_BACKOFF = (5, 10, 15, 30)
RETRY_REASONS = {
    "draft_ocr_mismatch": "草稿核验未通过，等待重试",
    "send_failed": "发送前检查未通过，等待重试",
    "editor_busy": "输入框占用，等待复查",
    "wecom_restore_failed": "企微窗口恢复失败，等待复查",
    "composer_not_visible": "未检测到输入框，等待复查",
    "editor_clear_failed": "输入框清空失败，等待复查",
}
DELIVERY_FAILURES = {
    "red_alert": "企微出现红色发送失败标记，需人工核对",
    "editor_not_empty": "提交后输入框未清空，需人工核对",
    "window_changed": "提交后窗口变化，需人工核对",
    "editor_focus_lost": "提交后输入焦点丢失，需人工核对",
    "title_mismatch": "提交后群标题不符，需人工核对",
    "editor_busy": "提交后回车键仍按下，需人工核对",
    "menu_open": "提交后菜单打开，需人工核对",
    "ime_composing": "提交后输入法仍在组词，需人工核对",
    "observer_error": "提交后观察器状态异常，需人工核对",
    "reader_error": "提交后读取器异常，需人工核对",
    "ticket_mismatch": "提交后任务凭证不符，需人工核对",
    "alert_unchanged": "提交后旧失败标记未变化，需人工核对",
    "input_changed": "提交后检测到键鼠操作，需人工核对",
    "editor_changed": "提交后输入框位置或内容变化，需人工核对",
    "receipt_error": "提交后回执异常，需人工核对",
    "submit_timeout": "提交后核验超时，需人工核对",
}
REVIEW_REASONS = {
    "ledger_conflict": "本机发送账本冲突，禁止自动重发",
    "draft_unverified": "授权前无法确认草稿已清空，需核对",
    "ambiguous": "发送结果不明，需人工核对",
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
    # Count this job's accepted failures only. A duplicate event returned above,
    # and a successful editor repair is not a draft verification attempt.
    skipped = False
    if kind == "draft_ocr_mismatch":
        check(b["phase"] == "E" and row["state"] == "queued")
        recent = db.execute("""SELECT kind FROM editor_events36 WHERE job=? AND kind<>'healed'
                               ORDER BY rowid DESC LIMIT 3""", (row["id"],)).fetchall()
        skipped = len(recent) == 3 and all(r["kind"] == kind for r in recent)
    if skipped:
        transition(db, row, "review", DRAFT_SKIPPED)
    elif b["attempt"] >= 2 and kind == "send_failed":
        transition(db, row, "review", "连续三次发送前检查未通过，需核对")
    elif row["grant_at"] or kind not in RETRY_REASONS or deadline <= now or row["state"] != "queued":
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


REPORT_OPS = ("found", "missing", "multiple", "unresolved", "uncertain")


def prepare_device(path, b, lookup):
    """Read ERP without a queue write lock. device rechecks tag, state and binding."""
    op = b["op"]
    if op == "scan25":
        proofs = {x[0]: x[4] for x in b["events"] if isinstance(x, list) and len(x) == 5}
        if proofs:
            with store(path) as db:
                pending = any(r.get("pending") and proofs.get(r["group"]) == r["pending"]
                              for r in parallel.profiles(db).values())
            if pending:
                return parallel.watermark(lookup.erp)
        return None
    if op not in ("take", "submit"):
        return None
    with store(path) as db:
        row = db.execute("SELECT * FROM jobs WHERE id=?", (b["id"],)).fetchone()
        check(row and not row["grant_at"])
        task = json.loads(row["data"])
        check(digest(task) == b["tag"] and task["room"] == b["room"])
        if (row["ord"] == DEMO or task.get("trial") or
                any(k in task for k in ("duty","work_reminder","channel_reply","qianniu","report33","event","alert"))):
            return None
    try:
        if "receipt" in task:
            ids = task.get("receipt_ids", [task["receipt_id"]])
            return parallel.read(lookup.erp, ids=ids), suppliers(lookup.erp)
        return lookup(row["ord"])
    except ValueError:
        return None


def device(db, b, lookup, snapshot=None):
    if b["op"] not in REPORT_OPS or "eventId" not in b:
        return apply_device(db, b, snapshot)
    event_id = b["eventId"]
    check(re.fullmatch("[a-f0-9]{32}", event_id))
    prior = db.execute("SELECT * FROM delivery_events WHERE event_id=?", (event_id,)).fetchone()
    if prior:
        check(prior["fingerprint"] == digest(b))
        return json.loads(prior["response"])
    result = apply_device(db, b, snapshot)
    if result.get("ok"):
        db.execute("INSERT INTO delivery_events VALUES(?,?,?)", (event_id, digest(b), enc(result)))
    return result


def apply_device(db, b, snapshot):
    op = b["op"]
    current = clock()
    if op=="scan25":return discovery.observe(db,b,snapshot)
    if op in ("dutyNew","dutyCheck","dutyStop"):
        return duty.signal(db,b)
    if op == "poll":
        if "watchdog" in b:
            receive_watchdog(db,b["watchdog"],current)
        health=assurance.telemetries(b)
        if "desk" in b:
            check(b["desk"] in duty.HEALTH and type(b.get("current")) is int and 0<=b["current"]<=204)
            desk=dict(status=b["desk"],room=b["current"],at=current)
            if "layout" in health:desk["layout"]=health["layout"]
            put(db,"desk24",desk)
        center.recovered(db)
        alerts.online(db, current)
        if "desk" in b:
            alerts.protection(db, b["desk"] == "blocked" and health.get("drained") == 1, current)
        put(db, "device", dict(version=b["worker"], client_version=b.get("client_version",""), at=current, station=b["station"],editor36=b.get("editor36") is True,ops33=b.get("ops33") is True,health33=health,ops31=b.get("ops31") is True,supplier30=b.get("supplier30") is True,cards29=b.get("cards29") is True,qianniuPrintReminder=b.get("qianniuPrintReminder") is True,bagSilkscreenReminder=b.get("bagSilkscreenReminder") is True,reminderCycle=b.get("reminderCycle") is True,qianniu=b.get("qianniu") is True,channel38=b.get("channel38") is True))
        channel38.deliver_pending(db, current)
    else:
        row = db.execute("SELECT * FROM jobs WHERE id=?", (b["id"],)).fetchone()
        check(row, "任务不存在")
        task = json.loads(row["data"])
        check(task["room"] == b["room"] and b["tag"] == digest(task), "任务版本不一致")
        state = row["state"]
        incident = db.execute("SELECT * FROM editor36 WHERE job=?", (row["id"],)).fetchone()
        if op in ("checkTake", "take", "checkSubmit", "submit") and row["grant_at"] != 0:
            raise ValueError("已授权，禁止重复发送")
        if op in ("editorEvent", "checkTake", "checkSubmit"):
            check(cfg(db, "device", {}).get("editor36") and current_config(db, task))
        if op == "editorEvent":
            return editor_event(db, row, b, incident, current)
        if op in ("take", "checkTake", "missing", "multiple", "unresolved") and incident:
            check(incident["due"] <= current < incident["deadline"] and
                  b.get("attempt") == incident["attempt"], "等待输入复核")
        if op in ("confirmed", "uncertain"):
            # A late receipt is evidence for the operator, never an automatic exit from review.
            if state in ("confirmed", "verified", "unsent"):
                return dict(ok=True)
            check(state in ("submitted", "review", "reserved"))
            if op == "confirmed":
                check(row["grant_at"] > 0)
                if state == "review":
                    log(db, row["id"], "late-receipt")
                    return {"ok": True, "review": True}
                transition(db, row, "confirmed")
                put(db, "cool", current + int(task.get("gap",30)))
            else:
                if state != "review":
                    failure = b.get("failure")
                    check(failure is None or failure in DELIVERY_FAILURES)
                    transition(db, row, "review", DELIVERY_FAILURES.get(failure, "草稿或气泡待核对"))
                    if failure:
                        log(db, row["id"], failure)
                return {"ok": True, "isolated": row["id"] if row["grant_at"] else None}
            return dict(ok=True)
    pilot=center.session(db)
    if cfg(db,"paused",False) and not pilot:
        return dict(ok=False,reason="paused")
    if op!="poll" and pilot and row["batch"]!=pilot["batch"]:
        return dict(ok=False,reason="paused")
    if op in ("found","missing","multiple","unresolved","checkTake","take"):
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
        ready = state == "queued" and row["until"] > current + (0 if "duty" in task else 25)
        if ready:
            if "work_reminder" in task:
                reminder_module(task).verify(db, row, task)
            db.execute("INSERT OR IGNORE INTO editor_entry33 VALUES(?,?)", (row["id"], current))
        return {"ok": ready}
    if op != "submit" and (
        cfg(db, "cool", 0) > current
        or db.execute("SELECT 1 FROM jobs WHERE state IN ('reserved','submitted')").fetchone()
    ):
        return dict(ok=False, reason="busy")
    if op == "poll":
        wide_refs = tuple(map(int, b.get("client_version", "0").split("."))) >= (0,37,19)
        row = db.execute("""SELECT * FROM jobs WHERE state='queued' AND grant_at=0
            AND ((? IS NULL AND COALESCE(json_extract(data,'$.trial'),0)=0) OR batch=?)
            AND NOT EXISTS(SELECT 1 FROM retries33 WHERE id=jobs.id AND due>?)
            AND NOT EXISTS(SELECT 1 FROM editor36 WHERE job=jobs.id AND (due>? OR NOT ? OR station<>?))
            AND (json_type(data,'$.supplier') IS NULL OR ?)
            AND (json_type(data,'$.more') IS NULL OR ?)
            AND (json_type(data,'$.center31') IS NULL OR ?)
            AND (length(json_extract(data,'$.ref'))<=4 OR ?)
            AND (json_type(data,'$.report33') IS NULL OR ?)
            AND (json_type(data,'$.work_reminder') IS NULL OR
                 CASE WHEN json_type(data,'$.work_reminder.qianniu_print') IS NOT NULL THEN ?
                      WHEN json_type(data,'$.work_reminder.bag_silkscreen') IS NULL THEN ? ELSE ? END)
            AND (json_type(data,'$.channel_reply') IS NULL OR ?)
            AND (json_type(data,'$.qianniu') IS NULL OR ?)
            ORDER BY (json_type(data,'$.report33') IS NOT NULL OR json_type(data,'$.work_reminder') IS NOT NULL OR json_type(data,'$.channel_reply') IS NOT NULL), (created+COALESCE(json_extract(data,'$.priority'),2)*20),rowid LIMIT 1""",
            (pilot.get("batch"),pilot.get("batch"),current,current,b.get("editor36") is True,b["station"],
             b.get("supplier30") is True, b.get("cards29") is True, b.get("ops31") is True,
             wide_refs, b.get("ops33") is True,b.get("qianniuPrintReminder") is True,b.get("reminderCycle") is True,b.get("bagSilkscreenReminder") is True,b.get("channel38") is True,b.get("qianniu") is True)).fetchone()
        if not row:
            has_pending = bool(db.execute("SELECT 1 FROM jobs WHERE state IN ('queued','reserved','submitted')").fetchone())
            if has_pending and db.execute("""SELECT 1 FROM jobs WHERE state='queued' AND (
                   (json_type(data,'$.supplier') IS NOT NULL AND NOT ?) OR
                   (json_type(data,'$.more') IS NOT NULL AND NOT ?) OR
                   (json_type(data,'$.center31') IS NOT NULL AND NOT ?) OR
                   (length(json_extract(data,'$.ref'))>4 AND NOT ?)) LIMIT 1""",
                   (b.get("supplier30") is True, b.get("cards29") is True, b.get("ops31") is True,
                    wide_refs)).fetchone():
                return dict(ok=False, reason="upgrade", job=None, hasPending=True)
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
            and current_config(db, task)
        )
        check(matches_stored(task))
        if "center31" in task:
            if not cfg(db,"device",{}).get("ops31"):return dict(ok=False,reason="upgrade")
            check(task["center31"]==center.target(db),"内部群已更改")
        if "work_reminder" in task:
            module = reminder_module(task)
            capability = {qianniu_print: qianniu_print.KEY, bag_reminder: "bagSilkscreenReminder",
                          reminder: "reminderCycle"}[module]
            if not cfg(db,"device",{}).get(capability):return dict(ok=False,reason="upgrade")
            module.verify(db,row,task)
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
            check(snapshot is not None)
            parallel.verify(db, task, *snapshot)
        elif op != "poll" and row["ord"] != DEMO:
            check(snapshot is not None)
            src, vs = snapshot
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
        put(db, "cool", current + int(task.get("gap", 30)))
    else:
        raise ValueError("无效请求")
    return dict(ok=True)


def latest_release(catalog):
    # Same stable manifest published by desktop/app/https_release.py.
    path = os.getenv("POLARIS_STABLE_MANIFEST", "/srv/downloads/polaris-agent/stable/latest.json")
    try:
        manifest = json.loads(Path(path).read_text("utf-8-sig"))
        if manifest["channel"] == "stable" and re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,5}){2}", manifest["version"]):
            return manifest["version"]
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return max((x["version"] for x in catalog.values()), default="",
               key=lambda v: tuple(map(int, v.split("."))))


def watch_problem(event):
    code = event["code"]
    if event["state"] == "failed" or code in ("wecom_restore_failed","composer_not_visible","editor_clear_failed"):
        return explain(code)
    titles = {
        "locked":"工位已锁屏", "background":"企微在后台", "missing":"未找到企微窗口",
        "minimized":"企微已最小化", "restoring":"企微窗口恢复中", "multiple":"存在多个企微窗口",
        "scale":"屏幕缩放不匹配", "busy":"输入框被占用", "title":"群名识别未通过",
        "layout":"窗口布局异常", "scroll":"聊天未回到底部", "blocked":"工位已暂停操作",
        "waiting":"等待工位复核", "standby":"工位持续待机",
    }
    return dict(code=code, title=titles.get(code,event["summary"]),
                reason=f'工位已连续 {event["duration_sec"]} 秒未能继续处理。',
                action="请检查工位登录、窗口及群聊状态。")


def device_status(db, heartbeat, latest, vendors):
    device = cfg(db, "device", {})
    now = clock()
    current = device.get("station") == heartbeat.get("station") and bool(heartbeat)
    if not current:
        device = {}
    seen = heartbeat.get("seen", 0)
    online = bool(seen and now-seen <= 45)
    live = online and now-device.get("at", 0) <= 22
    enabled = live and not (center.session(db) or heartbeat.get("paused") or heartbeat.get("local_pause")
                            or cfg(db, "paused") or heartbeat.get("desktop") != "online"
                            or heartbeat.get("applied") != heartbeat.get("revision"))
    rules = []
    def add(section, name, value, state):
        rules.append(dict(section=section, name=name, value=value, state=state))

    def capability(key):
        return "等待连接" if not live else "未上报" if not device.get(key) else "已开启" if enabled else "暂停"

    wr = reminder.settings(db)
    try:
        reminder.resolve_destination(db, wr)
        status = capability("reminderCycle") if wr["enabled"] else "已关闭"
    except ValueError:
        status = "待核实"
    add("群路由", "UV 工单提醒", wr["target_group"], status)
    bag = bag_reminder.settings(db)
    status = "已关闭"
    if bag["enabled"]:
        try:
            bag_reminder.resolve_destination(db, bag)
            status = capability("bagSilkscreenReminder")
        except ValueError:
            status = "待核实"
    add("群路由", "提袋丝印工单提醒", bag["target_group"] or "未绑定", status)
    printing = qianniu_print.settings(db)
    status = "已关闭"
    if printing["enabled"]:
        try:
            qianniu_print.resolve_destination(db, printing)
            status = capability(qianniu_print.KEY)
        except ValueError:
            status = "待核实"
    add("群路由", "千牛待打印快递清单", printing["target_group"] or "未绑定", status)
    switches = center.config(db)
    labels = [label for k, label in (("sent","送达"),("posted","入库"),("issue","异常")) if switches[k]]
    try:
        center.target(db)
        internal = "已开启" if enabled else "暂停"
    except ValueError:
        internal = "待核实"
    add("群路由", "内部通知", center.group(db) + (" · " + "、".join(labels) if labels else ""),
        internal if labels else "已关闭")
    add("群路由", "千牛转接提醒", CENTER, capability("qianniu"))
    for key, profile in parallel.profiles(db).items():
        status = "已关闭"
        if profile.get("pending"):
            status = "待核实"
        elif profile["mode"] == "observe":
            status = "仅观察"
        elif profile["mode"] != "off":
            try:
                parallel.destination(db, int(key))
                if profile.get("formal"):
                    status = capability("supplier30")
                else:
                    status = "已开启" if enabled else "暂停"
            except ValueError:
                status = "待核实"
        add("群路由", vendors.get(int(key), "厂家 #" + key), profile["group"], status)
    desk = cfg(db, "desk24", {}).get("status", "unknown") if live else "unknown"
    add("发送与防护", "企业微信", "桌面通知队列", "等待连接" if not live else
        "暂停" if not enabled else "已开启" if desk == "ready" else "待检查")
    add("发送与防护", "输入框保护", "重试间隔 " + " / ".join(map(str, RETRY_BACKOFF)) + " 秒", capability("editor36"))
    add("发送与防护", "进货对账", "自动核对入库明细", capability("ops33"))
    channel = channel38.snapshot(db)
    if channel["config"]["enabled"]:
        add("发送与防护", "企微群问答", f'已核实 {len(channel["activeRooms"])} 个群',
            capability("channel38") if channel["activeRooms"] else "待核实")
    shift = duty.state(db)
    c = shift["config"]
    add("发送与防护", "下班值班", f'{c["start"]} 至次日 {c["end"]} · 等待 {shift["wait"]} 秒',
        "已关闭" if not c["enabled"] else "时段外" if not shift["active"] else "已开启" if enabled else "暂停")
    return dict(station=heartbeat.get("station"), client_version=device.get("client_version") or heartbeat.get("version",""),
                online_status="online" if online else "offline", last_seen_at=seen,
                latest_release_version=latest, active_rules=rules, polling=live, desk=desk,
                incidents=[dict(at=e["at"],room=e["room"],problem=watch_problem(e))
                           for e in cfg(db,"watchdog",[])[:10]] if current else [])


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
                try:
                    station = preview.settings()["station"]
                except (OSError, ValueError, KeyError, TypeError):
                    station = None
                with transaction(file) as q:
                    row = q("""SELECT station,version,seen,paused,local_pause,desktop,revision,applied
                               FROM polaris_device WHERE station=? AND revoked=0""", station).fetchone()
                latest = latest_release(app.config["RELEASES"]())
                with store(path) as db:
                    if request.args.get("view") == "device":
                        return jsonify(device=device_status(db, dict(row or {}), latest, vs))
                    result = snapshot(db)
                    result["device"].update(device_status(db, dict(row or {}), latest, vs))
                    return jsonify(**result, vendors=vs)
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
            if op == "qianniuPrintTest":
                return jsonify(qianniu_refresh.trial(path,b,g.actor))
            if op in ("qianniuPrintSave","qianniuPrintPreview"):
                with store(path) as db:
                    return jsonify(qianniu_print.admin(db,b,g.actor))
            if op in ("bagReminderSave","bagReminderPreview","bagReminderTest"):
                return jsonify(bag_reminder.admin(path,b,g.actor))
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
            and b.get("op") in ("editorEvent","checkTake","checkSubmit","observe35","scan25","qianniu","qianniuSnapshot","qianniuRefresh","channel38","dutyNew","dutyCheck","dutyStop","poll", "take", "submit", "confirmed", "uncertain","found","missing","multiple","unresolved")
        )
        require(
            set(b) - ({"eventId"} if b["op"] in REPORT_OPS else set())
            == (
                {"op","worker","station","room","id","tag","kind","phase","since","attempt","eventId"} if b["op"]=="editorEvent"
                else {"op","worker","station","room","id","tag","failure"} if b["op"]=="uncertain" and "failure" in b
                else {"op","worker","station","room","id","tag","attempt"} if "attempt" in b and b["op"] in ("checkTake","take","missing","multiple","unresolved")
                else {"op","worker","station","room","group","revision","config","events"} if b["op"]=="observe35"
                else {"op","worker","station","result"} if b["op"]=="qianniuRefresh"
                else {"op","worker","station","snapshot"} if b["op"]=="qianniuSnapshot"
                else {"op","worker","station","eventId","result"} if b["op"]=="qianniu"
                else {"op","worker","station","scan","events"} if b["op"]=="scan25"
                else {"op","worker","station","room","group","revision","token","sender","text","at"} if b["op"]=="channel38"
                else ({"op","worker","station","room","anchor","window"}|({"revision"} if type(b.get("room")) is int and b["room"]>4 else set())) if b["op"].startswith("duty")
                else ({"op","worker","station","desk","current"} | ({"watchdog"} if "watchdog" in b else set()) | ({"editor36"} if b.get("editor36") is True else set()) | ({"cards29"} if b.get("cards29") is True else set()) | ({"supplier30"} if b.get("supplier30") is True and b.get("cards29") is True else set()) | ({"ops31"} if b.get("ops31") is True and b.get("supplier30") is True else set()) | ({"ops33","health33"} if b.get("ops33") is True and b.get("ops31") is True else set()) | {k for k in ("reminder37", "reminderCycle", "bagSilkscreenReminder","qianniuPrintReminder") if b.get(k) is True} | ({"qianniu"} if b.get("qianniu") is True else set()) | ({"channel38"} if b.get("channel38") is True else set())) if b["op"]=="poll" and "desk" in b
                else ({"op", "worker", "station"} | ({"editor36"} if b.get("editor36") is True else set()) | {k for k in ("reminder37", "reminderCycle", "bagSilkscreenReminder","qianniuPrintReminder") if b.get(k) is True} | ({"qianniu"} if b.get("qianniu") is True else set()) | ({"channel38"} if b.get("channel38") is True else set())) if b["op"] == "poll"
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
            if b["op"]=="qianniuRefresh":return jsonify(qianniu_refresh.exchange_at(path,b["result"]))
            snapshot_data = prepare_device(path, b, lookup)
            with store(path) as db:
                if b["op"]=="qianniuSnapshot":return jsonify(qianniu_print.receive(db,b["snapshot"]))
                if b["op"]=="qianniu":return jsonify(qianniu_event(db,b))
                if b["op"]=="observe35":return jsonify(insights.receive(db,b))
                if b["op"] == "poll":
                    build = request.headers.get("X-Polaris-Client", "")
                    if re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,5}){2}", build):
                        b["client_version"] = build
                result=device(db,b,lookup,snapshot_data)
                if b["op"]=="poll":
                    result.update(layoutDiagnostics=True,qianniu=True,editor36=True,reminderCycle=True,bagSilkscreenReminder=True,qianniuPrintReminder=True,channel38=True,duty=duty.state(db,True,request.headers.get("X-Global-Staff")=="1"),cards29=True,supplier30=True,ops31=True,ops33=True,ops351=True,ops352=True,ops353=True)
                    result["watchdogAck"]=True
                    result["duty"]["learning35"]=insights.policy(db,result["duty"]["now"])
                    result["duty"]["channel38"]=channel38.policy(db)
                return app.response_class(enc(result),mimetype="application/json")
        except (ValueError, KeyError, TypeError):
            return jsonify(ok=False), 409
