"""Isolated manager. No business writes or message delivery."""

import hashlib
import http.client
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

import pymysql
import updates
import preview
import knowledge
import purchase
from flask import Flask, abort, g, jsonify, request

ORIGIN = "https://ai.513sjbz.com"
SCHEMA = [
    """CREATE TABLE IF NOT EXISTS polaris_pair_code (
        digest CHAR(64) PRIMARY KEY, expires BIGINT NOT NULL, actor BIGINT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS polaris_device (
        station CHAR(8) PRIMARY KEY, digest CHAR(64) UNIQUE, revoked INT DEFAULT 0,
        revision INT NOT NULL, applied INT DEFAULT 0, minutes INT NOT NULL, paused INT NOT NULL,
        seen BIGINT DEFAULT 0, applied_at BIGINT DEFAULT 0, local_pause INT DEFAULT 0,
        version VARCHAR(32) DEFAULT '', desktop VARCHAR(16) DEFAULT 'closed',
        waiting INT DEFAULT 0, previews INT DEFAULT 0, error VARCHAR(32) DEFAULT '')""",
    """CREATE TABLE IF NOT EXISTS polaris_rule_revision (
        station CHAR(8), revision INT, minutes INT NOT NULL, paused INT NOT NULL,
        actor BIGINT NOT NULL, stamp BIGINT NOT NULL, PRIMARY KEY(station,revision))""",
    """CREATE TABLE IF NOT EXISTS polaris_audit (
        event_id CHAR(32) PRIMARY KEY, station CHAR(8), action VARCHAR(24),
        actor BIGINT NOT NULL, revision INT, stamp BIGINT NOT NULL)""",
]


def now():
    return int(time.time())


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


@contextmanager
def transaction(file=None):
    if file:
        db = sqlite3.connect(file)
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
    else:
        db = pymysql.connect(
            **json.loads(
                (Path(os.environ["CREDENTIALS_DIRECTORY"]) / "database").read_text("utf8")
            ),
            connect_timeout=3,
            read_timeout=5,
            write_timeout=5,
            cursorclass=pymysql.cursors.DictCursor,
            charset="utf8mb4",
        )
    try:

        def query(sql, *params):
            cur = db.cursor()
            cur.execute(sql if file else sql.replace("?", "%s"), params)
            return cur

        yield query
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def audit(q, station, action, actor=0, rev=0):
    q(
        "INSERT INTO polaris_audit VALUES(?,?,?,?,?,?)",
        secrets.token_hex(16),
        station,
        action,
        actor,
        rev,
        now(),
    )


def issue_code(q, actor):
    q("DELETE FROM polaris_pair_code WHERE expires<=?", now())
    code = secrets.token_hex(8).upper()
    q("INSERT INTO polaris_pair_code VALUES(?,?,?)", digest(code), now() + 300, actor)
    audit(q, "", "issue", actor)
    return code


def web_admin(cookie):
    if not cookie or not re.fullmatch(r"[A-Za-z0-9_.-]{10,4096}", cookie):
        return None
    conn = http.client.HTTPConnection("127.0.0.1", 8080, timeout=3)
    try:
        conn.request(
            "GET",
            "/api/web-auth/me",
            headers={
                "Cookie": "session=" + cookie,
                "Host": "ai.513sjbz.com",
                "X-Forwarded-Proto": "https",
            },
        )
        r = conn.getresponse()
        if r.status == 200:
            u = json.loads(r.read(65536))["data"]["user"]
            if u["is_active"] == 1 and (u["is_admin"] == 1 or u["role"] == "admin"):
                return int(u["id"])
    except (OSError, ValueError, KeyError, http.client.HTTPException):
        return None
    finally:
        conn.close()


def require(valid, code=400):
    if not valid:
        abort(code)


def publish_rule(b, actor, file=None):
    sid = b["station"]
    v, m, p = b.get("base_revision"), b.get("minutes"), b.get("paused")
    require(
        type(v) is int
        and 0 < v < 2147483647
        and type(m) is int
        and 1 <= m <= 120
        and type(p) is bool
        and set(b) == {"station", "base_revision", "minutes", "paused"}
    )
    with transaction(file) as q:
        require(
            q(
                """UPDATE polaris_device SET minutes=?,paused=?,revision=revision+1
          WHERE station=? AND revision=? AND revoked=0""",
                m,
                int(p),
                sid,
                v,
            ).rowcount
            == 1,
            409,
        )
        q(
            "INSERT INTO polaris_rule_revision VALUES(?,?,?,?,?,?)",
            sid,
            v + 1,
            m,
            int(p),
            actor,
            now(),
        )
        audit(q, sid, "publish", actor, v + 1)
        return v + 1


