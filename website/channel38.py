"""Unified channel inbound gateway for WeCom desktop admin @-mentions.

Security invariants:
- Channel is hardcoded to "wecom_desktop".
- Policy is hardcoded to "external_admin" and ONLY triggered after the server
  authoritatively verifies the sender against the global staff/admin list.
- External/non-staff input can NEVER specify policy or reach /api/channel/inbound.
- Policy denials (HTTP 200 + denied=True) send back `reply` verbatim (sanitized)
  and NEVER retry with another policy.
- All HTTP calls to Polaris Brain run strictly outside SQLite write locks.
- Timeouts / 401 / 503 / network errors degrade gracefully in server logs and
  NEVER send stack traces or sensitive details into any WeCom group.
- Outbound replies enqueue behind high-priority purchase notices and never touch
  UV reminder ("工作群") or purchase ("进货群") groups.
"""

import hashlib
import json
import logging
import os
import re
import secrets
import threading
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen

import purchase as p
from contract22 import MAX_ROOM, ROOMS, TARGETS, check, render

LOGGER = logging.getLogger("polaris.channel38")

CHANNEL_NAME = "wecom_desktop"
POLICY_NAME = "external_admin"
DEFAULT_GATEWAY_URL = "http://127.0.0.1:8080/api/channel/inbound"
GATEWAY_TIMEOUT = 20
MAX_CONTENT_LEN = 2000
MAX_RAW_TEXT_LEN = 2200
MAX_REPLY_LEN = 500
MAX_REPLY_LINES = 12
SINGLE_LINE_WRAP = 28
MULTI_LINE_WRAP = 32
DEDUPE_WINDOW_SEC = 60
JOB_TTL_SEC = 600
MAX_BOT_NAMES = 8
MAX_BOT_NAME_LEN = 24
QUOTE_MARKERS = ("「", "」", "“", "”", '"', "引用", "转发", "回复@", ">")

DEFAULT_BOT_NAMES = ["北极星", "北极星AI"]

DEFAULT_CONFIG = {
    "enabled": True,
    "rooms": [1],  # Default pilot: only 北极星测试群 (room 1)
    "bot_names": list(DEFAULT_BOT_NAMES),
    "revision": 0,
}

_wake_event = threading.Event()
_worker_lock = threading.Lock()
_worker_started = False


def init(db):
    db.execute(
        """CREATE TABLE IF NOT EXISTS channel_inbound_runs(
            id TEXT PRIMARY KEY,
            room INTEGER NOT NULL,
            group_name TEXT NOT NULL,
            formal INTEGER NOT NULL DEFAULT 0,
            room_revision INTEGER NOT NULL DEFAULT 0,
            chat_id TEXT NOT NULL,
            sender_id TEXT NOT NULL,
            sender_name TEXT NOT NULL,
            content TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            channel TEXT NOT NULL,
            policy TEXT NOT NULL,
            status TEXT NOT NULL,
            denied INTEGER NOT NULL DEFAULT 0,
            reason TEXT NOT NULL DEFAULT '',
            elapsed_ms INTEGER NOT NULL DEFAULT 0,
            reply_text TEXT NOT NULL DEFAULT '',
            job_id TEXT UNIQUE,
            error TEXT NOT NULL DEFAULT '',
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL
        )"""
    )
    db.execute(
        "CREATE INDEX IF NOT EXISTS channel_inbound_runs_recent ON channel_inbound_runs(created_at DESC)"
    )
    db.execute(
        "CREATE INDEX IF NOT EXISTS channel_inbound_runs_status ON channel_inbound_runs(status, created_at)"
    )
    db.execute(
        "CREATE INDEX IF NOT EXISTS channel_inbound_runs_dedupe ON channel_inbound_runs(room, sender_id, content_hash, created_at DESC)"
    )


def _clone_default():
    return json.loads(json.dumps(DEFAULT_CONFIG, ensure_ascii=False))


