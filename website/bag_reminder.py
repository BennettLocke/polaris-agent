"""Scheduled bag silkscreen production work-order reminders.

Read-only ERP summary fetch (outside SQLite locks), idempotent run journal,
cross-midnight grace window, low-priority delivery behind purchase notices.
"""

from datetime import datetime
import json
import os
import re
import secrets
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

import purchase as p
import reminder37 as shared
from contract22 import ROOMS, TARGETS, check, group_name, render

ERP_TIMEOUT = 5
MAX_ERP_ATTEMPTS = 3  # 1 initial + 2 backoff retries within the 30-minute grace window
RETRY_BACKOFFS = (60, 180)
SCOPES = ("bag_only",)

DEFAULT_CONFIG = {
    "enabled": False,
    "target_group": "",
    "formal": False,
    "proved": False,
    "pending": "",
    "room": 0,
    "room_revision": 0,
    "scope": "bag_only",
    "max_items": 15,
    "day_mode": "daily",
    "skip": [],
    "slots": {
        "evening": {"enabled": True, "time": "18:00", "skip_zero": True},
        "night": {"enabled": True, "time": "22:30", "skip_zero": True},
        "morning": {"enabled": True, "time": "00:00", "skip_zero": True},
    },
    "revision": 0,
}


def init(db):
    db.execute(
        """CREATE TABLE IF NOT EXISTS bag_reminder_runs(
            id TEXT PRIMARY KEY,
            biz_date TEXT NOT NULL,
            slot TEXT NOT NULL,
            is_test INTEGER NOT NULL DEFAULT 0,
            target_group TEXT NOT NULL,
            scope TEXT NOT NULL,
            status TEXT NOT NULL,
            item_count INTEGER NOT NULL DEFAULT 0,
            attempts INTEGER NOT NULL DEFAULT 0,
            next_retry_at INTEGER NOT NULL DEFAULT 0,
            scheduled_at INTEGER NOT NULL DEFAULT 0,
            job_id TEXT UNIQUE,
            payload TEXT NOT NULL DEFAULT '',
            preview_text TEXT NOT NULL DEFAULT '',
            error TEXT NOT NULL DEFAULT '',
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL
        )"""
    )
    db.execute(
        "CREATE INDEX IF NOT EXISTS bag_reminder_runs_recent ON bag_reminder_runs(created_at DESC)"
    )
    db.execute(
        "CREATE INDEX IF NOT EXISTS bag_reminder_runs_status ON bag_reminder_runs(status, next_retry_at)"
    )


def _clone_default():
    return json.loads(json.dumps(DEFAULT_CONFIG, ensure_ascii=False))


def settings(db):
    raw = p.cfg(db, "bag_reminder")
    if not isinstance(raw, dict):
        return _clone_default()
    merged = _clone_default()
    for k in (
        "enabled",
        "target_group",
        "formal",
        "proved",
        "pending",
        "room",
        "room_revision",
        "scope",
        "day_mode",
        "skip",
        "revision",
    ):
        if k in raw:
            merged[k] = raw[k]
    raw_slots = raw.get("slots") if isinstance(raw.get("slots"), dict) else {}
    for slot in shared.SLOTS:
        if isinstance(raw_slots.get(slot), dict):
            merged["slots"][slot].update(raw_slots[slot])
    return merged


def resolve_destination(db, cfg):
    check(cfg["target_group"], "请先绑定提袋丝印目标群")
    return shared.resolve_destination(db, cfg)


def formal_groups(db):
    cfg = settings(db)
    name = cfg.get("target_group", "")
    if cfg.get("formal") and name and name not in TARGETS:
        return {name}
    return set()


def requested(db):
    cfg = settings(db)
    if cfg.get("formal") and cfg.get("pending") and cfg.get("target_group") not in TARGETS:
        return {cfg["target_group"]: cfg["pending"]}
    return {}


def activate(db, proofs):
    if not proofs:
        return
    cfg = settings(db)
    name = cfg.get("target_group", "")
    if not cfg.get("formal") or not cfg.get("pending") or proofs.get(name) != cfg["pending"]:
        return
    rows = p.discovery.catalog(db)
    dest = next((x for x in rows.values() if x["name"] == name and p.discovery.verified(x)), None)
    if not dest or dest.get("mode") != "工作群" or dest.get("duty") is not False:
        return
    cfg["pending"] = ""
    cfg["proved"] = True
    cfg["room"] = dest["room"]
    cfg["room_revision"] = dest["revision"]
    p.put(db, "bag_reminder", cfg)
    p.log(db, "bag_reminder", "bagVerified", 0)


