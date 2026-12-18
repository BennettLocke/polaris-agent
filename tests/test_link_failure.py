import os

import httpx
import pytest

from polaris.cloud import Link, protected
from polaris.engine import Polaris
from polaris.fixtures import question


@pytest.mark.skipif(os.name != "nt", reason="Windows DPAPI required")
def test_simulated_outage_reconnect_and_revocation(tmp_path):
    p = Polaris(tmp_path)
    link = Link(p)
    link.path.write_bytes(protected(b"local-fixture"))
    published = {"revision": 1, "minutes": 5, "paused": False}
    calls = []

    def transport(req):
        calls.append(req.url.path)
        assert req.url.path == "/api/polaris-agent/sync"
        assert "红色" not in req.content.decode()
        if len(calls) == 2:
            raise httpx.ConnectError("offline")
        if len(calls) == 5:
            return httpx.Response(401)
        return httpx.Response(200, json=published)

    link.client.close()
    link.client = httpx.Client(transport=httpx.MockTransport(transport))
    try:
        link.poll()
        p.dispatch("customer.message", "m1", question())
        wait = p.state()["pending"]
        link.poll()
        assert link.state == "连接中断" and wait == p.state()["pending"]
        published.update(revision=2, minutes=0)
        link.poll()
        assert link.error == "invalid" and p.get("timeout") == 5
        published.update(minutes=3)
        link.poll()
        assert link.state == "已连接" and p.get("timeout") == 3 and p.state()["pending"] == wait
        link.poll()
        assert link.state == "已吊销"
        link.poll()
        assert len(calls) == 5
    finally:
        p.close()
        link.client.close()