def settings(db):
    raw = p.cfg(db, "channel38")
    if not isinstance(raw, dict):
        return _clone_default()
    merged = _clone_default()
    if isinstance(raw.get("enabled"), bool):
        merged["enabled"] = raw["enabled"]
    if isinstance(raw.get("rooms"), list):
        merged["rooms"] = [r for r in raw["rooms"] if type(r) is int and (1 <= r <= 3 or 5 <= r <= MAX_ROOM)]
    if isinstance(raw.get("bot_names"), list):
        names = [n.strip() for n in raw["bot_names"] if isinstance(n, str) and n.strip()]
        if names:
            merged["bot_names"] = names[:MAX_BOT_NAMES]
    if type(raw.get("revision")) is int and raw["revision"] >= 0:
        merged["revision"] = raw["revision"]
    return merged


def resolve_gateway_url(env=None):
    source = os.environ if env is None else env
    direct = (source.get("POLARIS_CHANNEL_INBOUND_URL") or "").strip()
    if direct:
        return direct
    base = (source.get("POLARIS_ERP_BASE_URL") or "").strip()
    if base:
        return base.rstrip("/") + "/api/channel/inbound"
    uv_url = (source.get("POLARIS_ERP_UV_SUMMARY_URL") or "").strip()
    if uv_url:
        parts = urlsplit(uv_url)
        if parts.scheme in ("http", "https") and parts.netloc:
            return urlunsplit((parts.scheme, parts.netloc, "/api/channel/inbound", "", ""))
    return DEFAULT_GATEWAY_URL


def resolve_token(env=None):
    source = os.environ if env is None else env
    return (
        (source.get("POLARIS_ERP_READ_TOKEN") or "").strip()
        or (source.get("SJAGENT_AGENT_READ_TOKEN") or "").strip()
    )


def env_status(env=None):
    source = os.environ if env is None else env
    url = resolve_gateway_url(source)
    parts = urlsplit(url)
    url_ok = parts.scheme in ("http", "https") and bool(parts.netloc)
    token_ok = bool(resolve_token(source))
    return {
        "urlConfigured": url_ok,
        "tokenConfigured": token_ok,
        "ready": url_ok and token_ok,
    }


def resolve_destination(db, room, group=None, revision=None, *, require_enabled=True):
    """Validate target room against channel38 allowlist and directory safety rules.

    Only enabled test rooms (1..3, role != 只读) and explicitly enabled verified
    客户群 (5..MAX_ROOM) are permitted. Room 4 (内部通知中心), 进货群, 工作群 (UV),
    内部群, and 忽略 are strictly excluded.
    """
    cfg = settings(db)
    if require_enabled and not cfg["enabled"]:
        return None
    if type(room) is not int or room not in cfg["rooms"]:
        return None
    if 1 <= room <= 3:
        r = p.rooms(db)[room - 1]
        if not r["enabled"] or r["role"] == "只读":
            return None
        expected_name = ROOMS[room - 1]
        if group is not None and group != expected_name:
            return None
        if revision is not None and revision != 0:
            return None
        return {"room": room, "group": expected_name, "formal": False, "revision": 0}
    if 4 < room <= MAX_ROOM:
        row = p.discovery.catalog(db).get(str(room))
        if not p.discovery.allowed(row):
            return None
        if group is not None and group != row["name"]:
            return None
        if revision is not None and revision != row["revision"]:
            return None
        return {"room": room, "group": row["name"], "formal": True, "revision": row["revision"]}
    return None


def active_rooms(db):
    cfg = settings(db)
    if not cfg["enabled"]:
        return []
    out = []
    for room in cfg["rooms"]:
        if resolve_destination(db, room, require_enabled=False):
            out.append(room)
    return out


def policy(db):
    cfg = settings(db)
    return {
        "enabled": bool(cfg["enabled"]),
        "rooms": active_rooms(db),
        "botNames": list(cfg["bot_names"]),
        "revision": cfg["revision"],
    }


