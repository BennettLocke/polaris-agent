"""Offline Edge loopback, privacy projection and latest-only retry behavior."""

import json
import threading
import time
from http.client import HTTPConnection
from unittest.mock import Mock, patch

import pytest

from desktop.qianniu_edge_proto import receiver, uplink

NOW = 1798516800
MSG = {
    "filter": "fusion",
    "session": "12345678-1234-4abc-8abc-123456789abc",
    "state": "visible",
    "page": 1,
    "rows": [{"order": 9987, "sku": uplink.SPEC, "qty": 1, "printing": "unprinted"}],
}


def test_only_catalog_and_anonymous_codes():
    projected = uplink.project(MSG, NOW * 1000)
    assert projected["state"] == "visible"
    assert projected["rows"] == [
        {"code": "B001", "sku": "SJ00900", "qty": 1, "printing": "unprinted"}
    ]
    other = uplink.project(dict(MSG, rows=[dict(MSG["rows"][0], sku="自由商品名称")]), NOW * 1000)
    assert other["rows"][0]["sku"] == "unknown"
    assert not any(
        word in json.dumps(other, ensure_ascii=False) for word in ("自由", "9987", "session")
    )
    with pytest.raises(ValueError):
        receiver.validate(dict(MSG, buyer="姓名"), NOW)
    with pytest.raises(ValueError):
        uplink.validate_wire(dict(other, order=12345))
    for extra in (
        {"buyer": "买家"},
        {"sku": "张三"},
        {"code": "13812345678"},
        {"qty": 1234567},
    ):
        with pytest.raises(ValueError):
            uplink.validate_wire(dict(other, rows=[other["rows"][0] | extra]))


def test_single_page_requires_verified_rows():
    item = dict(
        MSG["rows"][0], parcel=45, status="pending", printing="none", due=uplink.day(NOW), paid=None
    )
    page = dict(MSG, state="orders", size=10, total=1, pages=1, rows=[item])
    receiver.validate(page, NOW)
    assert uplink.project(page, NOW * 1000)["state"] == "complete"
    for changes in (
        {"pages": 2, "total": 11},
        {"total": 2},
        {"rows": [item, item]},
        {"rows": [dict(item, due=None)]},
        {"rows": [dict(item, printing="printed")]},
    ):
        assert uplink.project(page | changes, NOW * 1000)["state"] == "visible"


def test_heartbeat_and_expiry_never_restamp():
    sent = []
    relay = uplink.Relay(sent.append, 5)
    original = uplink.project(MSG, NOW * 1000)
    relay.offer(original)
    for delta in (0, 5, 119, 120, 300, 600):
        relay.step(NOW + delta)
    assert [s["state"] for s in sent] == ["visible", "visible", "stale"]
    assert sent[-1]["rows"] == []
    assert all(s["captured_at"] == NOW * 1000 for s in sent)


def test_retry_backoff_coalesces_and_keeps_latest():
    post = Mock(side_effect=[OSError(), TimeoutError(), None])
    relay = uplink.Relay(post)
    relay.offer(uplink.project(MSG, NOW * 1000))
    relay.step(NOW)
    relay.offer(uplink.project({"alert": "slider"}, NOW * 1000 + 1))
    for delta in (1, 4, 5, 6, 14):
        relay.step(NOW + delta)
    assert post.call_count == 2 and relay.retry == 10
    relay.step(NOW + 15)
    assert relay.retry == 0 and post.call_args.args[0]["state"] == "slider"


def test_sender_pinned_and_no_redirect(tmp_path):
    token = tmp_path / "test.token"
    token.write_text("T" * 48)
    with pytest.raises(ValueError):
        uplink.sender("https://offline.invalid", token)
    with patch.object(uplink.http.client, "HTTPSConnection") as conn:
        post = uplink.sender(uplink.URL, token)
        s = uplink.project(MSG, NOW * 1000)
        with pytest.raises(ValueError):
            post(dict(s, phone="123"))
        conn.assert_not_called()
        conn.return_value.getresponse.return_value.status = 302
        with pytest.raises(OSError):
            post(s)
        assert conn.call_count == 1
        args = conn.return_value.request.call_args.args
        assert json.loads(args[2])["snapshot"] == s
        assert args[3]["Authorization"] == "Bearer " + "T" * 48


def test_loopback_204_while_post_is_blocked():
    started = threading.Event()
    release = threading.Event()

    def offline(_):
        started.set()
        release.wait(5)
        raise OSError

    with receiver.server("a" * 32) as http:
        assert http.relay is None
        http.relay = uplink.Relay(offline)
        serve = threading.Thread(target=http.serve_forever, args=(0.02,), daemon=True)
        serve.start()

        def submit(msg):
            client = HTTPConnection("127.0.0.1", http.server_port, timeout=1)
            try:
                client.request(
                    "POST",
                    "/snapshot",
                    json.dumps(msg),
                    {
                        "Origin": http.origin,
                        "Authorization": "Bearer " + http.token,
                        "Content-Type": "application/json",
                    },
                )
                return client.getresponse().status
            finally:
                client.close()

        try:
            stamp = int(time.time() * 1000) - 500
            assert submit(MSG) == 400
            assert submit(dict(MSG, captured_at=stamp)) == 204
            blocked = threading.Thread(target=http.relay.step, args=(int(time.time()),))
            blocked.start()
            assert started.wait(1)
            assert submit({"alert": "login", "captured_at": stamp + 1}) == 204
            assert http.relay.latest["state"] == "login"
            assert not release.is_set()
        finally:
            release.set()
            http.shutdown()
            serve.join()