def resolve_erp_url(env=None):
    source = os.environ if env is None else env
    full = (source.get("POLARIS_ERP_BAG_SILKSCREEN_SUMMARY_URL") or "").strip()
    if full:
        return full
    base = (source.get("POLARIS_ERP_BASE_URL") or "").strip()
    if base:
        return base.rstrip("/") + "/api/workflow/orders/bag-silkscreen-reminder-summary"
    return ""


def env_status(env=None):
    source = os.environ if env is None else env
    url_ok = bool(resolve_erp_url(source))
    token_ok = bool((source.get("POLARIS_ERP_READ_TOKEN") or source.get("SJAGENT_AGENT_READ_TOKEN") or "").strip())
    return {
        "urlConfigured": url_ok,
        "tokenConfigured": token_ok,
        "ready": url_ok and token_ok,
    }


def _build_request_url(base_url, biz_date, scope, slot, morning_time, as_of):
    check(scope in SCOPES, "筛选口径无效")
    parts = urlsplit(base_url)
    check(parts.scheme in ("http", "https") and bool(parts.netloc), "ERP接口地址格式无效")
    query = dict(parse_qsl(parts.query, keep_blank_values=False))
    for key in ("date", "as_of", "limit"):
        query.pop(key, None)
    query.update(scope=scope, slot=slot, morning_time=morning_time)
    if as_of:
        query.update(as_of=as_of, date=biz_date)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def fetch_summary(biz_date, scope="bag_only", env=None, *, slot, morning_time, as_of=None):
    """Fetch read-only bag silkscreen work-order summary from Polaris ERP (timeout <= 5s)."""
    source = os.environ if env is None else env
    base_url = resolve_erp_url(source)
    token = (source.get("POLARIS_ERP_READ_TOKEN") or source.get("SJAGENT_AGENT_READ_TOKEN") or "").strip()
    if not base_url:
        raise ValueError("未配置 ERP 工单汇总接口地址")
    if not token:
        raise ValueError("未配置 ERP 只读鉴权密钥")
    url = _build_request_url(base_url, biz_date, scope, slot, morning_time, as_of)
    req = Request(
        url,
        headers={
            "X-SJ-Agent-Token": token,
            "Accept": "application/json",
            "User-Agent": "polaris-agent-bag_reminder",
        },
        method="GET",
    )
    try:
        with urlopen(req, timeout=ERP_TIMEOUT) as resp:
            status = getattr(resp, "status", 200)
            if status != 200:
                raise ValueError(f"ERP接口返回异常状态 {status}")
            raw = resp.read(262144)
    except HTTPError as exc:
        if exc.code in (401, 403):
            raise ValueError(f"ERP鉴权失败({exc.code})") from None
        raise ValueError(f"ERP接口返回 HTTP {exc.code}") from None
    except URLError as exc:
        reason = getattr(exc, "reason", None)
        if isinstance(reason, TimeoutError) or "timed out" in str(reason).lower():
            raise ValueError("ERP接口请求超时") from None
        raise ValueError("ERP接口网络不可达") from None
    except TimeoutError:
        raise ValueError("ERP接口请求超时") from None
    except OSError:
        raise ValueError("ERP接口连接异常") from None

    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ValueError("ERP返回内容不是有效 JSON") from None

    if not isinstance(data, dict) or data.get("ok") is not True:
        raise ValueError("ERP返回 ok 非真")

    check(data.get("scope") == "bag_only", "ERP提醒范围不匹配")
    r = data.get("reminder")
    check(isinstance(r, dict) and r.get("slot") == slot, "ERP提醒时段不匹配")
    for key in ("unmade_total", "cycle_made"):
        check(type(r.get(key)) is int and 0 <= r[key] <= 99999, "ERP提醒计数无效")
    items = r.get("unmade_items")
    check(isinstance(items, list) and all(isinstance(i, dict) for i in items), "ERP提醒明细无效")
    return data


