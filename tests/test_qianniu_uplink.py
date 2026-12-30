"""Offline Edge loopback, privacy projection and latest-only retry behavior."""

import json
import threading
import time
from http.client import HTTPConnection
from unittest.mock import Mock, patch

import pytest

from desktop.qianniu_edge_proto import receiver, uplink

NOW = 1798516800
SPEC = "坑涧肉桂-SJ00900;100个;55MM×150MM"
MSG = {
    "filter": "fusion",
    "session": "12345678-1234-4abc-8abc-123456789abc",
    "state": "visible",
    "page": 1,
    "rows": [{"order": 9987, "sku": SPEC, "qty": 1, "printing": "unprinted"}],
}


def test_safe_product_and_anonymous_codes():
    projected = uplink.project(MSG, NOW * 1000)
    assert projected["state"] == "visible"
    assert projected["rows"] == [{"code": "B001", "sku": SPEC, "qty": 1, "printing": "unprinted"}]
    other = uplink.project(
        dict(MSG, rows=[dict(MSG["rows"][0], sku="自由商品名称13812345678")]), NOW * 1000
    )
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


@pytest.mark.parametrize(
    "sku",
    [
        "喜悦 半斤-卡其色",
        "纯色泡袋 170mm × 2",
        "武夷礼盒-XY32109;80个;90mm×180mm",
        "【春】[A款]（双罐）·茶_50%+1.5/2，金色、红色",
        "茶" * 80,
    ],
)
def test_safe_specs_roundtrip(sku):
    from desktop.lab22.contract22 import check_print_snapshot, print_text

    msg = dict(MSG, rows=[dict(MSG["rows"][0], sku=sku)])
    receiver.validate(msg, NOW)
    wire = uplink.project(msg, NOW * 1000)
    uplink.validate_wire(wire)
    check_print_snapshot(wire)
    assert wire["rows"][0]["sku"] == sku
    text = print_text(
        {"qianniu_print": wire, "updated": "2026-12-29 12:00", "note": "", "is_test": True}
    )
    assert f"B001 {sku} × 1（快递单未打）" in text


@pytest.mark.parametrize(
    "bad",
    [
        "茶叶13812345678",
        "礼盒1234567890123456789",
        "茶叶11010519991212345X",
        "礼盒138-1234-5678",
        "礼盒收 件 人王某",
        "泡袋旺旺号abc",
        "礼盒地-址",
        "茶叶\nB002",
        "泡袋\t半斤",
        "茶叶\u200b包装",
        "茶" * 81,
        "礼盒@所有人",
        "茶叶https://example.com",
    ],
)
def test_privacy_filter_at_each_boundary(bad):
    from desktop.lab22.contract22 import check_print_snapshot

    msg = dict(MSG, rows=[dict(MSG["rows"][0], sku=bad)])
    with pytest.raises(ValueError):
        receiver.validate(msg, NOW)
    wire = uplink.project(msg, NOW * 1000)
    assert wire["rows"][0]["sku"] == "unknown"
    wire["rows"][0]["sku"] = bad
    for validate in (uplink.validate_wire, check_print_snapshot):
        with pytest.raises(ValueError):
            validate(wire)


def test_full_chinese_page_fits_existing_request_limit(tmp_path):
    token = tmp_path / "mock.key"
    token.write_text("T" * 48)
    rows = [dict(MSG["rows"][0], order=i, sku="茶" * 80) for i in range(1, 16)]
    msg = dict(MSG, rows=rows, total=15)
    wire = uplink.transport(uplink.project(msg, NOW * 1000), msg)
    with patch.object(uplink.http.client, "HTTPSConnection") as conn:
        response = conn.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"ok":true}'
        uplink.sender(uplink.URL, token)(wire)
        raw = conn.return_value.request.call_args.args[2]
        assert len(raw) <= 8192
        assert json.loads(raw)["snapshot"] == wire