def create_app(file=None, authorize=web_admin):
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 8192
    if file:
        with transaction(file) as q:
            for item in SCHEMA + updates.SCHEMA:
                q(item)
    updates.register(app, file, transaction, require, audit)
    preview.register(app, file, transaction, require)
    knowledge.register(app, file, transaction, require)
    purchase.register(app, file, transaction, require)

    @app.before_request
    def limit():
        if request.path.startswith("/api/polaris/"):
            g.actor = authorize(request.cookies.get("session"))
            require(g.actor, 403)
            if request.method != "GET":
                require(
                    request.headers.get("X-Polaris-Admin") == "1"
                    and request.headers.get("Origin") == ORIGIN,
                    403,
                )
        if request.method == "POST":
            if request.path == "/api/polaris/purchase":
                # Global staff list saves may exceed 8 KiB; every other op keeps 8 KiB.
                request.max_content_length = purchase.STAFF_BODY
            require(request.is_json and isinstance(request.json, dict))
            g.body = request.json
            if request.path == "/api/polaris/purchase" and g.body.get("op") not in purchase.STAFF_OPS:
                require(len(request.data) <= 8192, 413)
            if request.path not in ("/api/polaris/codes", "/api/polaris/knowledge", "/api/polaris/purchase"):
                g.sid = g.body.get("station")
                require(isinstance(g.sid, str) and re.fullmatch("[0-9a-f]{8}", g.sid))

    @app.after_request
    def protect(r):
        r.headers["Cache-Control"] = "private, no-store"
        r.headers["X-Content-Type-Options"] = "nosniff"
        return r

    @app.errorhandler(400)
    @app.errorhandler(401)
    @app.errorhandler(403)
    @app.errorhandler(409)
    @app.errorhandler(404)
    def error(e):
        return jsonify(error=e.code), e.code

    @app.get("/api/polaris/overview")
    def overview():
        with transaction(file) as q:
            devices = [
                dict(r)
                for r in q("""SELECT station,revision,applied,minutes,paused,
                seen,applied_at,local_pause,version,desktop,waiting,previews,error,revoked
                FROM polaris_device ORDER BY revoked,station LIMIT 100""").fetchall()
            ]
            history = [
                dict(r)
                for r in q("""SELECT station,revision,minutes,paused,actor,stamp
                FROM polaris_rule_revision ORDER BY stamp DESC,revision DESC LIMIT 100""").fetchall()
            ]
            return jsonify(devices=devices, history=history, now=now())

    @app.post("/api/polaris/codes")
    def codes():
        with transaction(file) as q:
            return jsonify(code=issue_code(q, g.actor), expires=now() + 300)

    @app.post("/api/polaris/rules")
    def publish():
        return jsonify(revision=publish_rule(g.body, g.actor, file))

    @app.post("/api/polaris/revoke")
    def revoke():
        with transaction(file) as q:
            require(
                q(
                    "UPDATE polaris_device SET revoked=1,digest=NULL WHERE station=? AND revoked=0",
                    g.sid,
                ).rowcount,
                409,
            )
            audit(q, g.sid, "revoke", g.actor)
            return jsonify(ok=True)

    @app.post("/api/polaris-agent/pair")
    def pair():
        code = g.body.get("code")
        require(isinstance(code, str) and re.fullmatch("[0-9A-F]{16}", code), 403)
        with transaction(file) as q:
            key = digest(code)
            row = q(
                "SELECT actor FROM polaris_pair_code WHERE digest=? AND expires>?", key, now()
            ).fetchone()
            require(
                row and q("DELETE FROM polaris_pair_code WHERE digest=?", key).rowcount == 1, 403
            )
            tok = secrets.token_urlsafe(36)
            sid = g.sid
            existing = q("SELECT revoked FROM polaris_device WHERE station=?", sid).fetchone()
            if existing:
                require(
                    q(
                        """UPDATE polaris_device SET revoked=0,digest=?,applied=0,seen=0,
                    applied_at=0,error='' WHERE station=? AND revoked=1""",
                        digest(tok),
                        sid,
                    ).rowcount,
                    409,
                )
            else:
                q(
                    "INSERT INTO polaris_device(station,digest,revision,minutes,paused) VALUES(?,?,1,5,0)",
                    sid,
                    digest(tok),
                )
                q("INSERT INTO polaris_rule_revision VALUES(?,1,5,0,?,?)", sid, row["actor"], now())
            audit(q, sid, "pair", row["actor"])
            return jsonify(token=tok)

    @app.post("/api/polaris-agent/sync")
    def sync():
        head = request.headers.get("Authorization", "")
        require(head.startswith("Bearer ") and len(head) < 128, 401)
        key = digest(head[7:])
        b = g.body
        require(
            all(
                type(b.get(k)) is int and 0 <= b[k] <= 2147483647
                for k in ("applied", "waiting", "previews")
            )
        )
        require(
            type(b.get("local_pause")) is bool
            and b.get("desktop") in ("online", "locked", "closed")
        )
        require(
            b.get("error") in ("", "invalid", "storage")
            and isinstance(b.get("version"), str)
            and re.fullmatch(r"\d{1,5}\.\d{1,5}\.\d{1,5}", b["version"])
        )
        with transaction(file) as q:
            sid = g.sid
            row = q(
                "SELECT revision,minutes,paused,applied FROM polaris_device WHERE station=? AND digest=? AND revoked=0"
                + ("" if file else " FOR UPDATE"),
                sid,
                key,
            ).fetchone()
            require(row, 401)
            v = b["applied"]
            require(v <= row["revision"], 409)
            if v and v != row["applied"]:
                audit(q, sid, "applied", rev=v)
            q(
                """UPDATE polaris_device SET seen=?,applied_at=CASE WHEN applied<>? THEN ? ELSE applied_at END,
                applied=?,version=?,local_pause=?,desktop=?,waiting=?,previews=?,error=? WHERE station=?""",
                now(),
                v,
                now(),
                v,
                b["version"],
                int(b["local_pause"]),
                b["desktop"],
                b["waiting"],
                b["previews"],
                b["error"],
                sid,
            )
            return jsonify(
                revision=row["revision"], minutes=row["minutes"], paused=bool(row["paused"])
            )

    return app


if __name__ == "__main__":
    from waitress import serve

    app = create_app()
    purchase.parallel.run(transaction)
    purchase.alerts.start()
    serve(
        app,
        host="127.0.0.1",
        port=18746,
        threads=4,
        connection_limit=60,
        max_request_body_size=purchase.STAFF_BODY,
        clear_untrusted_proxy_headers=True,
    )
