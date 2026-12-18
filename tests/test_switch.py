from types import SimpleNamespace

import pytest

import station
from desktop.updater import Supervisor, write_json

OLD = "1" * 40
NEW = "2" * 40


@pytest.fixture
def rig(tmp_path, monkeypatch):
    data = tmp_path / "station" / "data"
    data.mkdir(parents=True)
    write_json(data.parent / "active.json", {"active": OLD, "previous": None})
    s = Supervisor(tmp_path, "abcd1234", None, None)
    s.child = SimpleNamespace(poll=lambda: None)
    events = []
    monkeypatch.setattr(s, "prepare", lambda cmd: events.append("verified"))
    monkeypatch.setattr(s, "health", lambda sha, *args, **kw: events.append(sha))
    monkeypatch.setattr(s, "stop", lambda: events.append("stop"))
    monkeypatch.setattr(s, "launch", lambda: events.append("start"))
    monkeypatch.setattr(s, "report", lambda: None)
    monkeypatch.setattr(s, "preflight", lambda snap, cmd: events.append("tested"))
    monkeypatch.setattr(station, "snapshot", lambda *args: tmp_path / "backup.db")
    command = {
        "job": "f" * 32,
        "origin": OLD,
        "action": "update",
        "manifest": {"build": NEW, "version": "0.5.0"},
    }
    return s, command, events


def test_success_and_duplicate(rig):
    s, cmd, events = rig
    s.execute(cmd)
    assert station.current(s.home) == {"active": NEW, "previous": OLD}
    assert s.record["phase"] == "done"
    s.execute(cmd)
    assert events.count("stop") == 1


def test_health_failure_reverts(rig, monkeypatch):
    s, cmd, events = rig

    def health(build, *args, **kwargs):
        if build == NEW:
            raise RuntimeError()
        events.append(build)

    monkeypatch.setattr(s, "health", health)
    s.execute(cmd)
    assert station.current(s.home)["active"] == OLD
    assert events[-1] == OLD and s.record["phase"] == "reverted"


def test_invalid_download_does_not_stop(rig, monkeypatch):
    s, cmd, events = rig
    monkeypatch.setattr(s, "prepare", lambda cmd: (_ for _ in ()).throw(ValueError()))
    s.execute(cmd)
    assert "stop" not in events and s.record["phase"] == "failed"
    assert station.current(s.home)["active"] == OLD


def test_crash_between_switch_and_health(rig):
    s, cmd, _events = rig
    before = station.current(s.home)
    write_json(s.journal, {"before": before, "phase": "switching", "job": cmd["job"], "reason": ""})
    station.switch(s.home, NEW, lambda: True)
    s.recover()
    assert station.current(s.home) == before
    assert s.record["phase"] == "reverted" and s.record["reason"] == "interrupted"
