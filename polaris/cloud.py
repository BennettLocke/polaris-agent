"""Outbound settings only. Never transport orders, messages, or commands."""

import asyncio
import ctypes
import re
import sqlite3
import threading
from pathlib import Path

import httpx

from . import __version__

ENDPOINT = "https://ai.513sjbz.com/api/polaris-agent/"


def apply_rule(engine, data):
    if not isinstance(data, dict) or set(data) != {"revision", "minutes", "paused"}:
        raise ValueError("字段不匹配")
    rev, minutes, paused = data["revision"], data["minutes"], data["paused"]
    if (
        type(rev) is not int
        or rev < 1
        or type(minutes) is not int
        or not 1 <= minutes <= 120
        or type(paused) is not bool
    ):
        raise ValueError("无效的规则版本、等待分钟或暂停状态")
    with engine.transaction():
        old = engine.get("cloud_revision")
        if rev < old or (
            rev == old and (minutes != engine.get("timeout") or paused != engine.get("cloud_pause"))
        ):
            raise ValueError("规则版本冲突")
        if rev == old:
            return
        engine.put("cloud_revision", rev)
        engine.put("cloud_pause", paused)
        engine.put("timeout", minutes)
        engine.refresh_pause()
        engine.log("应用网站规则", f"第 {rev} 版 · {minutes} 分钟 · 网站暂停 {paused}")


def protected(raw, decrypt=False):
    # Windows current-user DPAPI, not machine-wide storage.
    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]

    buf = ctypes.create_string_buffer(raw)
    src, dst = Blob(len(raw), ctypes.addressof(buf)), Blob()
    dll = ctypes.windll.crypt32
    op = dll.CryptUnprotectData if decrypt else dll.CryptProtectData
    if not op(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(dst)):
        raise OSError("Windows 凭据不可用")
    try:
        return ctypes.string_at(dst.data, dst.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dst.data))


class Link:
    def __init__(self, engine):
        self.engine = engine
        self.path = Path(engine.root) / "device.dpapi"
        self.state = "未配对"
        self.last = 0
        self.screen = "closed"
        self.observed = 0
        self.error = ""
        self.guard = threading.Lock()
        self.client = httpx.Client(timeout=6, trust_env=False, follow_redirects=False)

    def status(self):
        e = self.engine
        with e.lock:
            return {
                "station": e.get("station"),
                "version": __version__,
                "applied": e.get("cloud_revision"),
                "local_pause": e.get("local_pause"),
                "desktop": self.screen if e.now() - self.observed < 20 else "closed",
                "waiting": e.sql("SELECT count(*) FROM pending").fetchone()[0],
                "previews": e.sql("SELECT count(*) FROM tasks WHERE status='preview'").fetchone()[
                    0
                ],
                "error": self.error,
            }

    def details(self):
        e = self.engine
        with e.lock:
            return {
                **self.status(),
                "paused": e.get("paused"),
                "cloud_pause": e.get("cloud_pause"),
                "minutes": e.get("timeout"),
                "sync": self.state,
                "last": self.last,
                "takeover": "G-C" in e.get("takeover"),
                "deadline": e.sql("SELECT coalesce(max(deadline),0) FROM pending").fetchone()[0],
                "wait_revision": e.get("wait_revision"),
            }

    def pair(self, code):
        if not re.fullmatch("[A-F0-9]{16}", code):
            raise ValueError("请核对配对码")
        with self.guard:
            if self.path.exists() and self.state != "已吊销":
                raise ValueError("已配对，请先在网站吊销")
            try:
                protected(b"test")
                reply = self.client.post(
                    ENDPOINT + "pair", json={"code": code, "station": self.status()["station"]}
                )
                reply.raise_for_status()
                token = reply.json()["token"]
                if not re.fullmatch(r"[a-zA-Z0-9_-]{48}", token):
                    raise ValueError("无效的配对响应")
                temp = self.path.with_suffix(".tmp")
                temp.write_bytes(protected(token.encode("ascii")))
                temp.replace(self.path)
                self.state = "正在同步"
            except (httpx.HTTPError, OSError, KeyError) as err:
                raise ValueError("配对失败，请检查网站连接、配对码和授权状态") from err

    def poll(self):
        if not self.path.exists() or self.state == "已吊销":
            return
        with self.guard:
            try:
                key = protected(self.path.read_bytes(), True).decode("ascii")
                state = self.status()
                r = self.client.post(
                    ENDPOINT + "sync", headers={"Authorization": "Bearer " + key}, json=state
                )
                if r.status_code == 401:
                    self.state = "已吊销"
                    return
                r.raise_for_status()
                data = r.json()
                apply_rule(self.engine, data)
                self.last = self.engine.now()
                self.state = "已连接"
                self.error = ""
            except (ValueError, KeyError, TypeError):
                self.state = "规则被拒绝"
                self.error = "invalid"
            except httpx.HTTPError:
                self.state = "连接中断"
            except (OSError, sqlite3.Error):
                self.state = "本机存储异常"
                self.error = "storage"

    async def run(self):
        try:
            while True:
                await asyncio.to_thread(self.poll)
                await asyncio.sleep(15 if self.state == "连接中断" else 5)
        finally:
            self.client.close()