def format_item(item):
    qty = str(item.get("quantity", "")).strip()
    match = re.fullmatch(r"([0-9]{1,6}(?:\.[0-9]{1,6})?)\s*((?:[\u3400-\u9fff]{1,4}|[Pp][Cc][Ss]?))?", qty)
    check(match, "工单数量格式无效")
    number, unit = match.groups()
    if "." in number:
        number = number.rstrip("0").rstrip(".")
    qty = number + (unit or "个")
    return {
        "customer": shared.sanitize_text(item.get("customer_name"), 12) or "未命名客户",
        "color": shared.sanitize_text(item.get("color"), 12),
        "qty": qty,
    }


def build_payload(slot, biz_date, summary, dest, is_test=False):
    r = summary["reminder"]
    shown = [] if slot == "evening" else r["unmade_items"][:min(15, r["unmade_total"])]
    return {
        "bag_silkscreen": True,
        "slot": slot,
        "date": biz_date,
        "group": dest["group"],
        "formal": bool(dest["formal"]),
        "revision": int(dest["revision"]),
        "is_test": bool(is_test),
        "unmade_total": r["unmade_total"],
        "cycle_made": r["cycle_made"],
        "items": [format_item(item) for item in shown],
    }


def formal_run_id(biz_date, slot, target_group):
    return f"bag-silkscreen:{biz_date}:{slot}:{target_group}"


def test_run_id(biz_date, slot, target_group, nonce=None):
    return f"bag-silkscreen-test:{biz_date}:{slot}:{target_group}:{nonce or secrets.token_hex(4)}"


def _can_deliver(db, now):
    device = p.cfg(db, "device", {})
    if not device.get("bagSilkscreenReminder"):
        return False
    if now - device.get("at", 0) > 22:
        return False
    if p.cfg(db, "paused", False) or p.center.session(db):
        return False
    # Never preempt pending or in-flight purchase/other jobs.
    if db.execute("SELECT 1 FROM jobs WHERE state IN ('queued','reserved','submitted')").fetchone():
        return False
    return True


def deliver_pending(db, now):
    """Promote one pending_enqueue reminder into `jobs` when queue is idle and B supports bagSilkscreenReminder."""
    # Expire pending_enqueue items past their 30-minute grace window.
    for row in db.execute(
        "SELECT id, scheduled_at, created_at FROM bag_reminder_runs WHERE status='pending_enqueue'"
    ).fetchall():
        base_ts = row["scheduled_at"] or row["created_at"]
        if now >= base_ts + shared.GRACE_SECONDS:
            db.execute(
                "UPDATE bag_reminder_runs SET status='expired', error='超过30分钟宽限窗未送出', updated_at=? WHERE id=?",
                (now, row["id"]),
            )

    if not _can_deliver(db, now):
        return None

    cfg = settings(db)
    pending = db.execute(
        """SELECT * FROM bag_reminder_runs
           WHERE status='pending_enqueue' AND job_id IS NULL
           ORDER BY created_at ASC, rowid ASC LIMIT 1"""
    ).fetchone()
    if not pending:
        return None

    if not pending["is_test"] and not cfg["enabled"]:
        db.execute(
            "UPDATE bag_reminder_runs SET status='cancelled', error='工作提醒已关闭', updated_at=? WHERE id=?",
            (now, pending["id"]),
        )
        return None

    try:
        payload = json.loads(pending["payload"])
        if pending["target_group"] != cfg["target_group"]:
            raise ValueError("目标群配置已变更")
        dest = resolve_destination(db, cfg)
        payload["group"] = dest["group"]
        payload["formal"] = dest["formal"]
        payload["revision"] = dest["revision"]
        seq = p.cfg(db, "seq", 2200) + 1
        check(seq <= 9999, "通知编号已用尽")
        task = shared.make_task(payload, dest["room"], seq)
    except (ValueError, KeyError, TypeError) as exc:
        db.execute(
            "UPDATE bag_reminder_runs SET status='failed', error=?, updated_at=? WHERE id=?",
            (str(exc)[:80], now, pending["id"]),
        )
        return None

    key = secrets.token_hex(16)
    batch = secrets.token_hex(8)
    base_ts = pending["scheduled_at"] or pending["created_at"]
    until = min(now + 1800, base_ts + shared.GRACE_SECONDS + 1200)
    if until <= now + 60:
        until = now + 1800
    full_task = dict(task, id=key, config=p.cfg(db, "revision", 1), reminder_revision=cfg["revision"])
    db.execute(
        """INSERT INTO jobs(id,batch,ord,rev,state,created,until,updated,data,actor)
           VALUES(?,?,?,1,'queued',?,?,?,?,0)""",
        (key, batch, pending["id"], now, until, now, p.enc(full_task)),
    )
    p.put(db, "seq", seq)
    p.log(db, key, "queued", 0)
    db.execute(
        "UPDATE bag_reminder_runs SET status='queued', job_id=?, preview_text=?, payload=?, updated_at=? WHERE id=?",
        (key, task["text"], p.enc(payload), now, pending["id"]),
    )
    return key


