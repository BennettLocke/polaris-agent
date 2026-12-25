import json

import pytest

from desktop.qianniu.observe import MUTEX, Observer, frame_mode, load_config
from desktop.qianniu.safety import Ledger


@pytest.mark.parametrize("field", ["popup_guard_enabled", "popup_guard_dry_run"])
@pytest.mark.parametrize("switch", [1, "true", None])
def test_guard_requires_boolean(tmp_path, field, switch):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({field: switch}))
    with pytest.raises(ValueError):
        load_config(path)


def test_guard_modes_and_log(tmp_path):
    path = tmp_path / "config.json"
    events = []
    observer = Observer(Ledger(tmp_path / "db"), events.append)
    path.write_text("{}")
    observer.tick(path, lambda: pytest.fail("disabled capture"))
    assert events.pop()["decision"] == "disabled"
    assert frame_mode(load_config(path)) == "--frame"

    event = dict(
        action="would_clean",
        window_class="Qt5152QWindowToolSaveBits",
        title_category="empty",
        rect=dict(left=1735, top=20, right=2105, bottom=147),
        popup_type="floating_bar",
        reason="tool_top_right",
    )
    frame = dict(layout="unknown", mutex=MUTEX, reason=None, popups=[event])
    path.write_text(json.dumps(dict(popup_guard_enabled=True)))
    observer.tick(path, lambda: frame)
    assert frame_mode(observer.engine.config) == "--guard-plan"
    record = json.loads(json.dumps(events.pop()))
    assert record["timestamp"] and record["dry_run"] and record["popup_guard_dry_run"]
    assert record["decision"] == "popup_guard"
    assert event.items() <= record.items()

    path.write_text(json.dumps(dict(popup_guard_enabled=True, dry_run=False)))
    frame["reason"] = "slider"
    event.update(action="skipped_protected", reason="slider")
    observer.tick(path, lambda: frame)
    assert frame_mode(observer.engine.config) == "--guard-hide"
    assert not events[0]["dry_run"] and not events[0]["popup_guard_dry_run"]
    assert events[0]["action"] == "skipped_protected"
    assert events[1]["halted"] and events[1]["reason"] == "slider"
    observer.tick(path, lambda: pytest.fail("halted capture"))
    assert not observer.engine.ledger.path.exists()


def test_decoupled_live_guard_with_dry_run_first_reply(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            dict(
                enabled=True,
                dry_run=True,
                popup_guard_enabled=True,
                popup_guard_dry_run=False,
                allow_buyers=["茶沁茗苑"],
            )
        ),
        encoding="utf-8",
    )
    cfg = load_config(path)
    assert cfg.enabled and cfg.dry_run and cfg.popup_guard_enabled and not cfg.popup_guard_dry_run
    assert frame_mode(cfg) == "--guard-hide"

    events = []
    observer = Observer(Ledger(tmp_path / "db"), events.append)
    popups = [
        dict(
            action="cleaned",
            window_class="Qt5152QWindowToolSaveBits",
            title_category="empty",
            rect=dict(left=1735, top=20, right=2105, bottom=147),
            popup_type="floating_bar",
            reason="tool_top_right",
        ),
        dict(
            action="cleaned",
            window_class="Qt5152QWindowIcon",
            title_category="notice",
            rect=dict(left=960, top=500, right=1600, bottom=900),
            popup_type="center_notice",
            reason="notice_centered",
        ),
        dict(
            action="cleaned",
            window_class="Qt5152QWindowToolSaveBits",
            title_category="empty",
            rect=dict(left=2160, top=1280, right=2560, bottom=1400),
            popup_type="corner_toast",
            reason="reminder_bottom_right",
        ),
    ]
    frame = dict(
        layout="separate",
        anyOverlap=False,
        mutex=MUTEX,
        reason=None,
        matched=1,
        popups=popups,
        rows=[dict(x=111, y=284, buyer="茶沁茗苑")],
    )
    observer.tick(path, lambda: frame)
    assert [e["decision"] for e in events] == [
        "popup_guard",
        "popup_guard",
        "popup_guard",
        "would_reply",
    ]
    assert all(not e["dry_run"] and not e["popup_guard_dry_run"] for e in events[:3])
    assert events[3]["dry_run"] is True
    assert events[3]["popup_guard_dry_run"] is False
    assert events[3]["lock_acquired"] is False
    assert events[3]["wecom_overlap"] is False


def test_guard_only_hide_with_dry_run_true(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            dict(
                enabled=False,
                dry_run=True,
                popup_guard_enabled=True,
                popup_guard_dry_run=False,
            )
        )
    )
    cfg = load_config(path)
    assert frame_mode(cfg) == "--guard-hide"


@pytest.mark.parametrize(
    "bad",
    [
        dict(enabled=True, dry_run=False),
        dict(enabled=True, popup_guard_enabled=True, dry_run=False),
        dict(enabled=True, popup_guard_enabled=True, dry_run=False, popup_guard_dry_run=False),
        dict(enabled=True, popup_guard_enabled=True, dry_run=False, popup_guard_dry_run=True),
        dict(enabled=False, popup_guard_enabled=False, dry_run=False),
        dict(enabled=False, popup_guard_enabled=True, dry_run=False, popup_guard_dry_run=True),
    ],
)
def test_live_guard_cannot_enable_replies(tmp_path, bad):
    path = tmp_path / "config.json"
    path.write_text(json.dumps(bad))
    with pytest.raises(ValueError):
        load_config(path)
