import json
import shutil

import pytest
from fastapi.testclient import TestClient

from polaris.engine import Polaris
from polaris.tools import ROOT
from polaris.web import create_app


@pytest.fixture
def c(tmp_path):
    with TestClient(
        create_app(tmp_path), base_url="http://localhost", headers={"X-Polaris": "1"}
    ) as client:
        yield client


def test_diagnostic_and_trace(c):
    assert c.post("/api/demo/fault").is_success
    task = c.get("/api/state").json()["tasks"][0]
    assert task["status"] == "review"
    diag = c.get("/api/diagnostic").json()
    assert diag["heartbeat"] and diag["schema"] == 2
    assert diag["desktop"] == "disconnected"
    assert diag["errors"][0]["code"] == "timeout"
    assert "查故障商品" not in json.dumps(diag, ensure_ascii=False)
    trace = c.get(f"/api/tasks/{task['id']}/trace").json()
    assert "库存查询" in str(trace)
    assert trace["trace"] == task["trace_id"]


def test_channel_mode_and_resimulation(c):
    assert c.post("/api/settings/channel", json={"channel": "wecom", "active": False}).is_success
    c.post("/api/demo/customer")
    assert not c.get("/api/state").json()["pending"]
    assert c.post("/api/settings/mode", json={"mode": "observe"}).is_success
    c.post("/api/demo/greeting")
    assert c.post("/api/tasks/1/approve").status_code == 409
    assert c.post("/api/replay/1").json()["proposals"] == 1
    assert len(c.get("/api/state").json()["tasks"]) == 1


def test_isolated_reset_requires_confirmation_and_pause(c):
    c.post("/api/demo/order")
    assert c.post("/api/reset", json={"station": "wrong"}).status_code == 409
    station = c.get("/api/state").json()["station"]
    assert c.post("/api/reset", json={"station": station}).status_code == 409
    c.post("/api/settings/pause", json={"active": True})
    assert c.post("/api/reset", json={"station": station}).is_success
    state = c.get("/api/state").json()
    assert not state["tasks"] and state["station"] == station and state["paused"]


def test_redacted_viewer(tmp_path, monkeypatch):
    monkeypatch.setenv("POLARIS_ADMIN_TOKEN", "admin")
    monkeypatch.setenv("POLARIS_VIEW_TOKEN", "readonly")
    with TestClient(
        create_app(tmp_path),
        base_url="http://localhost",
        headers={"X-Polaris": "1", "Authorization": "Bearer admin"},
    ) as client:
        client.post("/api/demo/order")
        client.headers["Authorization"] = "Bearer readonly"
        assert "山水红盒" not in client.get("/api/state").text
        assert client.post("/api/reset", json={"station": "x"}).status_code == 403
        assert client.post("/api/backup").status_code == 403


def test_no_code_skill_install(tmp_path):
    package = tmp_path / "local-skills" / "management_copy"
    shutil.copytree(ROOT / "skills" / "internal_notify", package)
    manifest = package / "manifest.yaml"
    manifest.write_text(
        manifest.read_text("utf-8").replace("internal_notify", "management_copy"), "utf-8"
    )
    instance = Polaris(tmp_path)
    instance.enable("management_copy", True)
    instance.enable("internal_notify", True)
    instance.dispatch("sales.created", "event", {"order_id": "S-018"})
    tasks = instance.state()["tasks"]
    assert {t["skill"] for t in tasks} == {"management_copy", "internal_notify"}
    assert all(t["target"] == "INTERNAL" and "S-018" in t["text"] for t in tasks)
    assert not instance.state()["outbox_count"]


def test_local_pack_may_not_replace_builtin(tmp_path):
    shutil.copytree(
        ROOT / "skills" / "purchase_notify", tmp_path / "local-skills" / "purchase_notify"
    )
    with pytest.raises(ValueError):
        Polaris(tmp_path)


def test_replay_timer_cannot_be_forced_by_user(c):
    assert c.post("/api/demo/customer").is_success
    c.post("/api/demo/advance")
    assert c.post("/api/replay/1").json()["proposals"] == 1