def verify(db, row, task):
    entry = db.execute("SELECT * FROM bag_reminder_runs WHERE job_id=?", (row["id"],)).fetchone()
    check(entry is not None, "工作提醒记录不存在")
    cfg = settings(db)
    if not entry["is_test"]:
        check(task.get("reminder_revision", cfg["revision"]) == cfg["revision"], "提醒配置已变化")
        check(cfg["enabled"], "工作提醒已关闭")
    check(entry["target_group"] == cfg["target_group"], "工作提醒目标群已变更")
    dest = resolve_destination(db, cfg)
    wr = task["work_reminder"]
    check(
        task["room"] == dest["room"]
        and wr["group"] == dest["group"]
        and wr["formal"] == dest["formal"]
        and wr["revision"] == dest["revision"],
        "工作提醒目标群状态已变更",
    )
    stored = json.loads(entry["payload"])
    check(stored == wr and task["text"] == render(task), "工作提醒内容校验失败")


def on_job_transition(db, row, state, reason=""):
    task = json.loads(row["data"])
    if not task.get("work_reminder", {}).get("bag_silkscreen"):
        return
    entry = db.execute("SELECT id FROM bag_reminder_runs WHERE job_id=?", (row["id"],)).fetchone()
    if not entry:
        return
    db.execute(
        "UPDATE bag_reminder_runs SET status=?, error=?, updated_at=? WHERE id=?",
        (state, reason[:80] if reason else "", p.clock(), entry["id"]),
    )


