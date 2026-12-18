import hashlib
import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from . import __version__
from .tools import SimulationTools

SCHEMA_VERSION = 2


def file_digest(path):
    with Path(path).open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


SCHEMA = """
BEGIN IMMEDIATE;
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
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY, trace TEXT NOT NULL UNIQUE, kind TEXT, digest TEXT,
    payload TEXT, room TEXT, channel TEXT, created INTEGER, status TEXT, attempts INTEGER DEFAULT 0,
    due INTEGER, error TEXT DEFAULT '', versions TEXT, source TEXT, actor TEXT
);
CREATE INDEX IF NOT EXISTS jobs_due ON jobs(status,due);
CREATE TABLE IF NOT EXISTS steps (
    job TEXT, seq INTEGER PRIMARY KEY, phase TEXT, stamp INTEGER, detail TEXT
);
CREATE TABLE IF NOT EXISTS approvals (task INTEGER PRIMARY KEY, fingerprint TEXT, stamp INTEGER);
CREATE TABLE IF NOT EXISTS clicks (task INTEGER PRIMARY KEY, fingerprint TEXT, stamp INTEGER);
CREATE TABLE IF NOT EXISTS metrics (job TEXT PRIMARY KEY, provider TEXT, model TEXT, elapsed_ms INTEGER,
    outcome TEXT, input_tokens INTEGER, output_tokens INTEGER, cost REAL);
PRAGMA user_version=2;
COMMIT;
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
    def __init__(self, root: Path, now=time.time, inventory_provider=None):
        self.tools = SimulationTools(Path(root) / "local-skills", inventory_provider)
        self.now = lambda: int(now())
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(
            self.root / "polaris.sqlite3", check_same_thread=False, isolation_level=None
        )
        self.db.row_factory = sqlite3.Row
        self.sql = self.db.execute
        version = self.sql("pragma user_version").fetchone()[0]
        if version not in (0, 1, SCHEMA_VERSION):
            self.db.close()
            raise ValueError("不支持的数据库版本")
        if version == 1:
            self.backup(self.root / "backups")
        self.sql("pragma journal_mode=WAL")
        self.sql("pragma foreign_keys=ON")
        self.db.executescript(SCHEMA)
        with self.transaction():
            settings = {
                "paused": False,
                "local_pause": False,
                "cloud_pause": False,
                "cloud_revision": 0,
                "wait_revision": 0,
                "channels": {"wecom": True, "qianniu": True},
                "mode": "assist",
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
            if self.get("paused") and not self.get("cloud_pause"):
                self.put("local_pause", True)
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
                    """SELECT t.*,r.checked,j.trace trace_id,j.channel,j.actor,j.source,
                    c.stamp clicked FROM tasks t LEFT JOIN receipts r ON t.id=r.task
                    LEFT JOIN clicks c ON t.id=c.task LEFT JOIN jobs j ON t.event=j.id WHERE t.status!='archived' ORDER BY t.id DESC"""
                ),
                "metrics": self.rows("SELECT * FROM metrics ORDER BY rowid DESC LIMIT 5"),
                "jobs": self.rows("""SELECT id,kind,trace,created,channel,status,attempts,due,error
                                      FROM jobs ORDER BY rowid DESC LIMIT 80"""),
                "queue": {
                    row["status"]: row["n"]
                    for row in self.sql("SELECT status,count(*) n FROM jobs GROUP BY status")
                },
                "pending": self.rows("SELECT room, deadline, ? AS revision FROM pending", (config["wait_revision"],)),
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
                info = {
                    "schema": target.execute("pragma user_version").fetchone()[0],
                    "version": __version__,
                    "station": self.get("station"),
                    "created": self.now(),
                    "tasks": target.execute("select count(*) from tasks").fetchone()[0],
                    "receipts": target.execute("select count(*) from receipts").fetchone()[0],
                }
            finally:
                target.close()
            info["sha256"] = file_digest(file)
            file.with_suffix(".json").write_text(json.dumps(info, indent=2), "utf-8")
            self.log("备份已校验", file.name)
        return file

    @staticmethod
    def restore(file, destination):
        # Refuse existing directories, including active stores.
        dest = Path(destination)
        if dest.exists() or not Path(file).is_file():
            raise ValueError("请选择有效的快照和全新的恢复目录")
        metadata = Path(file).with_suffix(".json")
        if metadata.exists() and json.loads(metadata.read_text("utf-8"))["sha256"] != file_digest(
            file
        ):
            raise ValueError("快照校验失败")
        source = sqlite3.connect(Path(file).resolve().as_uri() + "?mode=ro", uri=True)
        backup = None
        try:
            version = source.execute("pragma user_version").fetchone()[0]
            if (
                version not in (1, SCHEMA_VERSION)
                or (version == 2 and not metadata.exists())
                or source.execute("pragma integrity_check").fetchone()[0] != "ok"
            ):
                raise ValueError("快照无效")
            dest.mkdir(parents=True)
            backup = sqlite3.connect(dest / "polaris.sqlite3")
            source.backup(backup)
            with backup:
                backup.execute("UPDATE settings SET value='true' WHERE key='paused'")
                backup.execute("UPDATE settings SET value='true' WHERE key='local_pause'")
                backup.execute(
                    "UPDATE settings SET value=? WHERE key='station'",
                    (json.dumps(uuid4().hex[:8]),),
                )
                backup.execute("DELETE FROM pending")
                if version == 2:
                    backup.execute(
                        "UPDATE jobs SET status='stopped' WHERE status IN ('queued','retry')"
                    )
                    backup.execute(
                        "UPDATE settings SET value=? WHERE key='mode'", (json.dumps("assist"),)
                    )
                backup.execute(
                    "UPDATE tasks SET status='review',reason='从备份恢复，请重新核对' WHERE status IN ('preview','sending')"
                )
        finally:
            source.close()
            if backup:
                backup.close()
