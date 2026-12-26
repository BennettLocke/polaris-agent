import json
import subprocess

import pytest

from desktop.qianniu.observe import MUTEX, Observer, frame_mode, load_config
from desktop.qianniu.safety import Config, GatewayContract, Ledger


@pytest.fixture
def station(tmp_path):
    path = tmp_path / "config.json"
    events = []
    now = [10]
    ledger = Ledger(tmp_path / "dry_run.sqlite", lambda: now[0])
    observer = Observer(ledger, events.append)

    def configure(**changes):
        data = {"enabled": True, "allow_buyers": ["synthetic"], **changes}
        path.write_text(json.dumps(data), encoding="utf-8-sig")

    configure()
    return path, observer, events, configure, now


def frame(**changes):
    return dict(
        {
            "matched": 1,
            "layout": "separate",
            "reason": None,
            "mutex": MUTEX,
            "rows": [{"x": 98, "y": 140, "buyer": "synthetic"}],
        },
        **changes,
    )


def test_default_and_reload(station):
    path, observer, events, configure, now = station
    path.write_text("{}")
    assert load_config(path) == Config()
    observer.tick(path, lambda: pytest.fail("disabled capture"))
    assert events[-1]["decision"] == "disabled"
    for buyers in ([], ["synth"], ["Synthetic"]):
        configure(allow_buyers=buyers)
        observer.tick(path, frame)
        assert events[-1]["decision"] == "not_allowed"
    assert not observer.engine.ledger.path.exists()
    configure(replies=["one", "two", "three"])
    observer.tick(path, frame)
    event = events[-1]
    assert event["decision"] == "would_reply" and event["reply"] == "one"
    assert event["mutex"] == MUTEX and not event["lock_acquired"]
    assert 3 <= event["delay_seconds"] <= 8 and event["timestamp"]
    assert "synthetic" not in json.dumps(events)
    now[0] += 7199
    Observer(observer.engine.ledger, events.append).tick(path, frame)
    assert events[-1]["decision"] == "cooldown"
    now[0] += 1
    observer.tick(path, frame)
    assert events[-1]["reply"] == "two"
    configure(enabled=False)
    observer.tick(path, lambda: pytest.fail("disabled capture"))
    assert events[-1]["decision"] == "disabled"


@pytest.mark.parametrize(
    "invalid",
    [
        {"dry_run": False},
        {"enabled": "true"},
        {"allow_buyers": "bad"},
        {"cooldown_seconds": 1},
        {"extra": True},
    ],
)
def test_fail_closed(station, invalid):
    path, observer, events, configure, _ = station
    configure(**invalid)
    observer.tick(path, lambda: pytest.fail("invalid config capture"))
    assert events[-1]["decision"] == "error"


@pytest.mark.parametrize("reason", ["slider", "offline", "security_popup"])
def test_popup_preempts_candidates_and_latches(station, reason):
    path, observer, events, *_ = station
    observer.tick(path, lambda: frame(reason=reason, layout="overlap", matched=0))
    observer.tick(path, lambda: pytest.fail("halted capture"))
    assert len(events) == 1
    alert = events[0]
    assert alert["halted"] and alert["reason"] == reason and alert["wecom_overlap"]
    assert alert["feishu"]["msg_type"] == "text"
    assert reason in alert["feishu"]["content"]["text"]
    assert not observer.engine.ledger.path.exists()


@pytest.mark.parametrize(
    ("changes", "decision"),
    [
        ({"layout": "overlap"}, "window_unconfirmed"),
        ({"layout": "unknown"}, "window_unconfirmed"),
        ({"matched": 2}, "window_unconfirmed"),
        ({"matched": 0}, "window_unconfirmed"),
        ({"mutex": "wrong"}, "error"),
        ({"rows": []}, "no_unread"),
        ({"rows": [{"buyer": "", "x": 1, "y": 2}]}, "ocr_empty"),
    ],
)
def test_window_and_lock_gate(station, changes, decision):
    path, observer, events, *_ = station
    observer.tick(path, lambda: frame(**changes))
    assert events[-1]["decision"] == decision
    assert not observer.engine.ledger.path.exists()


def test_timeout_halts(station):
    path, observer, events, *_ = station

    def timeout():
        raise subprocess.TimeoutExpired("observer", 12)

    for _ in range(3):
        observer.tick(path, timeout)
    assert observer.engine.halted and events[-1]["consecutive_failures"] == 3


def test_generator_contract(station):
    path, observer, events, *_ = station

    class Stub:
        def generate(self, buyer):
            assert buyer == "synthetic"
            return "offline"

    observer.engine.generator = Stub()
    observer.tick(path, frame)
    assert events[-1]["reply"] == "offline"
    assert GatewayContract.method == "POST" and GatewayContract.path == "/api/channel/inbound"
    assert GatewayContract.payload("c", "s", "n", "text") == {
        "channel": "qianniu_desktop",
        "policy": "qianniu_cs",
        "chat_id": "c",
        "sender_id": "s",
        "sender_name": "n",
        "content": "text",
    }

def test_guard_only_hides_without_first_reply(station, monkeypatch):
    path, observer, events, configure, _ = station
    configure(enabled=False, allow_buyers=[], dry_run=True,
              popup_guard_enabled=True, popup_guard_dry_run=False)
    assert frame_mode(load_config(path)) == "--guard-hide"
    monkeypatch.setattr(observer, "candidate", lambda *_: pytest.fail("buyer interaction"))
    for _ in range(2):
        observer.tick(path, lambda: frame(popups=[{"popup_type": "corner_toast", "hidden": True}]))
    assert [e["decision"] for e in events] == ["popup_guard"] * 2
    assert all(e["hidden"] and not e["dry_run"] for e in events)
    assert not observer.engine.ledger.path.exists()
