import asyncio
import json
import os
import secrets
import sqlite3
import subprocess
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import __version__, maintenance
from .cloud import Link
from .engine import Polaris
from .fixtures import ORDER, question
from .model import MiMo
from .tools import ROOT

SITE = Path(__file__).parent / "static"
SCENARIOS = {
    "customer": question(),
    "fault": question("查故障商品", "owner", True),
    "knowledge": question("查询包装说明", "owner", True),
    "deny": question("查询内部资料", "owner", True),
    "supplement": question("要300套"),
    "staff": question("我来处理", "staff"),
    "mention": question("帮查红色库存", "owner", True),
    "chatter": question("收到"),
    "greeting": question("在吗", channel="qianniu", room="QN-1"),
    "refund": question("给我退款", channel="qianniu", room="QN-1"),
}


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    channel: str | None = None
    mode: str | None = None
    active: bool | None = None
    skill: str | None = None
    at: str | None = None
    target: str | None = None
    minutes: int | None = Field(default=None, ge=1, le=120)


def revision():
    tag = ROOT / "RELEASE"
    if tag.is_file():
        return tag.read_text("ascii").strip()[:10]
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short=10", "HEAD"],
            cwd=ROOT,
            stderr=subprocess.DEVNULL,
            timeout=3,
            text=True,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return "开发中"