def extract_mention_content(text, bot_names=None):
    """Strip an explicit @<bot_name> mention and return cleaned content (<=2000 chars).

    Returns (matched: bool, content: str).
    Rejects quoted/forwarded messages and mentions targeting other users.
    """
    if not isinstance(text, str):
        return False, ""
    raw = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        return False, ""
    if any(marker in raw for marker in QUOTE_MARKERS):
        return False, ""
    names = [n.strip() for n in (bot_names or DEFAULT_BOT_NAMES) if isinstance(n, str) and n.strip()]
    if not names:
        names = list(DEFAULT_BOT_NAMES)
    names.sort(key=len, reverse=True)
    alias_group = "|".join(re.escape(n) for n in names)

    matched = False
    remainder = raw
    for bot in names:
        bot_pat = rf"{re.escape(bot)}(?:\s*[（(]\s*(?:{alias_group})\s*[)）])?"
        # 1) Leading @bot (with optional WeCom autocomplete suffix like @北极星AI(北极星AI))
        #    followed by separator (including WeCom U+2005 four-per-em space) or end.
        m = re.match(rf"^[@＠]\s*{bot_pat}(?:[\u2005\u2006\u00a0\s,，。!！?？:：、]+|$)", remainder, re.IGNORECASE)
        if m:
            matched = True
            remainder = remainder[m.end() :]
            break
        # Leading @bot directly attached without space (e.g. OCR dropped U+2005)
        m_gap = re.match(rf"^[@＠]{bot_pat}(?=\S)", remainder, re.IGNORECASE)
        if m_gap:
            matched = True
            remainder = remainder[m_gap.end() :]
            break
        # 2) Inline @bot separated by boundary punctuation/whitespace
        m_inline = re.search(
            rf"(?:(?<=^)|(?<=[\s,，。!！?？:：、]))[@＠]\s*{bot_pat}(?=$|[\u2005\u2006\u00a0\s,，。!！?？:：、])",
            remainder,
            re.IGNORECASE,
        )
        if m_inline:
            matched = True
            remainder = (remainder[: m_inline.start()] + " " + remainder[m_inline.end() :]).strip()
            break

    if not matched:
        return False, ""

    # Clean control chars and normalize whitespace while preserving line structure.
    cleaned_chars = []
    for ch in remainder:
        if ch == "\n":
            cleaned_chars.append("\n")
        elif ch in ("\t", "\u2005", "\u2006", "\u00a0"):
            cleaned_chars.append(" ")
        elif ch.isprintable():
            cleaned_chars.append(ch)
    cleaned = "".join(cleaned_chars)
    lines = [re.sub(r" {2,}", " ", ln).strip() for ln in cleaned.split("\n")]
    lines = [ln for ln in lines if ln]
    cleaned = "\n".join(lines).lstrip(",，:：、 \t").strip()
    if not cleaned:
        return True, ""
    if len(cleaned) > MAX_CONTENT_LEN:
        cleaned = cleaned[:MAX_CONTENT_LEN].strip()
    return True, cleaned