def tick(path, now=None, fetcher=None):
    """Run one scheduling cycle.

    1) Short SQLite transaction: expire overdue retries, claim due slots via INSERT OR IGNORE.
    2) Outside SQLite lock: call read-only ERP summary API (timeout <= 5s).
    3) Short SQLite transaction: record outcome/retry backoff and promote pending job if ready.
    """
    if now is None:
        now = p.clock()
    fetch_fn = fetcher or fetch_summary

    to_fetch = []
    with p.store(path) as db:
        cfg = settings(db)
        # Expire any retrying rows whose grace window has already elapsed.
        for old in db.execute(
            "SELECT id, scheduled_at, error FROM bag_reminder_runs WHERE status='erp_retrying'"
        ).fetchall():
            if now >= old["scheduled_at"] + shared.GRACE_SECONDS:
                db.execute(
                    "UPDATE bag_reminder_runs SET status='erp_failed', next_retry_at=0, error=?, updated_at=? WHERE id=?",
                    (old["error"] or "宽限窗内重试失败", now, old["id"]),
                )
        # Recover abandoned 'claimed' rows older than 60s (e.g., process crashed during HTTP call).
        for stuck in db.execute(
            "SELECT id, scheduled_at, attempts FROM bag_reminder_runs WHERE status='claimed' AND updated_at<=?",
            (now - 60,),
        ).fetchall():
            if now >= stuck["scheduled_at"] + shared.GRACE_SECONDS or stuck["attempts"] >= MAX_ERP_ATTEMPTS:
                db.execute(
                    "UPDATE bag_reminder_runs SET status='erp_failed', next_retry_at=0, error='上次拉取中断', updated_at=? WHERE id=?",
                    (now, stuck["id"]),
                )
            else:
                db.execute(
                    "UPDATE bag_reminder_runs SET status='erp_retrying', next_retry_at=?, error='上次拉取中断，准备重试', updated_at=? WHERE id=?",
                    (now, now, stuck["id"]),
                )

        dest_ready = False
        if cfg["enabled"]:
            try:
                resolve_destination(db, cfg)
                dest_ready = True
            except ValueError:
                dest_ready = False

        if cfg["enabled"] and dest_ready:
            for slot in shared.SLOTS:
                slot_cfg = cfg["slots"][slot]
                if not slot_cfg.get("enabled"):
                    continue
                matched = shared.match_window(slot_cfg["time"], now, cfg["day_mode"], cfg["skip"])
                if not matched:
                    continue
                biz_date, sched_ts = matched
                run_id = formal_run_id(biz_date, slot, cfg["target_group"])
                cur = db.execute(
                    """INSERT OR IGNORE INTO bag_reminder_runs(
                        id, biz_date, slot, is_test, target_group, scope, status,
                        item_count, attempts, next_retry_at, scheduled_at,
                        job_id, payload, preview_text, error, created_at, updated_at
                    ) VALUES(?,?,?,0,?,?,'claimed',0,0,0,?,NULL,'','','',?,?)""",
                    (run_id, biz_date, slot, cfg["target_group"], cfg["scope"], sched_ts, now, now),
                )
                if cur.rowcount == 1:
                    to_fetch.append((run_id, biz_date, slot, cfg["scope"], sched_ts, 0))
                else:
                    existing = db.execute(
                        "SELECT status, attempts, next_retry_at, scheduled_at FROM bag_reminder_runs WHERE id=?",
                        (run_id,),
                    ).fetchone()
                    if (
                        existing
                        and existing["status"] == "erp_retrying"
                        and existing["attempts"] < MAX_ERP_ATTEMPTS
                        and now >= existing["next_retry_at"]
                        and now < existing["scheduled_at"] + shared.GRACE_SECONDS
                    ):
                        db.execute(
                            "UPDATE bag_reminder_runs SET status='claimed', updated_at=? WHERE id=? AND status='erp_retrying'",
                            (now, run_id),
                        )
                        to_fetch.append(
                            (
                                run_id,
                                biz_date,
                                slot,
                                cfg["scope"],
                                existing["scheduled_at"],
                                existing["attempts"],
                            )
                        )

        if not to_fetch:
            deliver_pending(db, now)

    if not to_fetch:
        return

    # Fetch ERP outside SQLite write lock.
    results = []
    for run_id, biz_date, slot, scope, sched_ts, prev_attempts in to_fetch:
        try:
            summary = fetch_fn(biz_date, scope, slot=slot, morning_time=cfg["slots"]["morning"]["time"])
            results.append((run_id, biz_date, slot, sched_ts, prev_attempts, summary, ""))
        except Exception as exc:
            msg = str(exc) if isinstance(exc, ValueError) else f"ERP拉取异常({type(exc).__name__})"
            results.append((run_id, biz_date, slot, sched_ts, prev_attempts, None, msg[:80]))

    # Write back outcomes and enqueue if ready.
    with p.store(path) as db:
        cfg = settings(db)
        for run_id, biz_date, slot, sched_ts, prev_attempts, summary, err in results:
            # The administrator may have rebound the group during the ERP request.
            if run_id != formal_run_id(biz_date, slot, cfg["target_group"]):
                continue
            attempts = prev_attempts + 1
            if err or summary is None:
                if attempts < MAX_ERP_ATTEMPTS:
                    delay = RETRY_BACKOFFS[min(attempts - 1, len(RETRY_BACKOFFS) - 1)]
                    retry_at = now + delay
                    if retry_at < sched_ts + shared.GRACE_SECONDS:
                        db.execute(
                            """UPDATE bag_reminder_runs
                               SET status='erp_retrying', attempts=?, next_retry_at=?, error=?, updated_at=?
                               WHERE id=?""",
                            (attempts, retry_at, err, now, run_id),
                        )
                        continue
                db.execute(
                    """UPDATE bag_reminder_runs
                       SET status='erp_failed', attempts=?, next_retry_at=0, error=?, updated_at=?
                       WHERE id=?""",
                    (attempts, err, now, run_id),
                )
                continue

            count = summary["reminder"]["unmade_total"]
            slot_cfg = cfg["slots"][slot]
            if count == 0 and slot_cfg.get("skip_zero", True):
                db.execute(
                    """UPDATE bag_reminder_runs
                       SET status='skipped_zero', item_count=0, attempts=?, next_retry_at=0,
                           payload='', preview_text='', error='', updated_at=?
                       WHERE id=?""",
                    (attempts, now, run_id),
                )
                continue

            try:
                dest = resolve_destination(db, cfg)
                payload = build_payload(slot, biz_date, summary, dest, is_test=False)
                text = shared.make_task(payload, dest["room"], "0000")["text"]
            except ValueError as exc:
                db.execute(
                    """UPDATE bag_reminder_runs
                       SET status='erp_failed', attempts=?, next_retry_at=0, error=?, updated_at=?
                       WHERE id=?""",
                    (attempts, str(exc)[:80], now, run_id),
                )
                continue

            db.execute(
                """UPDATE bag_reminder_runs
                   SET status='pending_enqueue', item_count=?, attempts=?, next_retry_at=0,
                       payload=?, preview_text=?, error='', updated_at=?
                   WHERE id=?""",
                (count, attempts, p.enc(payload), text, now, run_id),
            )

        deliver_pending(db, now)


