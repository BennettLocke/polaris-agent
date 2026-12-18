"""Isolated replay and administrative diagnostics for the simulation store."""

import json
import platform
import shutil
import tempfile
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from . import __version__
from .engine import Polaris
from .store import SCHEMA_VERSION


def dependencies():
    result = {}
    for name in ("langgraph", "fastapi", "parlant", "uvicorn"):
        try:
            result[name] = version(name)
        except PackageNotFoundError:
            result[name] = None
    return result


def diagnostic(engine, build, heartbeat, scheduler):
    with engine.lock:
        return {
            "station": engine.get("station"),
            "version": __version__,
            "build": build,
            "schema": SCHEMA_VERSION,
            "heartbeat": heartbeat,
            "desktop": "disconnected",
            "python": platform.python_version(),
            "packages": dependencies(),
            "scheduler": scheduler,
            "paused": engine.get("paused"),
            "mode": engine.get("mode"),
            "tasks": engine.sql("SELECT count(*) FROM tasks WHERE status!='archived'").fetchone()[
                0
            ],
            "receipts": engine.sql("SELECT count(*) FROM receipts").fetchone()[0],
            "enabled": engine.get("enabled"),
            "queue": {
                r[0]: r[1] for r in engine.sql("SELECT status,count(*) FROM jobs GROUP BY status")
            },
            "errors": engine.rows(
                "SELECT trace,kind,error code,attempts,created FROM jobs WHERE error!='' ORDER BY rowid DESC LIMIT 20"
            ),
            "metrics": engine.rows("SELECT * FROM metrics ORDER BY rowid DESC LIMIT 10"),
        }


def trace(engine, task):
    with engine.lock:
        row = engine.sql(
            "SELECT t.event,j.trace,j.kind,j.actor,j.source,j.attempts FROM tasks t LEFT JOIN jobs j ON j.id=t.event WHERE t.id=?",
            (task,),
        ).fetchone()
        if not row:
            raise ValueError("任务不存在")
        details = engine.sql(
            "SELECT t.*,r.checked,a.fingerprint FROM tasks t LEFT JOIN receipts r ON t.id=r.task LEFT JOIN approvals a ON t.id=a.task WHERE t.id=?",
            (task,),
        ).fetchone()
        source = details["evidence"] if row["kind"] == "timer.expired" else row["event"]
        job = engine.sql("SELECT * FROM jobs WHERE id=?", (source,)).fetchone()
        tags = engine.sql(
            "SELECT detail FROM steps WHERE job=? AND phase='问题归类'", (source,)
        ).fetchone()
        payload = json.loads(job["payload"]) if job else {}
        chat = job and job["kind"] == "customer.message"
        receipt = None
        if row["kind"] == "purchase.required" and details["checked"] and details["fingerprint"]:
            receipt = {
                "simulation": True,
                "order_id": details["order_id"],
                "target": details["target"],
                "task": task,
                "fingerprint": details["fingerprint"],
                "checked": details["checked"],
            }
        return {
            **dict(row),
            "revision": payload.get("revision"),
            "warehouse": "W1" if row["kind"] == "purchase.required" else None,
            "writeback": receipt,
            "intents": tags[0].split("、") if tags else [],
            "contact": job["channel"] + "-demo-" + job["room"] if chat else None,
            "next_step": "交给员工核对" if details["status"] == "review" else None,
            "steps": engine.rows(
                "SELECT phase,stamp,detail FROM steps WHERE job=? ORDER BY seq", (row["event"],)
            ),
        }


def replay(engine, task):
    with engine.lock:
        row = engine.sql(
            "SELECT j.*, t.evidence,t.skill FROM tasks t JOIN jobs j ON j.id=t.event WHERE t.id=?",
            (task,),
        ).fetchone()
        if not row:
            raise ValueError("旧版任务没有回放样例")
        timer = row["kind"] == "timer.expired"
        if timer:
            row = engine.sql("SELECT * FROM jobs WHERE id=?", (row["evidence"],)).fetchone()
        if not row or row["kind"] == "timer.expired":
            raise ValueError("缺少原始计时样例")
        enabled = engine.get("enabled")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        if (engine.root / "local-skills").is_dir():
            for item in engine.tools.skills.values():
                if item.handler == "notice" and item.id != "internal_notify":
                    source = engine.root / "local-skills" / item.id
                    dest = path / "local-skills" / item.id
                    dest.mkdir(parents=True)
                    for name in ("SKILL.md", "manifest.yaml", "config.yaml"):
                        shutil.copyfile(source / name, dest / name)
        replica = Polaris(path)
        try:
            for name, on in enabled.items():
                if name in replica.tools.skills:
                    replica.enable(name, on)
            replica.set_mode("observe")
            replica.dispatch(row["kind"], "replay", json.loads(row["payload"]))
            if timer:
                replica.tick(replica.now() + 7200)
            state = replica.state()
            return {
                "message": f"隔离回放生成 {len(state['tasks'])} 条任务，未写入原队列",
                "proposals": len(state["tasks"]),
                "receipts": state["outbox_count"],
                "results": [
                    {k: t[k] for k in ("skill", "target", "status", "reason")}
                    for t in state["tasks"]
                ],
            }
        finally:
            replica.close()


def reset(engine, station):
    with engine.lock:
        if not engine.get("paused") or station != engine.get("station"):
            raise ValueError("请先暂停并核对设备编号")
        snapshot = engine.backup(engine.root / "backups")
        with engine.transaction():
            # Keep sequence monotonic so a stale browser cannot approve another task.
            for table in (
                "clicks",
                "approvals",
                "receipts",
                "steps",
                "metrics",
                "jobs",
                "pending",
                "events",
                "orders",
            ):
                engine.sql("DELETE FROM " + table)
            engine.sql(
                "UPDATE tasks SET status='archived',text='',reason='',evidence='',target='',order_id='',supplier='',event=''"
            )
            engine.sql("DELETE FROM audit")
            engine.log("重置演练", snapshot.name)
        return {"message": "已备份并重置演练，保留设备配置"}
