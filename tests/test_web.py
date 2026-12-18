import pytest
from fastapi.testclient import TestClient

from polaris.web import create_app

HEADERS = {"X-Polaris": "1"}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1", headers=HEADERS) as http:
        yield http


def test_access_and_single_instance(client, tmp_path):
    assert client.get("/").status_code == 200
    assert client.get("/api/state", headers={"host": "other.example"}).status_code == 400
    assert (
        client.post("/api/demo/order", headers={"origin": "https://bad.example"}).status_code == 403
    )
    assert client.post("/api/demo/order", headers={"X-Polaris": "0"}).status_code == 403
    assert client.post("/api/demo/unknown").status_code == 404
    with pytest.raises(RuntimeError, match="已运行"), TestClient(create_app(tmp_path)):
        pass


def test_roles(monkeypatch, tmp_path):
    monkeypatch.setenv("POLARIS_ADMIN_TOKEN", "test-operator")
    monkeypatch.setenv("POLARIS_VIEW_TOKEN", "test-viewer")
    with TestClient(create_app(tmp_path), base_url="http://localhost", headers=HEADERS) as c:
        assert c.get("/api/state").status_code == 401
        c.headers["authorization"] = "Bearer test-viewer"
        assert c.get("/api/state").json()["role"] == "viewer"
        assert c.post("/api/demo/order").status_code == 403
        c.headers["authorization"] = "Bearer test-operator"
        assert c.post("/api/demo/order").status_code == 200


def test_demo_controls(client):
    for _ in range(2):
        assert client.post("/api/demo/order").is_success
    tasks = client.get("/api/state").json()["tasks"]
    assert len(tasks) == 2
    url = f"/api/tasks/{tasks[0]['id']}/approve"
    assert client.post(url).is_success
    assert client.post(url).status_code == 409
    assert client.post("/api/demo/customer").is_success
    assert client.post("/api/demo/advance").is_success
    assert client.get("/api/state").json()["tasks"][0]["skill"] == "group_timeout_reply"
    assert client.post("/api/settings/timeout", json={"minutes": 0}).status_code == 422
    assert client.post("/api/settings/timeout", json={"minutes": 7}).is_success
    assert client.post(
        "/api/settings/enable", json={"skill": "stock_warning", "active": True}
    ).is_success
    assert client.post(
        "/api/settings/digest", json={"at": "01:45", "target": "MANAGEMENT"}
    ).is_success
    assert client.post("/api/demo/daily").is_success
    assert client.get("/api/state").json()["tasks"][0]["target"] == "MANAGEMENT"
    assert client.post("/api/settings/pause", json={"active": True}).is_success
    assert client.post("/api/demo/greeting").status_code == 409
    assert client.post("/api/backup").is_success
    assert "text" not in client.get("/api/diagnostic").text


def test_isolation(client, tmp_path):
    client.post("/api/demo/order")
    with TestClient(create_app(tmp_path / "debug"), base_url="http://localhost") as c:
        first = client.get("/api/state").json()
        second = c.get("/api/state").json()
        assert first["station"] != second["station"]
        assert not second["tasks"] and len(first["tasks"]) == 2
