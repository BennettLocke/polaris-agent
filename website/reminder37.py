"""Scheduled UV production work-order reminders.

Read-only ERP summary fetch (outside SQLite locks), idempotent run journal,
cross-midnight grace window, low-priority delivery behind purchase notices.
"""

from datetime import datetime, timedelta, timezone
import json
import os
import re
import secrets
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

import purchase as p
from contract22 import ROOMS, TARGETS, check, group_name, render

TZ = timezone(timedelta(hours=8))
GRACE_SECONDS = 30 * 60
ERP_TIMEOUT = 5
MAX_ERP_ATTEMPTS = 3  # 1 initial + 2 backoff retries within the 30-minute grace window
RETRY_BACKOFFS = (60, 180)
SCOPES = ("all", "exclude_screen_print", "uv_only")
DAY_MODES = ("daily", "workdays")
SLOTS = ("evening", "night", "morning")
SLOT_LABELS = {"evening": "傍晚提醒", "night": "晚间清单", "morning": "零点/次日遗留"}
TIME_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
DATE_RE = re.compile(r"^20[0-9]{2}-[01][0-9]-[0-3][0-9]$")
UNSAFE_SUB = re.compile(r"(?:https?://\S+|www\.\S+|[0-9]{7,}|@)", re.I)
KEEP_CHARS = re.compile(r"[^A-Za-z0-9.\u3400-\u9fff·+\-/ ]+")