@pytest.mark.parametrize("skew", [-57000, -3000, 3000, 57000])
def test_refresh_correlates_new_session_without_weakening_passive_conflict(skew):
    stamp = int(time.time() * 1000)
    command = {"refresh_nonce": "a" * 32, "requested_at": stamp - 1000 - skew}
    with receiver.server("a" * 32) as http:
        peer = Mock(return_value=command)
        http.relay = uplink.Relay(peer)
        assert http.batch.accept(MSG, stamp // 1000)
        with patch.object(receiver.time, "time", return_value=(stamp - 500) / 1000):
            assert receiver.refresh(http, {}) == command
        new = dict(MSG, captured_at=stamp, session="22345678-1234-4abc-8abc-123456789abc")
        for change in (
            {"captured_at": http.claimed_at},
            {"captured_at": stamp - 1000},
            {"buyer": "private"},
            {"state": "loading"},
        ):
            with pytest.raises(ValueError):
                receiver.refresh(
                    http, {"state": "stable", "command": command, "page": new | change}
                )
        assert http.batch.session == MSG["session"]
        with patch.object(receiver.time, "time", return_value=stamp / 1000):
            receiver.refresh(http, {"state": "stable", "command": command, "page": new.copy()})
        peer.assert_called_with(
            {
                "state": "stable",
                "command": command,
                "snapshot": uplink.transport(uplink.project(MSG, stamp), new),
                "claimed_at": http.claimed_at,
                "reported_at": stamp,
            },
            refresh=True,
        )
        assert not http.batch.mixed and http.batch.session == new["session"]
        with pytest.raises(ValueError):
            receiver.refresh(http, {"state": "stable", "command": command, "page": new.copy()})
        assert not http.batch.accept(MSG, stamp // 1000) and http.batch.mixed


@pytest.mark.parametrize("reason", receiver.ALERTS)
def test_refresh_gates_latch_and_never_carry_rows(reason):
    with receiver.server("a" * 32) as http:
        command = {"refresh_nonce": "b" * 32, "requested_at": int(time.time() * 1000)}
        http.relay = uplink.Relay(Mock(return_value=command))
        receiver.refresh(http, {})
        message = {"command": command, "state": reason}
        receiver.refresh(http, message)
        http.relay.post.assert_called_with(message, refresh=True)
        assert http.batch.alert == reason and not http.batch.accept(MSG, NOW)
        assert http.relay.latest["rows"] == []


def test_refresh_local_deadline_is_exclusive():
    with receiver.server("a" * 32) as http, patch.object(receiver, "time") as clock:
        clock.time.return_value = NOW
        command = {"refresh_nonce": "a" * 32, "requested_at": (NOW + 57) * 1000}
        http.relay = uplink.Relay(Mock(return_value=command))
        receiver.refresh(http, {})
        clock.time.return_value = NOW + 28
        with pytest.raises(ValueError):
            receiver.refresh(
                http,
                {
                    "state": "stable",
                    "command": command,
                    "page": dict(MSG, captured_at=(NOW + 27) * 1000),
                },
            )
        assert http.relay.post.call_count == 1


def test_print_tool_totals_and_legacy_projection():
    from desktop.lab22.contract22 import check_print_snapshot, split_print_upload

    rows = [dict(MSG["rows"][0], order=i, sku="茶叶泡袋 金色 55MM×150MM") for i in range(1, 21)]
    for count, total, expected in ((2, 2, "complete"), (20, 35, "visible"), (2, None, "visible")):
        msg = dict(MSG, rows=rows[:count])
        if total:
            msg["total"] = total
        receiver.validate(msg, NOW)
        wire = uplink.transport(uplink.project(msg, NOW * 1000), msg)
        uplink.validate_wire(wire)
        s, source, reported = split_print_upload(wire)
        assert reported == total and source == MSG["session"].replace("-", "")
        assert s["state"] == expected and s["count"] == count
        assert len(s["rows"]) == min(count, 15)
        check_print_snapshot(s)
        with pytest.raises(ValueError):
            check_print_snapshot(wire)
    for change in ({"printing": "partial"}, {"qty": None}, {"sku": None}, {"order": 1}):
        msg = dict(MSG, rows=[rows[0], rows[1] | change], total=2)
        assert uplink.project(msg, NOW * 1000)["state"] == "visible"
    batch = receiver.Batch()
    assert batch.accept(dict(MSG, rows=[dict(rows[0], sku=None), dict(rows[0], qty=None)]), NOW)
    assert batch.summary(NOW)["结构原因"] == {
        "spec_missing_or_unsafe": 1,
        "quantity_missing_or_ambiguous": 1,
    }
    hidden = {k: MSG[k] for k in ("session", "filter")} | {"state": "hidden"}
    assert batch.accept(hidden, NOW)
    assert not batch.accept(dict(hidden, session=MSG["session"].replace("1", "2")), NOW)
    assert batch.mixed


def test_hidden_never_coalesces_unsent_order_change():
    sent = []
    relay = uplink.Relay(sent.append)
    first = uplink.transport(uplink.project(MSG, NOW * 1000), MSG)
    changed = dict(first, captured_at=NOW * 1000 + 1)
    hidden = dict(first, captured_at=NOW * 1000 + 2, state="hidden", page=0, count=0, rows=[])
    relay.offer(first)
    relay.step(NOW)
    relay.offer(changed)
    relay.offer(hidden)
    relay.step(NOW + 1)
    relay.step(NOW + 2)
    assert sent == [first, changed, hidden]