def _wrap_line(line, limit):
    if len(line) <= limit:
        return [line]
    out = []
    rest = line
    breaks = (" ", "，", "。", "、", "；", "：", "·", "|", "/", ",", ";")
    while len(rest) > limit:
        cut = -1
        low = max(1, limit // 2)
        for idx in range(limit, low - 1, -1):
            ch = rest[idx - 1]
            if ch in breaks:
                cut = idx
                break
        if cut <= 0:
            cut = limit
        chunk = rest[:cut].strip()
        if chunk:
            out.append(chunk)
        rest = rest[cut:].strip()
    if rest:
        out.append(rest)
    return out


def format_reply(raw_reply):
    """Sanitize and wrap gateway reply text to fit WeCom & contract22 constraints.

    Guarantees:
    - No @ or ＠ (prevents mention loops / @所有人)
    - No CR or non-printable control characters
    - 1..12 non-empty lines; single-line <= 28 chars, multi-line <= 32 chars/line
    - Total length <= 500 chars
    """
    if not isinstance(raw_reply, str):
        return ""
    text = raw_reply.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("@", " ").replace("＠", " ")
    safe_chars = []
    for ch in text:
        if ch == "\n":
            safe_chars.append("\n")
        elif ch in ("\t", "\u2005", "\u2006", "\u00a0"):
            safe_chars.append(" ")
        elif ch.isprintable():
            safe_chars.append(ch)
    raw_lines = [re.sub(r" {2,}", " ", ln).strip() for ln in "".join(safe_chars).split("\n")]
    raw_lines = [ln for ln in raw_lines if ln]
    if not raw_lines:
        return ""

    if len(raw_lines) == 1 and len(raw_lines[0]) <= SINGLE_LINE_WRAP:
        return raw_lines[0]

    wrap_limit = SINGLE_LINE_WRAP if len(raw_lines) == 1 else MULTI_LINE_WRAP
    wrapped = []
    for ln in raw_lines:
        wrapped.extend(_wrap_line(ln, wrap_limit))
    wrapped = [ln for ln in wrapped if ln]
    if not wrapped:
        return ""

    if len(wrapped) > MAX_REPLY_LINES:
        wrapped = wrapped[: MAX_REPLY_LINES - 1] + ["……内容较长，其余请看北极星网站"]

    msg = "\n".join(wrapped)
    if len(msg) > MAX_REPLY_LEN:
        trimmed = []
        total = 0
        tail = "……内容较长，其余请看北极星网站"
        budget = MAX_REPLY_LEN - len(tail) - 1
        for ln in wrapped:
            cost = len(ln) + (1 if trimmed else 0)
            if total + cost > budget:
                break
            trimmed.append(ln)
            total += cost
        trimmed.append(tail)
        msg = "\n".join(trimmed[:MAX_REPLY_LINES])
    return msg


def call_gateway(chat_id, sender_id, sender_name, content, *, env=None, timeout=GATEWAY_TIMEOUT):
    """Call POST /api/channel/inbound with hardcoded channel & external_admin policy."""
    source = os.environ if env is None else env
    url = resolve_gateway_url(source)
    parts = urlsplit(url)
    check(parts.scheme in ("http", "https") and bool(parts.netloc), "北极星通道地址格式无效")
    token = resolve_token(source)
    if not token:
        raise ValueError("未配置北极星通道只读鉴权密钥")

    payload = {
        "channel": CHANNEL_NAME,
        "policy": POLICY_NAME,
        "chat_id": str(chat_id or "").strip(),
        "sender_id": str(sender_id or "").strip(),
        "sender_name": str(sender_name or "").strip(),
        "content": str(content or "").strip()[:MAX_CONTENT_LEN],
    }
    for key, value in payload.items():
        if not value:
            raise ValueError(f"通道请求字段 {key} 为空")

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
            "X-SJ-Agent-Token": token,
            "User-Agent": "polaris-agent-channel38",
        },
        method="POST",
    )
    try:
        with urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            if status != 200:
                raise ValueError(f"北极星通道返回异常状态 {status}")
            raw = resp.read(65536)
    except HTTPError as exc:
        if exc.code in (401, 403):
            raise ValueError(f"北极星通道鉴权失败({exc.code})") from None
        if exc.code == 503:
            raise ValueError("北极星通道服务暂不可用(503)") from None
        raise ValueError(f"北极星通道返回 HTTP {exc.code}") from None
    except URLError as exc:
        reason = getattr(exc, "reason", None)
        if isinstance(reason, TimeoutError) or "timed out" in str(reason).lower():
            raise ValueError("北极星通道请求超时") from None
        raise ValueError("北极星通道网络不可达") from None
    except TimeoutError:
        raise ValueError("北极星通道请求超时") from None
    except OSError:
        raise ValueError("北极星通道连接异常") from None

    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ValueError("北极星通道返回内容不是有效 JSON") from None

    if not isinstance(data, dict) or data.get("ok") is not True:
        raise ValueError("北极星通道返回 ok 非真")

    reply = data.get("reply")
    if not isinstance(reply, str) or not reply.strip():
        raise ValueError("北极星通道返回回复为空")

    raw_elapsed = data.get("elapsed_ms", 0)
    try:
        elapsed_ms = max(0, int(raw_elapsed))
    except (TypeError, ValueError):
        elapsed_ms = 0

    return {
        "ok": True,
        "reply": reply,
        "channel": str(data.get("channel") or CHANNEL_NAME),
        "policy": str(data.get("policy") or POLICY_NAME),
        "denied": bool(data.get("denied")),
        "reason": str(data.get("reason") or "")[:120],
        "elapsed_ms": elapsed_ms,
    }


