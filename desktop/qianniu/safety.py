"""Local planning only. No desktop or network access."""

import hashlib
import json
import random
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol


class ReplyGenerator(Protocol):
    def generate(self, buyer: str) -> str: ...


class ReplyPool:
    def __init__(self, replies: tuple[str, ...]):
        self.replies = replies
        self.index = 0

    def generate(self, buyer: str) -> str:
        reply = self.replies[self.index % len(self.replies)]
        self.index += 1
        return reply


class GatewayContract:
    """Phase two server-side request shape only. No transport or credentials."""

    method = "POST"
    path = "/api/channel/inbound"

    @staticmethod
    def payload(chat_id: str, sender_id: str, sender_name: str, content: str) -> dict:
        return {
            "channel": "qianniu_desktop",
            "policy": "qianniu_cs",
            "chat_id": chat_id,
            "sender_id": sender_id,
            "sender_name": sender_name,
            "content": content,
        }


@dataclass(frozen=True)
class Config:
    enabled: bool = False
    dry_run: bool = True
    allow_buyers: tuple[str, ...] = ()
    transfer_target: str = ""
    cooldown_seconds: int = 7200
    replies: tuple[str, ...] = (
        "您好，收到您的消息了，请稍等。",
        "您好，您可以先说一下具体需求。",
        "您好，很高兴为您服务，请问需要什么帮助？",
    )

    popup_guard_enabled: bool = False
    popup_guard_dry_run: bool = True

    def __post_init__(self):
        if type(self.popup_guard_enabled) is not bool or type(self.popup_guard_dry_run) is not bool:
            raise ValueError("expected boolean popup guard switch")
        if type(self.enabled) is not bool or type(self.dry_run) is not bool:
            raise ValueError("expected boolean switches")
        if not isinstance(self.transfer_target, str):
            raise ValueError("invalid transfer target")
        if type(self.cooldown_seconds) is not int or self.cooldown_seconds <= 0:
            raise ValueError("invalid cooldown")
        for items in (self.allow_buyers, self.replies):
            if not isinstance(items, (list, tuple)) or any(
                not isinstance(s, str) or not s.strip() for s in items
            ):
                raise ValueError("expected nonempty strings")
        if not 3 <= len(self.replies) <= 5 or len(set(self.replies)) != len(self.replies):
            raise ValueError("expected 3-5 distinct replies")
        object.__setattr__(self, "allow_buyers", tuple(self.allow_buyers))
        object.__setattr__(self, "replies", tuple(self.replies))


class Ledger:
    def __init__(self, path: Path, clock: Callable[[], float] = time.time):
        self.path = path
        self.clock = clock

    def reserve_round(self, shop, buyer, round_id, seconds: int = 7200):
        key = hashlib.sha256(json.dumps([shop, buyer, round_id]).encode()).hexdigest()
        slot = hashlib.sha256(buyer.encode()).hexdigest()
        with closing(sqlite3.connect(self.path, timeout=1)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS slots (id TEXT PRIMARY KEY, expiry REAL)")
            db.execute("""CREATE TABLE IF NOT EXISTS receptions (
                id TEXT PRIMARY KEY, started REAL, result TEXT, delivered INTEGER DEFAULT 0)""")
            now = self.clock()
            db.execute("DELETE FROM slots WHERE expiry <= ?", (now,))
            if db.execute("SELECT 1 FROM slots WHERE id=? AND expiry>?", (slot, now)).fetchone():
                return None
            if not db.execute("INSERT OR IGNORE INTO receptions(id,started) VALUES (?,?)",
                              (key, now)).rowcount:
                return None
            db.execute("INSERT OR REPLACE INTO slots VALUES (?,?)", (slot, now + seconds))
            return key

    def reserve(self, buyer: str, seconds: int) -> bool:
        # A failed attempt consumes its slot. Never retry an ambiguous delivery.
        with closing(sqlite3.connect(self.path, timeout=1)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS slots (id TEXT PRIMARY KEY, expiry REAL)")
            now = self.clock()
            db.execute("DELETE FROM slots WHERE expiry <= ?", (now,))
            key = hashlib.sha256(buyer.encode()).hexdigest()
            return (
                db.execute(
                    "INSERT OR IGNORE INTO slots VALUES (?, ?)", (key, now + seconds)
                ).rowcount
                == 1
            )


@dataclass(frozen=True)
class Plan:
    buyer: str
    reply: str
    ready_at: float
    dry_run: bool
    delay_seconds: float


Event = Literal["ok", "error", "slider", "security_popup", "offline"]


class FirstReply:
    """Single event loop. Report safety events even while waiting for ready_at."""

    def __init__(
        self,
        config: Config,
        ledger: Ledger,
        alert: Callable[[dict], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
        generator: ReplyGenerator | None = None,
    ):
        self.config = config
        self.ledger = ledger
        self.alert = alert
        self.clock = clock
        self.halted = False
        self.failures = 0
        self.generator = generator or ReplyPool(config.replies)

    def observe(self, event: Event):
        if self.halted:
            return
        if event == "ok":
            self.failures = 0
            return
        if event == "error":
            self.failures += 1
            if self.failures < 3:
                return
        self.halted = True
        if self.alert:
            self.alert(
                {
                    "source": "qianniu",
                    "event": "first_reply_halted",
                    "reason": event
                    if event in ("slider", "security_popup", "offline")
                    else "errors",
                    "consecutive_failures": self.failures,
                    "halted": True,
                }
            )

    def allowed(self, buyer: str) -> bool:
        c = self.config
        return c.enabled and not self.halted and bool(buyer.strip()) and buyer in c.allow_buyers

    def plan(self, buyer: str) -> Plan | None:
        if not self.allowed(buyer):
            return None
        delay = random.uniform(3, 8)
        reply = self.generator.generate(buyer)
        return Plan(buyer, reply, self.clock() + delay, self.config.dry_run, delay)

    def reserve(self, plan: Plan, current_buyer: str) -> bool:
        if (
            plan.dry_run
            or self.config.dry_run
            or not self.allowed(current_buyer)
            or plan.buyer != current_buyer
            or self.clock() < plan.ready_at
        ):
            return False
        try:
            return self.ledger.reserve(current_buyer, self.config.cooldown_seconds)
        except sqlite3.Error:
            self.observe("error")
            return False
