"""Version management, restricted to already published release artifacts."""

import hashlib
import json
import re
import secrets
import time
from pathlib import Path

from flask import Response, g, jsonify, request

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS polaris_runtime (
 station CHAR(8) PRIMARY KEY, active CHAR(40) NOT NULL, previous CHAR(40) NOT NULL,
 seen BIGINT NOT NULL, busy CHAR(32) NOT NULL DEFAULT '')""",
    """CREATE TABLE IF NOT EXISTS polaris_deployment (
 job CHAR(32) PRIMARY KEY, station CHAR(8) NOT NULL, origin CHAR(40) NOT NULL,
 target CHAR(40) NOT NULL, action VARCHAR(12) NOT NULL, actor BIGINT NOT NULL,
 phase VARCHAR(16) NOT NULL, reason VARCHAR(24) NOT NULL, created BIGINT NOT NULL,
 changed BIGINT NOT NULL, artifact CHAR(64) NOT NULL)""",
]
DIR = Path(__file__).resolve().parent / "releases"
FINAL = {"done", "failed", "reverted"}
STEPS = {"queued", "download", "verified", "backup", "switching", "checking"}
REASONS = {
    "",
    "network",
    "signature",
    "integrity",
    "environment",
    "preflight",
    "busy",
    "backup",
    "state",
    "health",
    "interrupted",
    "expired",
    "cancelled",
    "unknown",
    "authorization",
}
SHA = re.compile("[0-9a-f]{40}")


def catalog():
    items = {}
    for f in sorted(DIR.glob("*.json")):
        try:
            if not SHA.fullmatch(f.stem) or f.stat().st_size > 4096:
                continue
            data = json.loads(f.read_text("utf8"))
            if (
                data["build"] == f.stem
                and data["schema"] == 2
                and 0 < data["size"] <= 8388608
                and f.with_suffix(".zip").stat().st_size == data["size"]
                and re.fullmatch(r"\d{1,5}\.\d{1,5}\.\d{1,5}", data["version"])
                and re.fullmatch("[0-9a-f]{64}", data["sha256"])
                and len(data["signature"]) == 88
            ):
                items[f.stem] = data
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return items


def register(app, file, transaction, require, audit):
    app.config.setdefault("RELEASES", catalog)

    def releases():
        return app.config["RELEASES"]()

    def lock(q):
        sid = g.sid
        device = q(
            "SELECT digest,revoked FROM polaris_device WHERE station=?"
            + ("" if file else " FOR UPDATE"),
            sid,
        ).fetchone()
        if request.path.startswith("/api/polaris-agent/"):
            header = request.headers.get("Authorization", "")
            require(
                header.startswith("Bearer ")
                and len(header) < 128
                and device
                and not device["revoked"]
                and secrets.compare_digest(
                    hashlib.sha256(header[7:].encode()).hexdigest(), device["digest"] or ""
                ),
                401,
            )
        else:
            require(device and not device["revoked"], 409)
        row = q("SELECT * FROM polaris_runtime WHERE station=?", sid).fetchone()
        job = None
        if row and row["busy"]:
            job = q(
                "SELECT * FROM polaris_deployment WHERE station=? AND job=?", sid, row["busy"]
            ).fetchone()
        return row, job

    def finish(q, job, phase, reason):
        q(
            "UPDATE polaris_deployment SET phase=?,reason=?,changed=? WHERE job=?",
            phase,
            reason,
            int(time.time()),
            job["job"],
        )
        q(
            "UPDATE polaris_runtime SET busy='' WHERE station=? AND busy=?",
            job["station"],
            job["job"],
        )
        audit(q, job["station"], phase, job["actor"])

    @app.get("/api/polaris/releases")
    def listing():
        with transaction(file) as q:
            runtimes = [dict(x) for x in q("SELECT * FROM polaris_runtime LIMIT 100").fetchall()]
            history = [
                dict(x)
                for x in q(
                    "SELECT * FROM polaris_deployment ORDER BY created DESC LIMIT 100"
                ).fetchall()
            ]
        return jsonify(
            releases=list(releases().values()),
            stations=runtimes,
            history=history,
            now=int(time.time()),
        )

    @app.post("/api/polaris/deploy")
    def deploy():
        b = g.body
        require(
            set(b) == {"station", "action", "active", "target"}
            and b["action"] in ("update", "rollback")
            and all(isinstance(b[x], str) and SHA.fullmatch(b[x]) for x in ("active", "target"))
        )
        items = releases()
        ts = int(time.time())
        with transaction(file) as q:
            row, job = lock(q)
            require(
                row and not job and ts - row["seen"] <= 45 and row["active"] == b["active"], 409
            )
            source = items.get(row["active"])
            dest = items.get(b["target"])
            require(source and dest and b["target"] != row["active"], 409)
            older = tuple(map(int, dest["version"].split("."))) < tuple(
                map(int, source["version"].split("."))
            )
            if b["action"] == "rollback":
                require(row["previous"] == b["target"] and older, 409)
            else:
                require(
                    tuple(map(int, dest["version"].split(".")))
                    > tuple(map(int, source["version"].split("."))),
                    409,
                )
            jid = secrets.token_hex(16)
            q(
                "INSERT INTO polaris_deployment VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                jid,
                g.sid,
                b["active"],
                b["target"],
                b["action"],
                g.actor,
                "queued",
                "",
                ts,
                ts,
                dest["sha256"],
            )
            q("UPDATE polaris_runtime SET busy=? WHERE station=?", jid, g.sid)
            audit(q, g.sid, b["action"], g.actor)
            return jsonify(job=jid)

    @app.post("/api/polaris/cancel-deploy")
    def cancel():
        with transaction(file) as q:
            _, job = lock(q)
            require(job and job["job"] == g.body.get("job") and job["phase"] == "queued", 409)
            finish(q, job, "failed", "cancelled")
            audit(q, g.sid, "cancel", g.actor)
            return jsonify(ok=True)

    @app.post("/api/polaris-agent/updates")
    def poll():
        b = g.body
        ts = int(time.time())
        with transaction(file) as q:
            row, job = lock(q)
            require(
                set(b) == {"station", "active", "previous", "job", "phase", "reason"}
                and isinstance(b["active"], str)
                and SHA.fullmatch(b["active"])
                and isinstance(b["previous"], str)
                and (not b["previous"] or SHA.fullmatch(b["previous"]))
                and isinstance(b["job"], str)
                and (not b["job"] or re.fullmatch("[0-9a-f]{32}", b["job"]))
                and isinstance(b["reason"], str)
                and b["reason"] in REASONS
                and isinstance(b["phase"], str)
                and b["phase"] in FINAL | STEPS | {"idle"}
            )
            if not row:
                q(
                    "INSERT INTO polaris_runtime(station,active,previous,seen) VALUES (?,?,?,?)",
                    g.sid,
                    b["active"],
                    b["previous"],
                    ts,
                )
            else:
                q(
                    "UPDATE polaris_runtime SET active=?,previous=?,seen=? WHERE station=?",
                    b["active"],
                    b["previous"],
                    ts,
                    g.sid,
                )
            if job and b["job"] == job["job"]:
                if b["phase"] in FINAL:
                    if b["phase"] == "done":
                        require(
                            b["active"] == job["target"] and b["previous"] == job["origin"], 409
                        )
                    finish(q, job, b["phase"], b["reason"])
                    return jsonify(command=None)
                if b["phase"] in STEPS:
                    if b["phase"] == "verified":
                        meta = releases().get(job["target"])
                        require(
                            job["phase"] in ("download", "verified")
                            and job["origin"] == b["active"]
                            and meta
                            and meta["sha256"] == job["artifact"],
                            409,
                        )
                    q(
                        "UPDATE polaris_deployment SET phase=?,changed=? WHERE job=?",
                        b["phase"],
                        ts,
                        job["job"],
                    )
                    return jsonify(
                        command=None, approved=job["job"] if b["phase"] == "verified" else ""
                    )
            if not job:
                return jsonify(command=None)
            if job["phase"] == "queued" and ts - job["created"] > 300:
                finish(q, job, "failed", "expired")
                return jsonify(command=None)
            if job["origin"] != b["active"] or job["phase"] not in ("queued", "download"):
                finish(q, job, "failed", "state")
                return jsonify(command=None)
            meta = releases().get(job["target"])
            if not meta or meta["sha256"] != job["artifact"]:
                finish(q, job, "failed", "integrity")
                return jsonify(command=None)
            q(
                "UPDATE polaris_deployment SET phase='download',changed=? WHERE job=?",
                ts,
                job["job"],
            )
            return jsonify(
                command={
                    "job": job["job"],
                    "action": job["action"],
                    "origin": job["origin"],
                    "manifest": meta,
                }
            )

    @app.post("/api/polaris-agent/package")
    def package():
        with transaction(file) as q:
            _, job = lock(q)
            require(job and job["job"] == g.body.get("job") and job["phase"] == "download", 409)
            target = job["target"]
            require(SHA.fullmatch(target), 409)
        raw = (DIR / (target + ".zip")).read_bytes()
        require(hashlib.sha256(raw).hexdigest() == job["artifact"], 409)
        return Response(raw, mimetype="application/zip")