def make_task(dest, token, reply_text, denied, ref):
    payload = {
        "group": dest["group"],
        "formal": bool(dest["formal"]),
        "revision": int(dest["revision"]),
        "token": token,
        "reply": reply_text,
        "denied": bool(denied),
    }
    task = {
        "kind": "大脑回复",
        "origin": "大脑问答",
        "room": dest["room"],
        "vendor": 0,
        "items": [],
        "ref": str(ref),
        "priority": 8,
        "format": "大脑回复",
        "channel_reply": payload,
    }
    task["text"] = render(task)
    return task


def receive(db, b):
    """Authoritatively validate and enqueue an inbound @-mention from desktop B.

    NEVER accepts policy or channel from caller. Policy is strictly assigned by
    the server only after verifying the sender is in the global staff/admin list.
    """
    now = p.clock()
    if p.cfg(db, "paused", False) or p.center.session(db):
        return {"ok": True, "accepted": False, "reason": "paused"}

    cfg = settings(db)
    if not cfg["enabled"]:
        return {"ok": True, "accepted": False, "reason": "disabled"}

    room = b.get("room")
    group = b.get("group")
    revision = b.get("revision")
    token = b.get("token")
    sender = b.get("sender")
    text = b.get("text")
    at = b.get("at")

    check(type(room) is int and (1 <= room <= 3 or 5 <= room <= MAX_ROOM))
    check(type(group) is str and 0 < len(group) <= 64)
    check(type(revision) is int and revision >= 0)
    check(type(token) is str and bool(re.fullmatch(r"[a-f0-9]{32}", token)))
    check(type(sender) is str and len(sender) <= 80)
    check(type(text) is str and 0 < len(text) <= MAX_RAW_TEXT_LEN)
    check(type(at) is int and now - 300 <= at <= now + 30)

    dest = resolve_destination(db, room, group, revision, require_enabled=True)
    if not dest:
        return {"ok": True, "accepted": False, "reason": "room_disabled"}

    clean_sender = unicodedata.normalize("NFKC", sender).strip()
    if not clean_sender or clean_sender == "本机人工":
        return {"ok": True, "accepted": False, "reason": "self_message"}

    sender_key = p.insights.name_key(clean_sender)
    base_sender = re.sub(r"\s*[（(][^()（）]{1,24}[)）]\s*$", "", clean_sender).strip()
    bot_keys = {p.insights.name_key(n) for n in cfg["bot_names"]}
    if sender_key in bot_keys or (base_sender and p.insights.name_key(base_sender) in bot_keys):
        return {"ok": True, "accepted": False, "reason": "self_message"}

    # Iron-wall authorization: ONLY global staff/admins may trigger external_admin.
    staff_keys = {p.insights.name_key(n) for n in p.insights.staff(db)}
    if not sender_key or sender_key not in staff_keys:
        p.log(db, token, "channel38-deny-non-staff", 0)
        return {"ok": True, "accepted": False, "reason": "not_staff"}

    matched, content = extract_mention_content(text, cfg["bot_names"])
    if not matched:
        return {"ok": True, "accepted": False, "reason": "not_mention"}
    if not content:
        return {"ok": True, "accepted": False, "reason": "empty_content"}

    # Idempotency by exact message token
    if db.execute("SELECT 1 FROM channel_inbound_runs WHERE id=?", (token,)).fetchone():
        return {"ok": True, "accepted": False, "duplicate": True, "reason": "duplicate_token"}

    sender_id = f"staff:{sender_key}"
    chat_id = f"wecom:room:{dest['room']}:{dest['group']}"
    content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()[:24]

    # Short-window dedupe against OCR-jitter duplicate tokens for the same query
    dup = db.execute(
        """SELECT id FROM channel_inbound_runs
           WHERE room=? AND sender_id=? AND content_hash=? AND created_at>=?
             AND status NOT IN ('gateway_failed','expired','cancelled')
           LIMIT 1""",
        (dest["room"], sender_id, content_hash, now - DEDUPE_WINDOW_SEC),
    ).fetchone()
    if dup:
        return {"ok": True, "accepted": False, "duplicate": True, "reason": "duplicate_recent"}

    db.execute(
        """INSERT INTO channel_inbound_runs(
            id, room, group_name, formal, room_revision, chat_id,
            sender_id, sender_name, content, content_hash,
            channel, policy, status, denied, reason, elapsed_ms,
            reply_text, job_id, error, created_at, updated_at
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,'pending_call',0,'',0,'',NULL,'',?,?)""",
        (
            token,
            dest["room"],
            dest["group"],
            int(dest["formal"]),
            dest["revision"],
            chat_id,
            sender_id,
            clean_sender,
            content,
            content_hash,
            CHANNEL_NAME,
            POLICY_NAME,
            now,
            now,
        ),
    )
    p.log(db, token, "channel38-accept", 0)
    return {"ok": True, "accepted": True, "id": token}