def snapshot(db):
    cfg = settings(db)
    # Keep proved formal group's room_revision synced with directory25 if present.
    if cfg.get("formal") and cfg.get("proved"):
        rows = p.discovery.catalog(db)
        dest = next((x for x in rows.values() if x["name"] == cfg["target_group"] and p.discovery.verified(x)), None)
        if dest and dest.get("mode") == "工作群":
            cfg["room"] = dest["room"]
            cfg["room_revision"] = dest["revision"]

    runs = []
    for r in db.execute(
        """SELECT r.id, r.biz_date, r.slot, r.is_test, r.target_group, r.scope, r.status,
                  r.item_count, r.attempts, r.next_retry_at, r.job_id, r.preview_text,
                  r.error, r.created_at, r.updated_at,
                  j.state AS job_state, j.reason AS job_reason
           FROM bag_reminder_runs r
           LEFT JOIN jobs j ON j.id = r.job_id
           ORDER BY r.created_at DESC, r.rowid DESC LIMIT 30"""
    ).fetchall():
        runs.append(
            {
                "id": r["id"],
                "bizDate": r["biz_date"],
                "slot": r["slot"],
                "isTest": bool(r["is_test"]),
                "targetGroup": r["target_group"],
                "scope": r["scope"],
                "status": r["status"],
                "itemCount": r["item_count"],
                "attempts": r["attempts"],
                "nextRetryAt": r["next_retry_at"],
                "jobId": r["job_id"] or "",
                "jobState": r["job_state"] or "",
                "jobReason": r["job_reason"] or "",
                "previewText": r["preview_text"] or "",
                "error": r["error"] or "",
                "createdAt": r["created_at"],
                "updatedAt": r["updated_at"],
            }
        )
    try:
        resolve_destination(db, cfg)
        binding = "verified" if cfg["formal"] else "test"
    except ValueError:
        binding = "pending" if cfg["pending"] else "invalid"
    return {
        "binding": binding,
        "config": cfg,
        "env": env_status(),
        "runs": runs,
    }


