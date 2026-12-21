"""Administrator-owned knowledge base. One isolated SQLite file, no ERP writes."""

import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import preview
from flask import g, jsonify, request

if not Path(__file__).with_name("knowledge21.py").is_file():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop/lab21"))
from knowledge21 import FAQ, HUMAN, TOPICS, classify, decision, package, seeds

ZONE = timezone(timedelta(hours=8))
ROUTES = {"manual", "erp", "model", "gap", "conflict", "expired", "excluded", "faq"}
MODEL_LOCK = threading.BoundedSemaphore(1)


def today():
    return datetime.now(ZONE).date()


def blob(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def now():
    return int(time.time())


@contextmanager
def db_open(file):
    conn = sqlite3.connect(file, timeout=3)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS documents (id TEXT PRIMARY KEY,body TEXT NOT NULL)"
            )
            for table in ("changes", "questions"):
                conn.execute(
                    f"CREATE TABLE IF NOT EXISTS {table} (id TEXT PRIMARY KEY,stamp INTEGER,body TEXT NOT NULL)"
                )
            conn.execute("CREATE TABLE IF NOT EXISTS meta (name TEXT PRIMARY KEY,value TEXT)")
            if not conn.execute("SELECT 1 FROM meta WHERE name='revision'").fetchone():
                conn.execute("INSERT INTO meta VALUES ('revision','1')")
                for card in seeds():
                    put(
                        conn,
                        card["id"],
                        {"live": card, "draft": None, "rev": card["revision"], "changed": now()},
                    )
            conn.execute("DELETE FROM questions WHERE stamp<?", (now() - 30 * 86400,))
            yield conn
    finally:
        conn.close()


def put(db, key, doc):
    db.execute("INSERT OR REPLACE INTO documents VALUES(?,?)", (key, blob(doc)))


def meta(db, name, default):
    r = db.execute("SELECT value FROM meta WHERE name=?", (name,)).fetchone()
    return json.loads(r[0]) if r else default


def putmeta(db, name, value):
    db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (name, blob(value)))


def books(db):
    docs = [json.loads(r[0]) for r in db.execute("SELECT body FROM documents ORDER BY id")]
    return docs, [x["live"] for x in docs if x["live"]]


def external(live):
    # Keep the approving user's identity and private provenance in the admin service.
    return [
        dict(
            c,
            reviewer="北极星测试" if c["reviewer"].startswith("测试样例") else "后台已审核",
            source="北极星知识库",
            title=TOPICS[c["topic"]],
        )
        for c in live
        if c["audience"] == "external" and c["starts"] <= today().isoformat() <= c["expires"]
    ]


def digest(cards):
    return hashlib.sha256(package(cards)).hexdigest()


def records(db, table, limit):
    return [
        json.loads(r[0])
        for r in db.execute(f"SELECT body FROM {table} ORDER BY rowid DESC LIMIT ?", (limit,))
    ]


def snapshot(db):
    docs, live = books(db)
    return {
        "version": "0.21.1",
        "revision": meta(db, "revision", 1),
        "documents": docs,
        "changes": records(db, "changes", 80),
        "events": records(db, "questions", 500),
        "device": meta(db, "device", {}),
        "digest": digest(external(live)),
        "now": now(),
        "topics": TOPICS,
        "editable": [k for k in TOPICS if k in FAQ],
    }


def clean_card(raw, key, rev, actor, publish=False):
    if not isinstance(raw, dict):
        raise TypeError("缺少知识卡")

    def word(k, n):
        s = raw.get(k, "")
        if not isinstance(s, str) or len(s) > n or not s.strip().isprintable():
            raise ValueError("文字超长或有换行，请分成多条")
        return s.strip()

    def phrases(k):
        values = raw.get(k, [])
        if (
            not isinstance(values, list)
            or len(values) > 30
            or any(not isinstance(s, str) or not s.isprintable() or len(s) > 80 for s in values)
        ):
            raise ValueError("每张卡至多三十个问法，每条不超过八十字")
        return list(dict.fromkeys(v.strip() for v in values if v.strip()))

    title = word("title", 70)
    groups = raw.get("groups")
    if (
        not title
        or not isinstance(groups, list)
        or not groups
        or len(groups) > 3
        or any(type(x) != int or x not in (1, 2, 3) for x in groups)
    ):
        raise ValueError("填写标题并选择测试群")
    scope = word("audience", 12)
    topic = word("topic", 16)
    if scope not in ("external", "internal") or topic not in TOPICS:
        raise ValueError("请选择类别和可见范围")
    if publish and scope != "external":
        raise ValueError("内部资料不能对外发布")
    item = {
        "id": key,
        "revision": rev,
        "title": title,
        "topic": topic,
        "aliases": phrases("aliases"),
        "exclude": phrases("exclude"),
        "answer": word("answer", 480),
        "source": word("source", 120),
        "sku": word("sku", 16).upper(),
        "audience": scope,
        "groups": sorted(set(groups)),
        "starts": word("starts", 10),
        "expires": word("expires", 10),
        "reviewer": f"管理员 #{actor}" if publish else "",
        "state": "published" if publish else "draft",
    }
    if publish:
        if date.fromisoformat(item["expires"]) < today():
            raise ValueError("复核日期已过")
        package([item])
    return item