def _can_deliver(db, now):
    device = p.cfg(db, "device", {})
    if not device.get("channel38"):
        return False
    if now - device.get("at", 0) > 22:
        return False
    if p.cfg(db, "paused", False) or p.center.session(db):
        return False
    return True


def deliver_pending(db, now):
    """Promote pending_enqueue channel replies into `jobs` when B supports channel38.

    Priority is 8 and poll SQL orders report33/work_reminder/channel_reply strictly
    behind purchase/internal/duty jobs so purchase notices are NEVER blocked.
    """
    for row in db.execute(
        "SELECT id, created_at FROM channel_inbound_runs WHERE status='pending_enqueue'"
    ).fetchall():
        if now >= row["created_at"] + JOB_TTL_SEC:
            db.execute(
                "UPDATE channel_inbound_runs SET status='expired', error='超时未入队', updated_at=? WHERE id=?",
                (now, row["id"]),
            )

    if not _can_deliver(db, now):
        return None

    pending = db.execute(
        """SELECT * FROM channel_inbound_runs
           WHERE status='pending_enqueue' AND job_id IS NULL
           ORDER BY created_at ASC, rowid ASC LIMIT 1"""
    ).fetchone()
    if not pending:
        return None

    dest = resolve_destination(
        db,
        pending["room"],
        pending["group_name"],
        pending["room_revision"],
        require_enabled=True,
    )
    if not dest:
        db.execute(
            "UPDATE channel_inbound_runs SET status='cancelled', error='目标群已关闭或状态变更', updated_at=? WHERE id=?",
            (now, pending["id"]),
        )
        return None

    try:
        seq = p.cfg(db, "seq", 2200) + 1
        check(seq <= 9999, "通知编号已用尽")
        task = make_task(dest, pending["id"], pending["reply_text"], bool(pending["denied"]), seq)
    except ValueError as exc:
        db.execute(
            "UPDATE channel_inbound_runs SET status='failed', error=?, updated_at=? WHERE id=?",
            (str(exc)[:80], now, pending["id"]),
        )
        return None

    key = secrets.token_hex(16)
    batch = secrets.token_hex(8)
    until = now + JOB_TTL_SEC
    full_task = dict(task, id=key, config=p.cfg(db, "revision", 1))
    db.execute(
        """INSERT INTO jobs(id,batch,ord,rev,state,created,until,updated,data,actor)
           VALUES(?,?,?,1,'queued',?,?,?,?,0)""",
        (key, batch, "ch:" + pending["id"][:16], now, until, now, p.enc(full_task)),
    )
    p.put(db, "seq", seq)
    p.log(db, key, "queued", 0)
    db.execute(
        "UPDATE channel_inbound_runs SET status='queued', job_id=?, updated_at=? WHERE id=?",
        (key, now, pending["id"]),
    )
    return key