def _validate_save(db, b):
    old = settings(db)
    check(type(b.get("revision")) is int and b["revision"] == old["revision"], "工作提醒配置已变更，请刷新")
    check(type(b.get("enabled")) is bool, "总开关格式错误")
    scope = b.get("scope")
    check(scope in SCOPES, "筛选口径无效")
    day_mode = b.get("day_mode", "daily")
    check(day_mode in shared.DAY_MODES, "生效日策略无效")
    skip = b.get("skip", [])
    check(isinstance(skip, list) and len(skip) <= 64, "停发日期列表过长")
    clean_skip = []
    for d in skip:
        check(isinstance(d, str) and bool(shared.DATE_RE.fullmatch(d)), "停发日期格式须为 YYYY-MM-DD")
        check(datetime.strptime(d, "%Y-%m-%d").date().isoformat() == d, "停发日期无效")
        if d not in clean_skip:
            clean_skip.append(d)

    raw_slots = b.get("slots")
    check(isinstance(raw_slots, dict) and set(raw_slots) == set(shared.SLOTS), "三段配置不完整")
    clean_slots = {}
    for slot in shared.SLOTS:
        sc = raw_slots[slot]
        check(isinstance(sc, dict), f"{slot} 时段格式错误")
        check(type(sc.get("enabled")) is bool, f"{slot} 开关格式错误")
        check(type(sc.get("skip_zero")) is bool, f"{slot} 零单静音格式错误")
        t = sc.get("time")
        check(isinstance(t, str) and bool(shared.TIME_RE.fullmatch(t)), f"{slot} 时间须为 00:00~23:59")
        clean_slots[slot] = {"enabled": sc["enabled"], "time": t, "skip_zero": sc["skip_zero"]}

    target_group = b.get("target_group")
    check(isinstance(target_group, str) and (target_group.strip() or not b["enabled"]), "请选择或填写目标群全名")
    target_group = target_group.strip()
    if target_group:
        check(target_group != TARGETS[3] and target_group != p.center.group(db), "内部通知群不可作为工作提醒目标群")
    suppliers = {r["group"] for r in p.parallel.profiles(db).values() if r.get("formal")}
    check(target_group not in suppliers, "正式进货群不可同时绑定工作提醒")

    new_cfg = dict(old)
    new_cfg.update(
        enabled=b["enabled"],
        target_group=target_group,
        scope=scope,
        day_mode=day_mode,
        skip=clean_skip,
        slots=clean_slots,
        revision=old["revision"] + 1,
    )

    if not target_group:
        new_cfg.update(formal=False, proved=False, pending="", room=0, room_revision=0)
    elif target_group in ROOMS:
        new_cfg.update(
            formal=False,
            proved=True,
            pending="",
            room=ROOMS.index(target_group) + 1,
            room_revision=0,
        )
    else:
        check(
            group_name(target_group) and target_group not in TARGETS,
            "正式群名限 2 至 24 个常用中英文、数字及标点",
        )
        same_formal = old.get("formal") and old.get("target_group") == target_group
        if same_formal and old.get("proved") and not old.get("pending"):
            new_cfg.update(formal=True, proved=True, pending="")
        elif same_formal and old.get("pending"):
            new_cfg.update(formal=True, proved=False, pending=old["pending"], room=0, room_revision=0)
        else:
            new_cfg.update(
                formal=True,
                proved=False,
                pending=secrets.token_hex(8),
                room=0,
                room_revision=0,
            )
    return old, new_cfg