DEFAULT_CONFIG = {
    "enabled": False,
    "target_group": ROOMS[0],  # 北极星测试群 (safe pilot default)
    "formal": False,
    "proved": True,
    "pending": "",
    "room": 1,
    "room_revision": 0,
    "scope": "all",
    "max_items": 6,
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
        """CREATE TABLE IF NOT EXISTS work_reminder_runs(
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
        "CREATE INDEX IF NOT EXISTS work_reminder_runs_recent ON work_reminder_runs(created_at DESC)"
    )
    db.execute(
        "CREATE INDEX IF NOT EXISTS work_reminder_runs_status ON work_reminder_runs(status, next_retry_at)"
    )


def _clone_default():
    return json.loads(json.dumps(DEFAULT_CONFIG, ensure_ascii=False))


def settings(db):
    raw = p.cfg(db, "reminder37")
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
        "max_items",
        "day_mode",
        "skip",
        "revision",
    ):
        if k in raw:
            merged[k] = raw[k]
    raw_slots = raw.get("slots") if isinstance(raw.get("slots"), dict) else {}
    for slot in SLOTS:
        if isinstance(raw_slots.get(slot), dict):
            merged["slots"][slot].update(raw_slots[slot])
    return merged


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
    p.put(db, "reminder37", cfg)
    p.log(db, "reminder37", "verified37", 0)


def resolve_erp_url(env=None):
    source = os.environ if env is None else env
    full = (source.get("POLARIS_ERP_UV_SUMMARY_URL") or "").strip()
    if full:
        return full
    base = (source.get("POLARIS_ERP_BASE_URL") or "").strip()
    if base:
        return base.rstrip("/") + "/api/workflow/orders/uv-reminder-summary"
    return ""


def env_status(env=None):
    source = os.environ if env is None else env
    url_ok = bool(resolve_erp_url(source))
    token_ok = bool((source.get("POLARIS_ERP_READ_TOKEN") or "").strip())
    return {
        "urlConfigured": url_ok,
        "tokenConfigured": token_ok,
        "ready": url_ok and token_ok,
    }


def _build_request_url(base_url, biz_date, scope, limit=20):
    parts = urlsplit(base_url)
    check(parts.scheme in ("http", "https") and bool(parts.netloc), "ERP接口地址格式无效")
    query = dict(parse_qsl(parts.query, keep_blank_values=False))
    query.update(date=biz_date, scope=scope, limit=str(limit))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def fetch_summary(biz_date, scope="all", limit=20, env=None):
    """Fetch read-only UV work-order summary from Polaris ERP (timeout <= 5s)."""
    source = os.environ if env is None else env
    base_url = resolve_erp_url(source)
    token = (source.get("POLARIS_ERP_READ_TOKEN") or "").strip()
    if not base_url:
        raise ValueError("未配置 ERP 工单汇总接口地址")
    if not token:
        raise ValueError("未配置 ERP 只读鉴权密钥")
    url = _build_request_url(base_url, biz_date, scope, limit=limit)
    req = Request(
        url,
        headers={
            "X-SJ-Agent-Token": token,
            "Accept": "application/json",
            "User-Agent": "polaris-agent-reminder37",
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

    counts = data.get("counts")
    if not isinstance(counts, dict):
        raise ValueError("ERP返回缺少 counts 字段")
    parsed_counts = {}
    for key in ("today_total", "today_made", "today_unmade", "yesterday_unmade", "older_unmade"):
        val = counts.get(key, 0)
        if isinstance(val, bool) or not isinstance(val, int) or val < 0:
            raise ValueError(f"ERP计数 {key} 格式无效")
        parsed_counts[key] = min(val, 99999)

    today_items = data.get("today_unmade_items", [])
    yesterday_items = data.get("yesterday_unmade_items", [])
    if not isinstance(today_items, list) or not isinstance(yesterday_items, list):
        raise ValueError("ERP返回明细列表格式无效")

    return {
        "ok": True,
        "date": str(data.get("date") or biz_date),
        "scope": str(data.get("scope") or scope),
        "counts": parsed_counts,
        "today_unmade_items": [x for x in today_items if isinstance(x, dict)],
        "yesterday_unmade_items": [x for x in yesterday_items if isinstance(x, dict)],
    }


def sanitize_text(raw, limit):
    if raw is None:
        return ""
    s = str(raw).replace("\r", " ").replace("\n", " ").replace("\t", " ")
    s = s.replace("（", " ").replace("）", " ").replace("(", " ").replace(")", " ")
    s = UNSAFE_SUB.sub(" ", s)
    s = KEEP_CHARS.sub("", s)
    s = re.sub(r"\s+", " ", s).strip()
    if limit <= 0:
        return ""
    return s[:limit].strip()


def format_item(raw_item, index):
    """Sanitize and fit one work-order item so the rendered line is strictly <= 36 chars."""
    raw_qty = raw_item.get("quantity", 0)
    try:
        qty = max(0, min(999999, int(raw_qty)))
    except (TypeError, ValueError):
        qty = 0

    customer = sanitize_text(raw_item.get("customer_name", ""), 10)
    goods = sanitize_text(raw_item.get("goods_name", ""), 14) or "礼盒工单"
    remark = sanitize_text(raw_item.get("remark", ""), 10)
    color = sanitize_text(raw_item.get("color", ""), 8)
    is_screen = bool(raw_item.get("is_screen_print"))

    if is_screen:
        if "丝印" in remark:
            tag = remark
        elif remark:
            tag = f"丝印·{remark}"
        else:
            tag = "丝印"
    else:
        tag = remark or color
    tag = sanitize_text(tag, 12)

    prefix_len = len(f"{index}. ")
    qty_len = len(f" {qty}套")

    def line_len(c, g, t):
        label_len = (len(c) + 1 + len(g)) if c else len(g)
        tag_len = (len(t) + 2) if t else 0
        return prefix_len + label_len + qty_len + tag_len

    # Trim progressively to strictly stay within 36 chars without cutting numbers.
    if line_len(customer, goods, tag) > 36 and tag:
        avail = 36 - line_len(customer, goods, "") - 2
        if avail >= 2:
            tag = tag[:avail].strip()
        else:
            tag = ""
    if line_len(customer, goods, tag) > 36 and customer:
        avail = 36 - line_len("", goods, tag) - 1
        customer = customer[: max(0, avail)].strip()
    if line_len(customer, goods, tag) > 36:
        avail = max(1, 36 - prefix_len - qty_len - ((len(tag) + 2) if tag else 0) - ((len(customer) + 1) if customer else 0))
        goods = goods[:avail].strip() or "工单"
    # Re-apply strict field caps after trimming.
    customer = customer[:12].strip()
    goods = (goods[:16].strip() or "工单")
    tag = tag[:12].strip()
    return {"customer": customer, "goods": goods, "qty": qty, "tag": tag}


def pending_count(slot, summary):
    counts = summary["counts"]
    if slot in ("evening", "night"):
        return counts["today_unmade"]
    return counts["yesterday_unmade"] + counts["older_unmade"]


def resolve_destination(db, cfg):
    name = cfg["target_group"]
    if not cfg.get("formal"):
        check(name in ROOMS, "测试目标群无效")
        idx = ROOMS.index(name) + 1
        room_cfg = p.rooms(db)[idx - 1]
        check(room_cfg["enabled"] and room_cfg["role"] != "只读", "所选测试群已停用或只读")
        return {"room": idx, "group": name, "formal": False, "revision": 0}
    check(not cfg.get("pending") and cfg.get("proved"), "正式工作群等待 B 端核实")
    rows = p.discovery.catalog(db)
    dest = rows.get(str(cfg.get("room", 0)))
    if not dest or dest["name"] != name:
        dest = next((x for x in rows.values() if x["name"] == name), None)
    check(
        dest
        and p.discovery.verified(dest)
        and dest["mode"] == "工作群"
        and dest["duty"] is False,
        "正式工作群未通过 B 端核实",
    )
    return {"room": dest["room"], "group": name, "formal": True, "revision": dest["revision"]}


def build_payload(slot, biz_date, summary, dest, max_items, is_test=False):
    counts = summary["counts"]
    max_items = max(3, min(10, int(max_items)))
    items = []
    truncated_total = 0

    if slot == "night" and counts["today_unmade"] > 0:
        src = summary["today_unmade_items"]
        # 1 header + up to 10 items + optional 1 fold line <= 12
        cap = min(max_items, 10)
        shown = src[:cap]
        if counts["today_unmade"] > len(shown):
            truncated_total = counts["today_unmade"]
        items = [format_item(raw, idx) for idx, raw in enumerate(shown, 1)]
    elif slot == "morning" and counts["yesterday_unmade"] > 0:
        src = summary["yesterday_unmade_items"]
        older_line = 1 if counts["older_unmade"] > 0 else 0
        # Reserve 1 line for header, optional 1 for older backlog, optional 1 for fold line.
        # First check if all yesterday_unmade fit without folding:
        no_fold_cap = min(max_items, 12 - 1 - older_line)
        if counts["yesterday_unmade"] <= len(src) and counts["yesterday_unmade"] <= no_fold_cap:
            shown = src[: counts["yesterday_unmade"]]
            truncated_total = 0
        else:
            fold_cap = min(max_items, 12 - 1 - older_line - 1)
            shown = src[: max(1, fold_cap)]
            if counts["yesterday_unmade"] > len(shown):
                truncated_total = counts["yesterday_unmade"]
        items = [format_item(raw, idx) for idx, raw in enumerate(shown, 1)]

    return {
        "slot": slot,
        "date": biz_date,
        "group": dest["group"],
        "formal": bool(dest["formal"]),
        "revision": int(dest["revision"]),
        "is_test": bool(is_test),
        "today_total": counts["today_total"],
        "today_made": counts["today_made"],
        "today_unmade": counts["today_unmade"],
        "yesterday_unmade": counts["yesterday_unmade"],
        "older_unmade": counts["older_unmade"],
        "items": items,
        "truncated_total": truncated_total,
    }


def make_task(payload, room, ref):
    task = {
        "kind": "工作提醒",
        "origin": "工作提醒",
        "room": room,
        "vendor": 0,
        "items": [],
        "ref": str(ref),
        "priority": 9,
        "format": "工作提醒",
        "work_reminder": payload,
    }
    task["text"] = render(task)
    return task


def is_active_day(biz_date_obj, day_mode, skip):
    iso = biz_date_obj.isoformat()
    if iso in (skip or ()):
        return False
    if day_mode == "workdays" and biz_date_obj.weekday() >= 5:
        return False
    return True


def match_window(slot_time, now, day_mode="daily", skip=()):
    """Check if `now` falls in [scheduled_ts, scheduled_ts + 30min) in Beijing time.

    Checks both today and yesterday (Beijing calendar) so cross-midnight windows
    like 00:00 -> [00:00, 00:30) and 23:45 -> [23:45, 00:15) work accurately.
    Returns (biz_date_str, scheduled_ts) or None.
    """
    if not isinstance(slot_time, str) or not TIME_RE.fullmatch(slot_time):
        return None
    hour, minute = map(int, slot_time.split(":"))
    local = datetime.fromtimestamp(now, TZ)
    for delta_days in (0, 1):
        day = (local - timedelta(days=delta_days)).date()
        sched_dt = datetime(day.year, day.month, day.day, hour, minute, tzinfo=TZ)
        sched_ts = int(sched_dt.timestamp())
        if sched_ts <= now < sched_ts + GRACE_SECONDS:
            if not is_active_day(day, day_mode, skip):
                return None
            return day.isoformat(), sched_ts
    return None


def formal_run_id(biz_date, slot, target_group):
    return f"uv:{biz_date}:{slot}:{target_group}"


def test_run_id(biz_date, slot, target_group, nonce=None):
    return f"uv-test:{biz_date}:{slot}:{target_group}:{nonce or secrets.token_hex(4)}"


def _can_deliver(db, now):
    device = p.cfg(db, "device", {})
    if not device.get("reminder37"):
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
    """Promote one pending_enqueue reminder into `jobs` when queue is idle and B supports reminder37."""
    # Expire pending_enqueue items past their 30-minute grace window.
    for row in db.execute(
        "SELECT id, scheduled_at, created_at FROM work_reminder_runs WHERE status='pending_enqueue'"
    ).fetchall():
        base_ts = row["scheduled_at"] or row["created_at"]
        if now >= base_ts + GRACE_SECONDS:
            db.execute(
                "UPDATE work_reminder_runs SET status='expired', error='超过30分钟宽限窗未送出', updated_at=? WHERE id=?",
                (now, row["id"]),
            )

    if not _can_deliver(db, now):
        return None

    cfg = settings(db)
    pending = db.execute(
        """SELECT * FROM work_reminder_runs
           WHERE status='pending_enqueue' AND job_id IS NULL
           ORDER BY created_at ASC, rowid ASC LIMIT 1"""
    ).fetchone()
    if not pending:
        return None

    if not pending["is_test"] and not cfg["enabled"]:
        db.execute(
            "UPDATE work_reminder_runs SET status='cancelled', error='工作提醒已关闭', updated_at=? WHERE id=?",
            (now, pending["id"]),
        )
        return None

    try:
        payload = json.loads(pending["payload"])
        if pending["target_group"] != cfg["target_group"]:
            raise ValueError("目标群配置已变更")
        dest = resolve_destination(db, cfg)
        payload["room_check"] = None  # ensure clean sync below
        payload.pop("room_check", None)
        payload["group"] = dest["group"]
        payload["formal"] = dest["formal"]
        payload["revision"] = dest["revision"]
        seq = p.cfg(db, "seq", 2200) + 1
        check(seq <= 9999, "通知编号已用尽")
        task = make_task(payload, dest["room"], seq)
    except (ValueError, KeyError, TypeError) as exc:
        db.execute(
            "UPDATE work_reminder_runs SET status='failed', error=?, updated_at=? WHERE id=?",
            (str(exc)[:80], now, pending["id"]),
        )
        return None

    key = secrets.token_hex(16)
    batch = secrets.token_hex(8)
    base_ts = pending["scheduled_at"] or pending["created_at"]
    until = min(now + 1800, base_ts + GRACE_SECONDS + 1200)
    if until <= now + 60:
        until = now + 1800
    full_task = dict(task, id=key, config=p.cfg(db, "revision", 1))
    db.execute(
        """INSERT INTO jobs(id,batch,ord,rev,state,created,until,updated,data,actor)
           VALUES(?,?,?,1,'queued',?,?,?,?,0)""",
        (key, batch, pending["id"], now, until, now, p.enc(full_task)),
    )
    p.put(db, "seq", seq)
    p.log(db, key, "queued", 0)
    db.execute(
        "UPDATE work_reminder_runs SET status='queued', job_id=?, preview_text=?, payload=?, updated_at=? WHERE id=?",
        (key, task["text"], p.enc(payload), now, pending["id"]),
    )
    return key


def verify(db, row, task):
    entry = db.execute("SELECT * FROM work_reminder_runs WHERE job_id=?", (row["id"],)).fetchone()
    check(entry is not None, "工作提醒记录不存在")
    cfg = settings(db)
    if not entry["is_test"]:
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
    if "work_reminder" not in task:
        return
    entry = db.execute("SELECT id FROM work_reminder_runs WHERE job_id=?", (row["id"],)).fetchone()
    if not entry:
        return
    db.execute(
        "UPDATE work_reminder_runs SET status=?, error=?, updated_at=? WHERE id=?",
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
            "SELECT id, scheduled_at, error FROM work_reminder_runs WHERE status='erp_retrying'"
        ).fetchall():
            if now >= old["scheduled_at"] + GRACE_SECONDS:
                db.execute(
                    "UPDATE work_reminder_runs SET status='erp_failed', next_retry_at=0, error=?, updated_at=? WHERE id=?",
                    (old["error"] or "宽限窗内重试失败", now, old["id"]),
                )
        # Recover abandoned 'claimed' rows older than 60s (e.g., process crashed during HTTP call).
        for stuck in db.execute(
            "SELECT id, scheduled_at, attempts FROM work_reminder_runs WHERE status='claimed' AND updated_at<=?",
            (now - 60,),
        ).fetchall():
            if now >= stuck["scheduled_at"] + GRACE_SECONDS or stuck["attempts"] >= MAX_ERP_ATTEMPTS:
                db.execute(
                    "UPDATE work_reminder_runs SET status='erp_failed', next_retry_at=0, error='上次拉取中断', updated_at=? WHERE id=?",
                    (now, stuck["id"]),
                )
            else:
                db.execute(
                    "UPDATE work_reminder_runs SET status='erp_retrying', next_retry_at=?, error='上次拉取中断，准备重试', updated_at=? WHERE id=?",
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
            for slot in SLOTS:
                slot_cfg = cfg["slots"][slot]
                if not slot_cfg.get("enabled"):
                    continue
                matched = match_window(slot_cfg["time"], now, cfg["day_mode"], cfg["skip"])
                if not matched:
                    continue
                biz_date, sched_ts = matched
                run_id = formal_run_id(biz_date, slot, cfg["target_group"])
                cur = db.execute(
                    """INSERT OR IGNORE INTO work_reminder_runs(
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
                        "SELECT status, attempts, next_retry_at, scheduled_at FROM work_reminder_runs WHERE id=?",
                        (run_id,),
                    ).fetchone()
                    if (
                        existing
                        and existing["status"] == "erp_retrying"
                        and existing["attempts"] < MAX_ERP_ATTEMPTS
                        and now >= existing["next_retry_at"]
                        and now < existing["scheduled_at"] + GRACE_SECONDS
                    ):
                        db.execute(
                            "UPDATE work_reminder_runs SET status='claimed', updated_at=? WHERE id=? AND status='erp_retrying'",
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
            summary = fetch_fn(biz_date, scope, 20)
            results.append((run_id, biz_date, slot, sched_ts, prev_attempts, summary, ""))
        except Exception as exc:
            msg = str(exc) if isinstance(exc, ValueError) else f"ERP拉取异常({type(exc).__name__})"
            results.append((run_id, biz_date, slot, sched_ts, prev_attempts, None, msg[:80]))

    # Write back outcomes and enqueue if ready.
    with p.store(path) as db:
        cfg = settings(db)
        for run_id, biz_date, slot, sched_ts, prev_attempts, summary, err in results:
            attempts = prev_attempts + 1
            if err or summary is None:
                if attempts < MAX_ERP_ATTEMPTS:
                    delay = RETRY_BACKOFFS[min(attempts - 1, len(RETRY_BACKOFFS) - 1)]
                    retry_at = now + delay
                    if retry_at < sched_ts + GRACE_SECONDS:
                        db.execute(
                            """UPDATE work_reminder_runs
                               SET status='erp_retrying', attempts=?, next_retry_at=?, error=?, updated_at=?
                               WHERE id=?""",
                            (attempts, retry_at, err, now, run_id),
                        )
                        continue
                db.execute(
                    """UPDATE work_reminder_runs
                       SET status='erp_failed', attempts=?, next_retry_at=0, error=?, updated_at=?
                       WHERE id=?""",
                    (attempts, err, now, run_id),
                )
                continue

            count = pending_count(slot, summary)
            slot_cfg = cfg["slots"][slot]
            if count == 0 and slot_cfg.get("skip_zero", True):
                db.execute(
                    """UPDATE work_reminder_runs
                       SET status='skipped_zero', item_count=0, attempts=?, next_retry_at=0,
                           payload='', preview_text='', error='', updated_at=?
                       WHERE id=?""",
                    (attempts, now, run_id),
                )
                continue

            try:
                dest = resolve_destination(db, cfg)
                payload = build_payload(slot, biz_date, summary, dest, cfg["max_items"], is_test=False)
                text = render(make_task(payload, dest["room"], "0000"))
            except ValueError as exc:
                db.execute(
                    """UPDATE work_reminder_runs
                       SET status='erp_failed', attempts=?, next_retry_at=0, error=?, updated_at=?
                       WHERE id=?""",
                    (attempts, str(exc)[:80], now, run_id),
                )
                continue

            db.execute(
                """UPDATE work_reminder_runs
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
           FROM work_reminder_runs r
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
    return {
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
    max_items = b.get("max_items")
    check(type(max_items) is int and 3 <= max_items <= 10, "折叠上限须为 3 至 10")
    day_mode = b.get("day_mode", "daily")
    check(day_mode in DAY_MODES, "生效日策略无效")
    skip = b.get("skip", [])
    check(isinstance(skip, list) and len(skip) <= 64, "停发日期列表过长")
    clean_skip = []
    for d in skip:
        check(isinstance(d, str) and bool(DATE_RE.fullmatch(d)), "停发日期格式须为 YYYY-MM-DD")
        check(datetime.strptime(d, "%Y-%m-%d").date().isoformat() == d, "停发日期无效")
        if d not in clean_skip:
            clean_skip.append(d)

    raw_slots = b.get("slots")
    check(isinstance(raw_slots, dict) and set(raw_slots) == set(SLOTS), "三段配置不完整")
    clean_slots = {}
    for slot in SLOTS:
        sc = raw_slots[slot]
        check(isinstance(sc, dict), f"{slot} 时段格式错误")
        check(type(sc.get("enabled")) is bool, f"{slot} 开关格式错误")
        check(type(sc.get("skip_zero")) is bool, f"{slot} 零单静音格式错误")
        t = sc.get("time")
        check(isinstance(t, str) and bool(TIME_RE.fullmatch(t)), f"{slot} 时间须为 00:00~23:59")
        clean_slots[slot] = {"enabled": sc["enabled"], "time": t, "skip_zero": sc["skip_zero"]}

    target_group = b.get("target_group")
    check(isinstance(target_group, str) and target_group.strip(), "请选择或填写目标群全名")
    target_group = target_group.strip()
    check(target_group != TARGETS[3] and target_group != p.center.group(db), "内部通知群不可作为工作提醒目标群")
    suppliers = {r["group"] for r in p.parallel.profiles(db).values() if r.get("formal")}
    check(target_group not in suppliers, "正式进货群不可同时绑定工作提醒")

    new_cfg = dict(old)
    new_cfg.update(
        enabled=b["enabled"],
        target_group=target_group,
        scope=scope,
        max_items=max_items,
        day_mode=day_mode,
        skip=clean_skip,
        slots=clean_slots,
        revision=old["revision"] + 1,
    )

    if target_group in ROOMS:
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

    if op == "reminderSave":
        with p.store(path) as db:
            old, new_cfg = _validate_save(db, b)
            target_changed = old.get("target_group") != new_cfg["target_group"]
            if target_changed:
                check(
                    not db.execute(
                        """SELECT 1 FROM jobs WHERE state IN ('reserved','submitted')
                           AND json_type(data,'$.work_reminder') IS NOT NULL"""
                    ).fetchone(),
                    "有工作提醒正在发送，请稍后切换目标群",
                )
                db.execute(
                    """UPDATE jobs SET state='cancelled', updated=?, reason='工作提醒目标群已变更'
                       WHERE state='queued' AND json_type(data,'$.work_reminder') IS NOT NULL""",
                    (p.clock(),),
                )
            p.put(db, "reminder37", new_cfg)
            p.put(db, "directory25", p.discovery.catalog(db))
            p.duty.tick(db)
            p.log(db, "reminder37", "reminderSave", actor)
            return {"ok": True, "workReminder": snapshot(db)}

    if op == "reminderPreview":
        slot = b.get("slot", "evening")
        check(slot in SLOTS, "请选择有效时段")
        with p.store(path) as db:
            cfg = settings(db)
            scope = b.get("scope", cfg["scope"])
            check(scope in SCOPES, "筛选口径无效")
            max_items = b.get("max_items", cfg["max_items"])
            check(type(max_items) is int and 3 <= max_items <= 10, "折叠上限须为 3 至 10")
            biz_date = b.get("date") or datetime.fromtimestamp(p.clock(), TZ).date().isoformat()
            check(isinstance(biz_date, str) and bool(DATE_RE.fullmatch(biz_date)), "业务日期无效")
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
        summary = fetch_fn(biz_date, scope, 20)
        count = pending_count(slot, summary)
        payload = build_payload(slot, biz_date, summary, preview_dest, max_items, is_test=False)
        text = render(make_task(payload, preview_dest["room"], "0000"))
        return {
            "ok": True,
            "slot": slot,
            "bizDate": biz_date,
            "scope": scope,
            "itemCount": count,
            "wouldSkipZero": count == 0 and skip_zero,
            "text": text,
            "counts": summary["counts"],
        }

    if op == "reminderTest":
        slot = b.get("slot", "evening")
        check(slot in SLOTS, "请选择有效时段")
        with p.store(path) as db:
            cfg = settings(db)
            check(type(b.get("revision")) is int and b["revision"] == cfg["revision"], "工作提醒配置已变更，请刷新")
            check(not p.cfg(db, "paused", False), "队列暂停中，请先恢复队列后再试发")
            check(not p.center.session(db), "当前正在联调，请稍后试发")
            if cfg.get("formal"):
                check(b.get("confirmFormal") is True, "向正式群试发需要二次确认")
            dest = resolve_destination(db, cfg)
            biz_date = b.get("date") or datetime.fromtimestamp(p.clock(), TZ).date().isoformat()
            check(isinstance(biz_date, str) and bool(DATE_RE.fullmatch(biz_date)), "业务日期无效")
            scope = cfg["scope"]
            max_items = cfg["max_items"]
            target_group = cfg["target_group"]

        now = p.clock()
        run_id = test_run_id(biz_date, slot, target_group)
        try:
            summary = fetch_fn(biz_date, scope, 20)
        except Exception as exc:
            err_msg = str(exc) if isinstance(exc, ValueError) else f"ERP拉取异常({type(exc).__name__})"
            with p.store(path) as db:
                db.execute(
                    """INSERT INTO work_reminder_runs(
                        id, biz_date, slot, is_test, target_group, scope, status,
                        item_count, attempts, next_retry_at, scheduled_at,
                        job_id, payload, preview_text, error, created_at, updated_at
                    ) VALUES(?,?,?,1,?,?,'erp_failed',0,1,0,?,NULL,'','',?,?,?)""",
                    (run_id, biz_date, slot, target_group, scope, now, err_msg[:80], now, now),
                )
            raise ValueError(err_msg[:80]) from None

        count = pending_count(slot, summary)
        payload = build_payload(slot, biz_date, summary, dest, max_items, is_test=True)
        preview_text = render(make_task(payload, dest["room"], "0000"))

        with p.store(path) as db:
            cur_cfg = settings(db)
            check(cur_cfg["revision"] == b["revision"], "工作提醒配置已变更，请重试")
            db.execute(
                """INSERT INTO work_reminder_runs(
                    id, biz_date, slot, is_test, target_group, scope, status,
                    item_count, attempts, next_retry_at, scheduled_at,
                    job_id, payload, preview_text, error, created_at, updated_at
                ) VALUES(?,?,?,1,?,?,'pending_enqueue',?,1,0,?,NULL,?,?,'',?,?)""",
                (run_id, biz_date, slot, target_group, scope, count, now, p.enc(payload), preview_text, now, now),
            )
            p.log(db, run_id, "reminderTest", actor)
            job_id = deliver_pending(db, now)
            return {
                "ok": True,
                "runId": run_id,
                "jobId": job_id or "",
                "queued": bool(job_id),
                "text": preview_text,
                "workReminder": snapshot(db),
            }

    raise ValueError("不支持的工作提醒操作")
