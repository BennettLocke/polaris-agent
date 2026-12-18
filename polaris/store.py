import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from .tools import SimulationTools

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, kind TEXT, digest TEXT, reason TEXT, created INTEGER);
CREATE TABLE IF NOT EXISTS orders (id TEXT PRIMARY KEY, revision INTEGER, digest TEXT, cancelled INTEGER);
CREATE TABLE IF NOT EXISTS pending (room TEXT PRIMARY KEY, deadline INTEGER, source TEXT, risky INTEGER);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY, event TEXT, skill TEXT, version TEXT,
    target TEXT, text TEXT, status TEXT, reason TEXT, created INTEGER,
    order_id TEXT, supplier TEXT, evidence TEXT
);
CREATE TABLE IF NOT EXISTS receipts (task INTEGER PRIMARY KEY REFERENCES tasks(id), checked INTEGER);
CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, created INTEGER, action TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS tasks_by_status ON tasks(status);
PRAGMA user_version=1;
"""
INTERNAL = {"INTERNAL": "采购协作群", "MANAGEMENT": "内部管理群"}
BINDINGS = {"A": "G-A", "B": "G-B"}
TARGETS = {
    "G-A": "甲厂 · 进货群",
    "G-B": "乙厂 · 进货群",
    "G-C": "客户咨询群",
    "QN-1": "千牛 · 买家 01",
    **INTERNAL,
}


class Store:
    def __init__(self, root: Path, now=time.time):
        self.tools = SimulationTools()
        self.now = lambda: int(now())
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(
            self.root / "polaris.sqlite3", check_same_thread=False, isolation_level=None
        )
        self.db.row_factory = sqlite3.Row
        self.sql = self.db.execute
        if self.sql("pragma user_version").fetchone()[0] not in (0, 1):
            raise ValueError("不支持的数据库版本")
        self.sql("pragma journal_mode=WAL")
        self.sql("pragma foreign_keys=ON")
        self.db.executescript(SCHEMA)
        with self.transaction():
            settings = {
                "paused": False,
                "takeover": [],
                "timeout": 5,
                "digest": {"time": "17:30", "target": "INTERNAL"},
                "previous": None,
                "bindings": BINDINGS,
                "station": uuid4().hex[:8],
                "enabled": {},
            }
            for key, value in settings.items():
                self.sql("INSERT OR IGNORE INTO settings VALUES (?,?)", (key, json.dumps(value)))
            enabled = self.get("enabled")
            for name, skill in self.tools.skills.items():
                enabled.setdefault(name, skill.enabled)
            self.put("enabled", enabled)
            count = self.sql(
                "UPDATE tasks SET status='review',reason='中断后结果未知，请核对回执' WHERE status='sending'"
            ).rowcount
            self.log("启动演练", f"中断待核对 {count} 项")

    @contextmanager
    def transaction(self):
        with self.lock:
            self.sql("BEGIN IMMEDIATE")
            try:
                yield
                self.db.commit()
            except BaseException:
                self.db.rollback()
                raise

    def close(self):
        with self.lock:
            self.db.close()

    def get(self, name):
        return json.loads(self.sql("SELECT value FROM settings WHERE key=?", (name,)).fetchone()[0])

    def put(self, name, value):
        self.sql("UPDATE settings SET value=? WHERE key=?", (json.dumps(value), name))

    def rows(self, statement, args=()):
        return [dict(row) for row in self.sql(statement, args)]

    def log(self, action, detail):
        self.sql(
            "INSERT INTO audit(created,action,detail) VALUES (?,?,?)", (self.now(), action, detail)
        )

    def state(self):
        with self.lock:
            config = {r["key"]: json.loads(r["value"]) for r in self.sql("SELECT * FROM settings")}
            return {
                **config,
                "environment": "simulation",
                "now": self.now(),
                "tasks": self.rows(
                    "SELECT t.*,r.checked FROM tasks t LEFT JOIN receipts r ON t.id=r.task ORDER BY t.id DESC"
                ),
                "pending": self.rows("SELECT room, deadline FROM pending"),
                "audit": self.rows("SELECT * FROM audit ORDER BY id DESC LIMIT 50"),
                "outbox_count": self.sql("SELECT count(*) FROM receipts").fetchone()[0],
                "skills": [s.model_dump() for s in self.tools.skills.values()],
                "targets": TARGETS,
                "internal": INTERNAL,
            }

    def backup(self, directory):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        file = directory / f"snapshot-{self.now()}-{uuid4().hex[:8]}.sqlite3"
        with self.lock:
            target = sqlite3.connect(file)
            try:
                self.db.backup(target)
                if target.execute("pragma integrity_check").fetchone()[0] != "ok":
                    raise ValueError("备份校验失败")
            finally:
                target.close()
            self.log("备份已校验", file.name)
        return file

    @staticmethod
    def restore(file, destination):
        # Refuse existing directories, including active stores.
        dest = Path(destination)
        if dest.exists() or not Path(file).is_file():
            raise ValueError("请选择有效的快照和全新的恢复目录")
        dest.mkdir(parents=True)
        source = sqlite3.connect(Path(file).resolve().as_uri() + "?mode=ro", uri=True)
        backup = sqlite3.connect(dest / "polaris.sqlite3")
        try:
            if (
                source.execute("pragma user_version").fetchone()[0] != 1
                or source.execute("pragma integrity_check").fetchone()[0] != "ok"
            ):
                raise ValueError("快照无效")
            source.backup(backup)
            with backup:
                backup.execute("UPDATE settings SET value='true' WHERE key='paused'")
                backup.execute(
                    "UPDATE settings SET value=? WHERE key='station'",
                    (json.dumps(uuid4().hex[:8]),),
                )
                backup.execute("DELETE FROM pending")
                backup.execute(
                    "UPDATE tasks SET status='review',reason='从备份恢复，请重新核对' WHERE status IN ('preview','sending')"
                )
        finally:
            source.close()
            backup.close()