def admin(path, b, actor, fetcher=None):
    op = b["op"]
    fetch_fn = fetcher or fetch_summary

    if op == "bagReminderSave":
        with p.store(path) as db:
            old, new_cfg = _validate_save(db, b)
            target_changed = old.get("target_group") != new_cfg["target_group"]
            if target_changed:
                check(
                    not db.execute(
                        """SELECT 1 FROM jobs WHERE state IN ('reserved','submitted')
                           AND json_type(data,'$.work_reminder.bag_silkscreen') IS NOT NULL"""
                    ).fetchone(),
                    "有工作提醒正在发送，请稍后切换目标群",
                )
                for row in db.execute(
                    """SELECT * FROM jobs WHERE state='queued'
                       AND json_type(data,'$.work_reminder.bag_silkscreen') IS NOT NULL"""
                ).fetchall():
                    p.transition(db, row, "cancelled", "提袋丝印目标群已变更")
                db.execute(
                    """UPDATE bag_reminder_runs SET status='cancelled', updated_at=?, error='提袋丝印目标群已变更'
                       WHERE status IN ('pending_enqueue','erp_retrying','claimed')""",
                    (p.clock(),),
                )
            p.put(db, "bag_reminder", new_cfg)
            p.put(db, "directory25", p.discovery.catalog(db))
            p.duty.tick(db)
            p.log(db, "bag_reminder", "bagReminderSave", actor)
            return {"ok": True, "bagReminder": snapshot(db)}

    if op == "bagReminderPreview":
        slot = b.get("slot", "evening")
        check(slot in shared.SLOTS, "请选择有效时段")
        with p.store(path) as db:
            cfg = settings(db)
            scope = b.get("scope", cfg["scope"])
            check(scope in SCOPES, "筛选口径无效")
            biz_date, as_of = shared.manual_cutoff(b, cfg, slot)
            preview_dest = {
                "room": 1,
                "group": ROOMS[0],
                "formal": False,
                "revision": 0,
            }
            if cfg.get("formal") and cfg.get("proved") and cfg.get("room", 0) > 4:
                preview_dest = {
                    "room": cfg["room"],
                    "group": cfg["target_group"],
                    "formal": True,
                    "revision": max(1, int(cfg.get("room_revision", 1))),
                }
            elif not cfg.get("formal") and cfg.get("target_group") in ROOMS:
                preview_dest = {
                    "room": ROOMS.index(cfg["target_group"]) + 1,
                    "group": cfg["target_group"],
                    "formal": False,
                    "revision": 0,
                }
            skip_zero = bool(cfg["slots"][slot].get("skip_zero", True))
        # ERP fetch outside SQLite write lock.
        summary = fetch_fn(biz_date, scope, slot=slot, morning_time=cfg["slots"]["morning"]["time"], as_of=as_of)
        count = summary["reminder"]["unmade_total"]
        payload = build_payload(slot, biz_date, summary, preview_dest, is_test=False)
        text = shared.make_task(payload, preview_dest["room"], "0000")["text"]
        return {
            "ok": True,
            "slot": slot,
            "bizDate": biz_date,
            "scope": scope,
            "itemCount": count,
            "wouldSkipZero": count == 0 and skip_zero,
            "text": text,
            "cycleMade": summary["reminder"]["cycle_made"],
        }

    if op == "bagReminderTest":
        slot = b.get("slot", "evening")
        check(slot in shared.SLOTS, "请选择有效时段")
        with p.store(path) as db:
            cfg = settings(db)
            check(type(b.get("revision")) is int and b["revision"] == cfg["revision"], "工作提醒配置已变更，请刷新")
            check(not p.cfg(db, "paused", False), "队列暂停中，请先恢复队列后再试发")
            check(not p.center.session(db), "当前正在联调，请稍后试发")
            if cfg.get("formal"):
                check(b.get("confirmFormal") is True, "向正式群试发需要二次确认")
            dest = resolve_destination(db, cfg)
            biz_date, as_of = shared.manual_cutoff(b, cfg, slot)
            scope = cfg["scope"]
            target_group = cfg["target_group"]

        now = p.clock()
        run_id = test_run_id(biz_date, slot, target_group)
        try:
            summary = fetch_fn(biz_date, scope, slot=slot, morning_time=cfg["slots"]["morning"]["time"], as_of=as_of)
            count = summary["reminder"]["unmade_total"]
            payload = build_payload(slot, biz_date, summary, dest, is_test=True)
            preview_text = shared.make_task(payload, dest["room"], "0000")["text"]
        except Exception as exc:
            err_msg = str(exc) if isinstance(exc, ValueError) else f"ERP拉取异常({type(exc).__name__})"
            with p.store(path) as db:
                db.execute(
                    """INSERT INTO bag_reminder_runs(
                        id, biz_date, slot, is_test, target_group, scope, status,
                        item_count, attempts, next_retry_at, scheduled_at,
                        job_id, payload, preview_text, error, created_at, updated_at
                    ) VALUES(?,?,?,1,?,?,'erp_failed',0,1,0,?,NULL,'','',?,?,?)""",
                    (run_id, biz_date, slot, target_group, scope, now, err_msg[:80], now, now),
                )
            raise ValueError(err_msg[:80]) from None

        with p.store(path) as db:
            cur_cfg = settings(db)
            check(cur_cfg["revision"] == b["revision"], "工作提醒配置已变更，请重试")
            db.execute(
                """INSERT INTO bag_reminder_runs(
                    id, biz_date, slot, is_test, target_group, scope, status,
                    item_count, attempts, next_retry_at, scheduled_at,
                    job_id, payload, preview_text, error, created_at, updated_at
                ) VALUES(?,?,?,1,?,?,'pending_enqueue',?,1,0,?,NULL,?,?,'',?,?)""",
                (run_id, biz_date, slot, target_group, scope, count, now, p.enc(payload), preview_text, now, now),
            )
            p.log(db, run_id, "bagReminderTest", actor)
            deliver_pending(db, now)
            job_id = db.execute("SELECT job_id FROM bag_reminder_runs WHERE id=?", (run_id,)).fetchone()[0]
            return {
                "ok": True,
                "runId": run_id,
                "jobId": job_id or "",
                "queued": bool(job_id),
                "text": preview_text,
                "bagReminder": snapshot(db),
            }

    raise ValueError("不支持的工作提醒操作")