def tick(path, now=None, caller=None):
    """Process pending channel inbound calls strictly outside SQLite write locks."""
    if now is None:
        now = p.clock()
    call_fn = caller or call_gateway

    claimed = []
    with p.store(path) as db:
        # Recover abandoned 'calling' rows older than 60s (process restart during HTTP).
        db.execute(
            """UPDATE channel_inbound_runs
               SET status='gateway_failed', error='上次调用中断', updated_at=?
               WHERE status='calling' AND updated_at<=?""",
            (now, now - 60),
        )
        rows = db.execute(
            """SELECT id, chat_id, sender_id, sender_name, content
               FROM channel_inbound_runs
               WHERE status='pending_call'
               ORDER BY created_at ASC, rowid ASC LIMIT 4"""
        ).fetchall()
        for r in rows:
            cur = db.execute(
                "UPDATE channel_inbound_runs SET status='calling', updated_at=? WHERE id=? AND status='pending_call'",
                (now, r["id"]),
            )
            if cur.rowcount == 1:
                claimed.append(dict(r))
        if not claimed:
            deliver_pending(db, now)

    if not claimed:
        return

    outcomes = []
    for item in claimed:
        try:
            resp = call_fn(
                item["chat_id"],
                item["sender_id"],
                item["sender_name"],
                item["content"],
            )
            formatted = format_reply(resp["reply"])
            if not formatted:
                outcomes.append((item["id"], None, "北极星返回内容清洗后为空"))
            else:
                outcomes.append((item["id"], dict(resp, formatted=formatted), ""))
        except Exception as exc:
            # Log concise error server-side; NEVER leak stack trace to group!
            msg = str(exc) if isinstance(exc, ValueError) else f"北极星通道异常({type(exc).__name__})"
            LOGGER.warning("channel38 gateway failed id=%s err=%s", item["id"][:12], msg[:80])
            outcomes.append((item["id"], None, msg[:80]))

    done_now = p.clock() if now is None else now
    with p.store(path) as db:
        for run_id, resp, err in outcomes:
            if err or resp is None:
                db.execute(
                    """UPDATE channel_inbound_runs
                       SET status='gateway_failed', error=?, updated_at=?
                       WHERE id=?""",
                    (err, done_now, run_id),
                )
                p.log(db, run_id, "channel38-failed", 0)
                continue
            db.execute(
                """UPDATE channel_inbound_runs
                   SET status='pending_enqueue', denied=?, reason=?, elapsed_ms=?,
                       reply_text=?, error='', updated_at=?
                   WHERE id=?""",
                (
                    int(bool(resp.get("denied"))),
                    str(resp.get("reason") or "")[:120],
                    int(resp.get("elapsed_ms") or 0),
                    resp["formatted"],
                    done_now,
                    run_id,
                ),
            )
        while deliver_pending(db, done_now):
            pass


def verify(db, row, task):
    entry = db.execute("SELECT * FROM channel_inbound_runs WHERE job_id=?", (row["id"],)).fetchone()
    check(entry is not None, "北极星问答记录不存在")
    cr = task["channel_reply"]
    dest = resolve_destination(
        db,
        task["room"],
        cr["group"],
        cr["revision"],
        require_enabled=True,
    )
    check(dest is not None, "北极星问答目标群已关闭或状态变更")
    check(
        cr["token"] == entry["id"]
        and cr["reply"] == entry["reply_text"]
        and bool(cr["denied"]) == bool(entry["denied"])
        and task["text"] == render(task),
        "北极星问答内容校验失败",
    )


def on_job_transition(db, row, state, reason=""):
    task = json.loads(row["data"])
    if "channel_reply" not in task:
        return
    entry = db.execute("SELECT id FROM channel_inbound_runs WHERE job_id=?", (row["id"],)).fetchone()
    if not entry:
        return
    db.execute(
        "UPDATE channel_inbound_runs SET status=?, error=?, updated_at=? WHERE id=?",
        (state, reason[:80] if reason else "", p.clock(), entry["id"]),
    )