def create_app(root, shutdown=None):
    root = Path(root)
    admin = os.getenv("POLARIS_ADMIN_TOKEN")
    viewer = os.getenv("POLARIS_VIEW_TOKEN")
    desktop = os.getenv("POLARIS_DESKTOP_TOKEN")
    if viewer and (not admin or viewer == admin):
        raise RuntimeError("只读账号需要独立的管理凭据")

    async def scheduler():
        while True:
            if shutdown and (root / "stop.request").is_file():
                (root / "stop.request").unlink()
                shutdown()
                return
            app.state.heartbeat = engine.now()
            stamp = datetime.now(timezone(timedelta(hours=8)))
            await asyncio.to_thread(engine.tick)
            await asyncio.to_thread(
                engine.scheduled, stamp.strftime("%Y-%m-%d"), stamp.strftime("%H:%M")
            )
            await asyncio.sleep(2)

    engine: Polaris
    build = revision()

    @asynccontextmanager
    async def lifespan(app):
        nonlocal engine
        root.mkdir(parents=True, exist_ok=True)
        lease = sqlite3.connect(root / "instance.sqlite3", timeout=0)
        try:
            try:
                lease.execute("BEGIN EXCLUSIVE")
            except sqlite3.OperationalError as error:
                raise RuntimeError("当前数据目录已有实例，服务已运行") from error
            if shutdown:
                (root / "stop.request").unlink(missing_ok=True)
            engine = Polaris(root)
            app.state.link = Link(engine)
            sync_job = asyncio.create_task(app.state.link.run())
            app.state.heartbeat = engine.now()
            job = asyncio.create_task(scheduler())
            app.state.job = job
            try:
                yield
            finally:
                job.cancel()
                sync_job.cancel()
                try:
                    with suppress(asyncio.CancelledError):
                        await sync_job
                    with suppress(asyncio.CancelledError):
                        await job
                finally:
                    engine.close()
        finally:
            lease.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        if request.url.path.startswith("/api/"):
            key = request.headers.get("authorization", "").removeprefix("Bearer ").encode()
            role = "operator"
            if desktop and secrets.compare_digest(key, desktop.encode()):
                if request.url.path != "/api/desktop":
                    return JSONResponse({"detail": "桌面权限不足"}, 403)
                role = "desktop"
            elif admin and not secrets.compare_digest(key, admin.encode()):
                if not viewer or not secrets.compare_digest(key, viewer.encode()):
                    return JSONResponse({"detail": "请输入本机访问码"}, 401)
                role = "viewer"
            request.state.role = role
            if request.method != "GET":
                origin = request.headers.get("origin")
                if (
                    role not in ("operator", "desktop")
                    or request.headers.get("x-polaris") != "1"
                    or (origin and origin != f"http://{request.headers['host']}")
                ):
                    return JSONResponse({"detail": "操作未授权"}, 403)
        result = await call_next(request)
        result.headers["Cache-Control"] = "no-store"
        result.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        return result

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.exception_handler(ValueError)
    async def conflict(request, exc):
        return JSONResponse({"detail": str(exc)}, 409)

    @app.get("/")
    def home():
        return FileResponse(SITE / "index.html")

    @app.post("/api/desktop")
    def desktop_action(data: dict, request: Request):
        if request.state.role != "desktop" and not admin:
            raise HTTPException(403, "需要本机认证")
        command, value = data.get("action"), data.get("value")
        link = app.state.link
        if (
            command == "ping"
            and value in ("online", "locked", "closed")
            and request.state.role == "desktop"
        ):
            link.screen, link.observed = value, engine.now()
        elif command == "pause" and type(value) is bool:
            engine.pause(value)
        elif command == "takeover" and type(value) is bool:
            engine.takeover("G-C", value)
        elif command == "pair" and isinstance(value, str):
            link.pair(value.strip().upper())
        elif command != "status":
            raise HTTPException(400, "未知的桌面操作")
        return link.details()

    @app.get("/api/state")
    def state(request: Request):
        data = engine.state()
        try:
            journal = json.loads((root.parent / "update-state.json").read_text("utf8"))
            data["upgrade"] = {key: journal.get(key) for key in ("phase", "reason", "stamp")}
        except (OSError, ValueError, AttributeError):
            data["upgrade"] = None
        if request.state.role == "viewer":
            data["audit"] = []
            for t in data["tasks"]:
                t.update(text="", evidence="", order_id="", reason="只读诊断，正文已隐藏")
        return {
            **data,
            "cloud": app.state.link.state,
            "heartbeat": app.state.heartbeat,
            "model_ready": bool(
                os.getenv("POLARIS_MIMO_ENABLE") == "1" and os.getenv("MIMO_API_KEY")
            ),
            "role": request.state.role,
            "version": __version__,
            "build": build,
            "scheduler": not app.state.job.done(),
            "auth": bool(admin),
        }

    @app.post("/api/demo/{name}")
    def demo(name: str):
        with engine.lock:
            if engine.get("paused"):
                raise ValueError("请先恢复演练")
            key = uuid4().hex[:10]
            if name in ("order", "new"):
                body = ORDER if name == "order" else {**ORDER, "order_id": "S-" + key[:6].upper()}
                message = engine.dispatch(
                    "purchase.required", "E-018" if name == "order" else key, body
                )
            elif name == "sale":
                message = engine.dispatch(
                    "sales.created", key, {"order_id": "S-" + key[:6].upper()}
                )
            elif name == "cancel":
                message = engine.dispatch("sales.cancelled", key, {"order_id": ORDER["order_id"]})
            elif name in SCENARIOS:
                message = engine.dispatch("customer.message", key, SCENARIOS[name])
            elif name == "advance":
                if not engine.state()["pending"]:
                    raise ValueError("当前没有等待中的问题")
                engine.tick(engine.now() + 7200)
                message = "已模拟等待到期"
            elif name == "daily":
                message = engine.daily(
                    datetime.now().date().isoformat(), engine.get("digest")["time"]
                )
                if not message:
                    raise ValueError("请先启用每日缺货汇总")
            else:
                raise HTTPException(404, "场景不存在")
            return {"message": message}

    @app.post("/api/tasks/{task_id}/{action}")
    def task(task_id: int, action: Literal["approve", "dismiss", "reconcile"]):
        if action == "reconcile":
            engine.reconcile(task_id)
            return {"message": "已核对历史模拟回读，未再次发送"}
        if action == "approve":
            engine.approve(task_id)
            return {"message": "已记录本地回执，未对外发送"}
        engine.dismiss(task_id)
        return {"message": "任务已关闭"}

    @app.post("/api/settings/{action}")
    def settings(action: str, config: Settings):
        arguments = config.model_dump(exclude_none=True)
        commands = {
            "mode": (engine.set_mode, ["mode"]),
            "channel": (engine.channel, ["channel", "active"]),
            "timeout": (engine.set_timeout, ["minutes"]),
            "digest": (engine.configure_digest, ["at", "target"]),
            "rollback": (engine.rollback_digest, []),
            "enable": (engine.enable, ["skill", "active"]),
            "pause": (engine.pause, ["active"]),
            "takeover": (lambda active: engine.takeover("G-C", active), ["active"]),
            "bind": (lambda active: engine.bind("B", "G-B" if active else None), ["active"]),
        }
        if action not in commands:
            raise HTTPException(404, "设置项不存在")
        command, fields = commands[action]
        if set(fields) != set(arguments):
            raise HTTPException(422, "设置项不完整")
        command(*(arguments[k] for k in fields))
        return {"message": "设置已更新"}

    @app.post("/api/backup")
    def backup():
        file = engine.backup(root / "backups")
        return {"message": "快照已保存并校验 · " + file.name}

    @app.get("/api/diagnostic")
    def diagnostic():
        return maintenance.diagnostic(engine, build, app.state.heartbeat, not app.state.job.done())

    @app.get("/api/tasks/{task_id}/trace")
    def task_trace(task_id: int, request: Request):
        info = maintenance.trace(engine, task_id)
        if request.state.role == "viewer":
            info.update(writeback=None, contact=None)
        return info

    @app.post("/api/replay/{task_id}")
    def replay(task_id: int):
        return maintenance.replay(engine, task_id)

    @app.post("/api/reset")
    def reset(data: dict):
        return maintenance.reset(engine, data.get("station"))

    @app.post("/api/probe")
    def probe():
        provider = (
            MiMo(os.getenv("MIMO_API_KEY")) if os.getenv("POLARIS_MIMO_ENABLE") == "1" else None
        )
        result = engine.probe(provider)
        return {**result, "message": result["draft"] or "模型联调 · " + result["outcome"]}

    app.mount("/static", StaticFiles(directory=SITE), name="static")
    return app
