"""Test the sealed lab offline. Use a separate clock, fixtures and no SSH."""

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from desktop.lab16 import faults, soak


def test_fault_probes():
    checks = faults.synthetic()
    assert len(checks) == 21 and all(checks.values())


def test_slots():
    rows = soak.audit(faults.evidence())
    assert [row["n"] for row in rows] == list(range(8, 38))
    for group in (1, 2, 3):
        for route in ("list", "search"):
            assert sum(row["group"] == group and row["route"] == route for row in rows) == 5
    assert all(row["gap"] == 30 for row in rows[1:])


@pytest.mark.parametrize(
    "broken",
    [
        {"events": None},
        {"verified": -1},
        {"pending": "false"},
        {"verified": 29.0},
        {"verified": 1, "events": [None, None]},
        {"verified": 0, "pending": True, "events": ["08-a-attempt 2026-12-20T16:01:00"]},
    ],
)
def test_audit_rejects_invalid(broken):
    with pytest.raises(ValueError):
        soak.audit(broken)


@pytest.fixture
def rig(tmp_path, monkeypatch):
    monkeypatch.setattr(soak, "RUN", tmp_path)
    monkeypatch.setattr(soak, "RESULT", tmp_path)
    monkeypatch.setattr(soak, "STAGES", (10, 20, 30, 40, 50))
    clock = SimpleNamespace(n=0, active=True, broken=False, leave=False)
    t0 = datetime(2026, 1, 1, tzinfo=UTC).timestamp()

    def tick(seconds):
        clock.n += seconds
        now = datetime.fromtimestamp(t0 + clock.n, UTC).isoformat()
        soak.put(
            tmp_path / "health.json",
            {
                "at": now,
                "armed": True,
                "worker": 20,
                "pid": 10,
                "mode": "passive",
                "phase": "running",
                "session": "one" if not clock.leave else "two",
                "version": "test",
            },
        )
        soak.put(
            tmp_path / "progress.json",
            dict(faults.evidence(), pid=20 if clock.active else 21, phase="passive-ok", at=now),
        )

    def step(seconds):
        if clock.broken:
            clock.active = False
        tick(seconds)

    tick(0)
    monkeypatch.setattr(
        soak,
        "time",
        SimpleNamespace(time=lambda: t0 + clock.n, monotonic=lambda: clock.n, sleep=step),
    )
    monkeypatch.setattr(soak, "runjob", lambda index: {"exact": 10, "total": 10, "rules": 200})
    files = {
        "rules": {
            "done": True,
            "rules": {"total": 10000, "passed": 10000},
            "archive": {str(i): True for i in range(13)},
            "baseline": 300,
        },
        "ocr": {"done": True, "total": 2000, "exact": 1991},
        "bubbles": {"done": True, "total": 200, "passed": 200, "exact": 200},
        "corrected": {"done": True, "total": 2000, "exact": 2000},
        "faults": {
            "done": True,
            "failed": [],
            "tests": 117,
            "faults": 25,
            "checks": {str(i): True for i in range(25)},
        },
    }
    for k, v in files.items():
        soak.put(tmp_path / (k + ".json"), v)
    return clock


def test_advance_all_stages_on_fake_clock(rig, tmp_path):
    assert soak.run(10) == 0
    assert soak.load(tmp_path / "soak.json")["state"] == "finished"
    for i, seconds in enumerate(soak.STAGES):
        s = soak.load(tmp_path / f"stage-{i}.json")
        assert s["elapsed"] == seconds and s["state"] == "passed"
    assert rig.n == 150


@pytest.mark.parametrize("missing", ["rules", "ocr", "corrected", "faults", "bubbles"])
def test_incomplete_results_block_soak(rig, tmp_path, missing):
    (tmp_path / (missing + ".json")).write_text("{", "utf8")
    assert soak.run(10) == 4
    assert soak.load(tmp_path / "soak.json")["state"] == "blocked"


def test_wrong_process_never_qualifies(rig, tmp_path):
    assert soak.run(11) == 3
    assert rig.n == 45 and soak.load(tmp_path / "soak.json")["active"] == 0


def test_resume_starts_interrupted_stage_again(rig, tmp_path):
    soak.put(tmp_path / "soak.json", {"state": "active", "active": 25, "stage": 1, "elapsed": 15})
    rig.broken = True
    assert soak.run(10) == 3
    snap = soak.load(tmp_path / "soak.json")
    assert snap["active"] == 10 and snap["elapsed"] == 0 and snap["interruptions"] == 1


def test_replay_disagreement_rejects_stage(rig, tmp_path, monkeypatch):
    monkeypatch.setattr(soak, "runjob", lambda index: {"exact": 9, "total": 10, "rules": 200})
    assert soak.run(10) == 7
    assert soak.load(tmp_path / "soak.json")["reason"] == "stage-quality"