def is_recent_bot_reply(db, room, text, now):
    """Check if an outbound bubble in a group matches a recent channel38 bot reply."""
    if not text:
        return False
    row = db.execute(
        """SELECT 1 FROM channel_inbound_runs
           WHERE room=? AND reply_text=? AND updated_at>=?
             AND status IN ('queued','reserved','submitted','confirmed','verified')
           LIMIT 1""",
        (room, text, now - 900),
    ).fetchone()
    return row is not None


def configure(db, b, actor):
    old = settings(db)
    check(type(b.get("revision")) is int and b["revision"] == old["revision"], "北极星问答配置已变更，请刷新")
    check(type(b.get("enabled")) is bool, "总开关格式错误")
    raw_rooms = b.get("rooms", [])
    check(isinstance(raw_rooms, list) and len(raw_rooms) <= 200, "允许群列表格式错误")
    clean_rooms = []
    for r in raw_rooms:
        check(type(r) is int and (1 <= r <= 3 or 5 <= r <= MAX_ROOM), "存在不支持的群编号")
        if r > 4:
            row = p.discovery.catalog(db).get(str(r))
            check(p.discovery.allowed(row), "仅支持勾选测试群或已核实的客户群")
        if r not in clean_rooms:
            clean_rooms.append(r)

    raw_bots = b.get("bot_names", old["bot_names"])
    check(isinstance(raw_bots, list) and 1 <= len(raw_bots) <= MAX_BOT_NAMES, "机器人触发昵称需 1 至 8 个")
    clean_bots = []
    for name in raw_bots:
        check(
            isinstance(name, str)
            and 1 <= len(name.strip()) <= MAX_BOT_NAME_LEN
            and name.strip().isprintable()
            and "@" not in name
            and "＠" not in name,
            "机器人昵称格式无效",
        )
        n = name.strip()
        if n not in clean_bots:
            clean_bots.append(n)

    new_cfg = {
        "enabled": b["enabled"],
        "rooms": sorted(clean_rooms),
        "bot_names": clean_bots,
        "revision": old["revision"] + 1,
    }
    p.put(db, "channel38", new_cfg)
    p.log(db, "channel38", "channelSave", actor)
    return {"ok": True, "channel38": snapshot(db)}


def snapshot(db):
    cfg = settings(db)
    runs = []
    for r in db.execute(
        """SELECT r.id, r.room, r.group_name, r.sender_name, r.content, r.status,
                  r.denied, r.reason, r.elapsed_ms, r.reply_text, r.job_id, r.error,
                  r.created_at, r.updated_at, j.state AS job_state, j.reason AS job_reason
           FROM channel_inbound_runs r
           LEFT JOIN jobs j ON j.id = r.job_id
           ORDER BY r.created_at DESC, r.rowid DESC LIMIT 20"""
    ).fetchall():
        runs.append(
            {
                "id": r["id"],
                "room": r["room"],
                "group": r["group_name"],
                "sender": r["sender_name"],
                "content": r["content"][:120],
                "status": r["status"],
                "denied": bool(r["denied"]),
                "reason": r["reason"] or "",
                "elapsedMs": r["elapsed_ms"],
                "replyText": r["reply_text"] or "",
                "jobId": r["job_id"] or "",
                "jobState": r["job_state"] or "",
                "jobReason": r["job_reason"] or "",
                "error": r["error"] or "",
                "createdAt": r["created_at"],
                "updatedAt": r["updated_at"],
            }
        )
    return {
        "config": cfg,
        "activeRooms": active_rooms(db),
        "env": env_status(),
        "runs": runs,
    }


def notify_worker():
    _wake_event.set()


def start(path):
    global _worker_started
    with _worker_lock:
        if _worker_started:
            return
        _worker_started = True

    def work():
        while True:
            try:
                tick(path)
            except Exception as ex:
                LOGGER.warning("channel38 worker error: %s", type(ex).__name__)
            _wake_event.wait(5.0)
            _wake_event.clear()

    threading.Thread(target=work, name="polaris-channel38", daemon=True).start()
