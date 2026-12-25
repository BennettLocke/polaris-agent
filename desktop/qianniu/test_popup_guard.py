import json

import pytest

from desktop.qianniu.observe import MUTEX, Observer, frame_mode, load_config
from desktop.qianniu.safety import Ledger


@pytest.mark.parametrize("switch", [1, "true", None])
def test_guard_requires_boolean(tmp_path, switch):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"popup_guard_enabled": switch}))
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
        rect=dict(left=2190, top=0, right=2560, bottom=127),
        popup_type="floating_bar",
        reason="tool_top_right",
    )
    frame = dict(layout="unknown", mutex=MUTEX, reason=None, popups=[event])
    path.write_text(json.dumps(dict(popup_guard_enabled=True)))
    observer.tick(path, lambda: frame)
    assert frame_mode(observer.engine.config) == "--guard-plan"
    record = json.loads(json.dumps(events.pop()))
    assert record["timestamp"] and record["dry_run"] and record["decision"] == "popup_guard"
    assert event.items() <= record.items()

    path.write_text(json.dumps(dict(popup_guard_enabled=True, dry_run=False)))
    frame["reason"] = "slider"
    event.update(action="skipped_protected", reason="slider")
    observer.tick(path, lambda: frame)
    assert frame_mode(observer.engine.config) == "--guard-hide"
    assert not events[0]["dry_run"] and events[0]["action"] == "skipped_protected"
    assert events[1]["halted"] and events[1]["reason"] == "slider"
    observer.tick(path, lambda: pytest.fail("halted capture"))
    assert not observer.engine.ledger.path.exists()


def test_live_guard_cannot_enable_replies(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps(dict(enabled=True, popup_guard_enabled=True, dry_run=False)))
    with pytest.raises(ValueError):
        load_config(path)
