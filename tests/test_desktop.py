import os

import pytest
from fastapi.testclient import TestClient

from polaris.cloud import protected
from polaris.web import create_app


def test_desktop_permissions(tmp_path, monkeypatch):
    monkeypatch.setenv("POLARIS_DESKTOP_TOKEN", "d" * 48)
    monkeypatch.setenv("POLARIS_ADMIN_TOKEN", "a" * 48)
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1:8716") as c:
        h = {"Authorization": "Bearer " + "d" * 48, "X-Polaris": "1"}
        resp = c.post("/api/desktop", headers=h, json={"action": "ping", "value": "online"})
        assert resp.status_code == 200 and resp.json()["desktop"] == "online"
        assert c.post("/api/desktop", headers=h, json={"action": "pause", "value": True}).json()[
            "local_pause"
        ]
        assert c.post("/api/desktop", headers=h, json={"action": "reset"}).status_code == 400
        assert c.get("/api/state", headers=h).status_code == 403
        assert c.post("/api/demo/customer", headers=h, json={}).status_code == 403
        assert (
            c.post(
                "/api/desktop", headers={**h, "Origin": "http://wrong"}, json={"action": "ping"}
            ).status_code
            == 403
        )


@pytest.mark.skipif(os.name != "nt", reason="Windows only")
def test_protected():
    s = os.urandom(48)
    enc = protected(s)
    assert enc != s and protected(enc, True) == s