def change(db, b, actor, require):
    if type(b.get("base")) is not int or b.get("base") != meta(db, "revision", 1):
        return jsonify(error="版本已变化，请刷新后重新核对"), 409
    op = b["op"]
    key = b.get("id", "")
    require(isinstance(key, str) and (key == "" or re.fullmatch("[a-z][a-z0-9_-]{2,40}", key)))
    if not key:
        require(op == "save")
        key = "faq-" + secrets.token_hex(8)
        doc = {"rev": 0, "live": None, "draft": None}
    else:
        r = db.execute("SELECT body FROM documents WHERE id=?", (key,)).fetchone()
        require(r, 404)
        doc = json.loads(r[0])
    prev = doc.get("live")
    draft = doc.get("draft")
    if op == "save":
        doc["draft"] = clean_card(b.get("card"), key, doc["rev"] + 1, actor)
    elif op == "publish":
        require(draft, 409)
        doc["rev"] += 1
        doc["live"] = clean_card(draft, key, doc["rev"], actor, True)
        doc["draft"] = None
    elif op == "withdraw":
        require(prev, 409)
        doc["draft"] = draft or dict(prev, state="draft", reviewer="", revision=doc["rev"] + 1)
        doc["live"] = None
    elif op == "discard":
        require(draft, 409)
        doc["draft"] = None
    elif op == "restore":
        row = db.execute(
            "SELECT body FROM changes WHERE id=?", (str(b.get("event", "")),)
        ).fetchone()
        require(row, 404)
        before = json.loads(row[0])
        require(before["key"] == key and before.get("card"), 409)
        doc["draft"] = clean_card(before["card"], key, doc["rev"] + 1, actor)
    else:
        raise ValueError("不支持此操作")
    doc["changed"] = now()
    put(db, key, doc)
    docs, live = books(db)
    if sum(bool(d.get("live") or d.get("draft")) for d in docs) > 600:
        raise ValueError("知识条目已达上限")
    package(live)
    rev = b["base"] + 1
    putmeta(db, "revision", rev)
    event = secrets.token_hex(10)
    log = {
        "event": event,
        "key": key,
        "op": op,
        "actor": actor,
        "at": now(),
        "revision": rev,
        "card": prev
        if op == "withdraw"
        else draft
        if op == "discard"
        else doc["draft"] or doc["live"],
    }
    db.execute("INSERT INTO changes VALUES(?,?,?)", (event, now(), blob(log)))
    return jsonify(key=key, revision=rev)


def organize(question):
    facts = classify(question)
    labels = [TOPICS[t] for t in facts["topics"]]
    topics = set(facts["topics"])
    if topics & (HUMAN | {"stock"}):
        raise ValueError("价格、交期、库存和敏感业务不能生成静态话术")
    if not topics & FAQ:
        raise ValueError("暂未识别类别，请手工整理")
    topic = next(k for k in facts["topics"] if k in FAQ)
    example = next(c for c in seeds() if c["topic"] == topic)
    system = "你是茶包装客服知识编辑。用户只提供了分类。请给一句追问缺失条件的中文客服短句，不超过三十个汉字，以中文问号结尾。不能陈述商品事实或承诺，不含数字、英文、价格、库存、交期、姓名和内部信息。只返回短句。"
    args = {
        "model": preview.MODEL,
        "max_tokens": 450,
        "system": system,
        "messages": [{"role": "user", "content": "，".join(labels)}],
    }
    conn = http.client.HTTPSConnection("token-plan-cn.xiaomimimo.com", timeout=7)
    try:
        conn.request(
            "POST",
            "/anthropic/v1/messages",
            json.dumps(args).encode(),
            {
                "Content-Type": "application/json",
                "x-api-key": preview.settings()["mimo"],
                "anthropic-version": "2023-06-01",
            },
        )
        r = conn.getresponse()
        if r.status != 200:
            raise OSError()
        out = json.loads(r.read(65536))
        answer = "".join(t["text"] for t in out["content"] if t["type"] == "text").strip()
        if not answer.endswith("？") or out["stop_reason"] not in ("end_turn", "stop_sequence"):
            raise ValueError
        package([dict(example, answer=answer)])
        return {"topic": topic, "answer": answer, "provider": "MiMo"}
    except (http.client.HTTPException, TypeError, KeyError, OSError, ValueError):
        return {"topic": topic, "answer": example["answer"], "provider": "参考话术"}
    finally:
        conn.close()


