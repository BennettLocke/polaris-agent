import json
import sqlite3
import subprocess
import sys

import pytest

from polaris.engine import Polaris
from polaris.fixtures import ORDER
from polaris.tools import ROOT


def test_local_health_check(tmp_path):
    check = subprocess.run(
        [sys.executable, "-m", "polaris.selfcheck"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert check.returncode == 0, check.stderr
    assert json.loads(check.stdout)["offline"] is True


def test_health_failure_keeps_previous(tmp_path):
    import station

    home = tmp_path / "B"
    home.mkdir()
    first = "a" * 40
    second = "b" * 40
    station.switch(home, first, lambda: True)
    with pytest.raises(RuntimeError):
        station.switch(home, second, lambda: False)
    assert station.current(home)["active"] == first
    station.switch(home, second, lambda: True)
    assert station.current(home)["previous"] == first
    station.switch(home, first, lambda: True)
    assert station.current(home)["active"] == first


def test_refuse_while_live(tmp_path):
    import station

    data = tmp_path / "data"
    data.mkdir()
    con = sqlite3.connect(data / "instance.sqlite3", timeout=0)
    con.execute("BEGIN EXCLUSIVE")
    try:
        with pytest.raises(RuntimeError), station.stopped(data):
            pytest.fail("accepted running station")
    finally:
        con.close()


def test_offline_backup_does_not_change_queue(tmp_path):
    import station

    d = tmp_path / "data"
    a = Polaris(d)
    a.dispatch("purchase.required", "e", ORDER)
    a.begin_send(1)
    a.close()
    with pytest.raises(RuntimeError):
        station.snapshot(d, "a" * 40)
    with sqlite3.connect(d / "polaris.sqlite3") as db:
        assert db.execute("SELECT status FROM tasks WHERE id=1").fetchone()[0] == "sending"
        db.execute("UPDATE tasks SET status='review' WHERE id=1")
    file = station.snapshot(d, "a" * 40)
    assert json.loads(file.with_suffix(".json").read_text("utf-8"))["commit"] == "a" * 40
    Polaris.restore(file, tmp_path / "restore")
    restored = Polaris(tmp_path / "restore")
    assert restored.state()["paused"]
    restored.close()


def test_refuse_non_sha_and_local_overrides(tmp_path):
    import station

    with pytest.raises(ValueError):
        station.switch(tmp_path, "../branch", lambda: True)
    with pytest.raises(ValueError):
        station.switch(tmp_path, "main", lambda: True)


def test_doctor_produces_no_credentials(monkeypatch, tmp_path):
    import station

    monkeypatch.setenv("MIMO_API_KEY", "xxx-sample-only")
    status = station.doctor(tmp_path)
    assert status["git"] and status["python"] and "xxx-sample-only" not in str(status)
