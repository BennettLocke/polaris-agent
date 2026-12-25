import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from desktop.qianniu.observe import MUTEX, Observer
from desktop.qianniu.safety import Config, FirstReply, Ledger


def test_default_and_observe_only(tmp_path):
    path = tmp_path / "slots.db"
    assert FirstReply(Config(), Ledger(path)).plan("test") is None
    observer = FirstReply(
        Config(enabled=True, allow_buyers=["test"]), Ledger(path), clock=lambda: 0
    )
    plan = observer.plan("test")
    observer.clock = lambda: 10
    assert plan.dry_run and not observer.reserve(plan, "test")
    assert not path.exists()


@pytest.mark.parametrize(
    "bad",
    [
        {"enabled": "false"},
        {"dry_run": 0},
        {"allow_buyers": "boss"},
        {"allow_buyers": [""]},
        {"replies": ["a", "b"]},
        {"cooldown_seconds": 0},
    ],
)
def test_invalid_config(bad):
    with pytest.raises(ValueError):
        Config(**bad)


def test_exact_allowlist_for_normalized_ocr_buyer(tmp_path):
    engine = FirstReply(Config(enabled=True, allow_buyers=["茶沁茗苑"]), Ledger(tmp_path / "db"))
    assert engine.allowed("茶沁茗苑")
    for buyer in ["尧心茗苑", "茶沁茗", "茶沁茗苑1", "茶沁茗园", "茶 沁 茗 苑"]:
        assert not engine.allowed(buyer)

    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"enabled": True, "dry_run": True, "allow_buyers": ["茶沁茗苑"]}), encoding="utf-8")
    events = []
    observer = Observer(Ledger(tmp_path / "obs.db"), events.append)
    frame = {
        "layout": "separate",
        "mutex": MUTEX,
        "reason": None,
        "matched": 1,
        "rows": [
            {"x": 111, "y": 284, "buyer": "尧心茗苑"},
            {"x": 111, "y": 340, "buyer": "茶沁茗苑"},
        ],
    }
    observer.tick(cfg, lambda: frame)
    assert [e["decision"] for e in events] == ["not_allowed", "would_reply"]


def test_allowlist_delay_rotation_and_final_checks(tmp_path):
    config = Config(enabled=True, dry_run=False, allow_buyers=["boss", "other"])
    engine = FirstReply(config, Ledger(tmp_path / "slots.db"), clock=lambda: 0)
    assert engine.plan("bos") is None and engine.plan("") is None
    plans = [engine.plan("boss") for _ in range(4)]
    assert all(3 <= p.ready_at <= 8 for p in plans)
    assert tuple(p.reply for p in plans) == config.replies + config.replies[:1]
    assert not engine.reserve(plans[0], "boss")
    engine.clock = lambda: 10
    assert not engine.reserve(plans[0], "other")
    assert engine.reserve(plans[0], "boss")
    assert not engine.reserve(plans[1], "boss")


def test_concurrent_persistence_expiry_and_cleanup(tmp_path):
    now = 10
    path = tmp_path / "slots.db"

    def claim(buyer):
        return Ledger(path, lambda: now).reserve(buyer, Config().cooldown_seconds)

    with ThreadPoolExecutor(max_workers=6) as executor:
        assert sum(executor.map(claim, ["buyer1"] * 6)) == 1
    assert claim("buyer2")
    now += 7199
    assert not claim("buyer1")
    now += 1
    assert claim("buyer1")
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM slots").fetchone() == (1,)
    assert b"buyer1" not in path.read_bytes()


@pytest.mark.parametrize("event", ["slider", "security_popup", "offline", "error"])
def test_halt_latches_and_invalidates_pending_plan(tmp_path, event):
    alerts = []
    engine = FirstReply(
        Config(True, False, ["boss"]), Ledger(tmp_path / "db"), alerts.append, lambda: 0
    )
    plan = engine.plan("boss")
    engine.clock = lambda: 10
    if event == "error":
        for item in ["error", "error", "ok", "error", "error"]:
            engine.observe(item)
            assert not engine.halted and not alerts
    engine.observe(event)
    engine.observe("ok")
    engine.observe("offline")
    assert engine.halted and not engine.reserve(plan, "boss") and engine.plan("boss") is None
    assert alerts == [
        {
            "source": "qianniu",
            "event": "first_reply_halted",
            "halted": True,
            "reason": "errors" if event == "error" else event,
            "consecutive_failures": 3 if event == "error" else 0,
        }
    ]


def test_corrupt_storage_fails_closed(tmp_path):
    path = tmp_path / "db"
    path.write_bytes(b"not a database")
    engine = FirstReply(Config(True, False, ["boss"]), Ledger(path), clock=lambda: 0)
    plan = engine.plan("boss")
    engine.clock = lambda: 10
    for _ in range(3):
        assert not engine.reserve(plan, "boss")
    assert engine.halted
    assert path.read_bytes() == b"not a database"