def observation(row):
    if not isinstance(row, dict) or set(row) != {
        "g",
        "id",
        "case",
        "variant",
        "topics",
        "route",
        "sku",
        "topicId",
        "version",
    }:
        raise ValueError

    def val(k, pattern):
        s = row.get(k)
        if type(s) != str or not re.fullmatch(pattern, s):
            raise ValueError
        return s

    group = row.get("g")
    topics = row.get("topics")
    route = row.get("route")
    if (
        type(group) != int
        or group not in (1, 2, 3)
        or route not in ROUTES
        or not isinstance(topics, list)
        or not 1 <= len(topics) <= len(TOPICS)
        or not all(t in TOPICS for t in topics)
    ):
        raise ValueError
    return {
        "g": group,
        "id": val("id", "[a-f0-9]{12}"),
        "case": val("case", "[a-f0-9]{16}"),
        "variant": val("variant", "[a-f0-9]{16}"),
        "topics": list(dict.fromkeys(topics)),
        "route": route,
        "sku": val("sku", "(?:SJ[0-9]{3,6})?"),
        "topicId": val("topicId", "(?:[a-z][a-z0-9_-]{2,40})?"),
        "revision": int(val("version", "[0-9]{1,7}")),
        "at": now(),
    }


def register(app, file, transaction, require):
    path = (
        str(file) + ".kb"
        if file
        else str(
            Path(os.environ.get("STATE_DIRECTORY", "/var/lib/polaris-knowledge"))
            / "knowledge.sqlite3"
        )
    )

    @app.get("/api/polaris/knowledge")
    def read_kb():
        with db_open(path) as db:
            return jsonify(snapshot(db))

    @app.post("/api/polaris/knowledge")
    def manage_kb():
        b = g.body
        op = b.get("op")
        try:
            if op in ("organize", "test"):
                q = b.get("question")
                require(type(q) == str and 1 <= len(q) <= 350)
                if op == "organize":
                    if not MODEL_LOCK.acquire(False):
                        return jsonify(error="正在整理其他问题，稍后再试"), 429
                    try:
                        return jsonify(organize(q))
                    finally:
                        MODEL_LOCK.release()
                group = b.get("group")
                require(type(group) == int and group in (1, 2, 3))
                with db_open(path) as db:
                    _, cards = books(db)
                    route, match = decision(q, cards, group, today())
                    return jsonify(route=route, match=match, facts=classify(q))
            with db_open(path) as db:
                return change(db, b, g.actor, require)
        except ValueError as exc:
            return jsonify(error=str(exc)[:110] or "字段无效"), 400
        except (TypeError, KeyError, OverflowError):
            return jsonify(error="知识卡格式无效"), 400

    @app.post("/api/polaris-agent/knowledge")
    def device_kb():
        auth = request.headers.get("Authorization", "")
        require(re.fullmatch(r"Bearer [A-Za-z0-9_-]{48}", auth), 401)
        cfg = preview.settings()
        require(
            g.sid == cfg["station"]
            and hmac.compare_digest(hashlib.sha256(auth[7:].encode()).hexdigest(), cfg["digest"]),
            401,
        )
        body = g.body
        require(
            set(body) == {"station", "version", "events", "worker"} and body["worker"] == "0.21.1"
        )
        require(type(body["version"]) == str and re.fullmatch("(?:[a-f0-9]{64})?", body["version"]))
        require(isinstance(body["events"], list) and len(body["events"]) <= 10)
        try:
            events = [observation(e) for e in body["events"]]
        except (TypeError, KeyError, ValueError):
            return jsonify(error="invalid events"), 400
        with transaction(file) as q:
            if not file:
                q("START TRANSACTION READ ONLY")
            require(
                q(
                    """SELECT station FROM polaris_device WHERE station=? AND revoked=0 AND paused=0
                     AND local_pause=0 AND desktop='online' AND seen>=? AND applied=revision""",
                    g.sid,
                    now() - 90,
                ).fetchone(),
                403,
            )
        with db_open(path) as db:
            _, live = books(db)
            cards = external(live)
            sha = digest(cards)
            putmeta(
                db,
                "device",
                {
                    "seen": now(),
                    "version": body["version"],
                    "station": g.sid,
                    "worker": body["worker"],
                },
            )
            for e in events:
                db.execute(
                    "INSERT OR IGNORE INTO questions VALUES(?,?,?)",
                    (str(e["g"]) + e["id"], now(), blob(e)),
                )
            if events:
                db.execute(
                    "DELETE FROM questions WHERE rowid NOT IN (SELECT rowid FROM questions ORDER BY rowid DESC LIMIT 500)"
                )
            return jsonify(version=sha, cards=None if body["version"] == sha else cards)
