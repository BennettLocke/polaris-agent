"""No real desktop or remote host is required for these checks."""

import runpy
from pathlib import Path
from types import SimpleNamespace

import pytest

from desktop.diagnostics import lab19
from desktop.lab19.policy_source import policy


def test_server_contract_used_by_worker(tmp_path):
    module = tmp_path / "policy19.py"
    module.write_bytes(policy())
    rules = SimpleNamespace(**runpy.run_path(str(module)))
    assert len(rules.QUANTITY) == 3
    for stock, variants in rules.QUANTITY.items():
        for variant in variants:
            assert rules.safe(variant, stock, "stock")
            assert not rules.safe(variant + "@客户", stock, "stock")
            assert not rules.safe(variant, "short" if stock != "short" else "enough", "stock")


@pytest.mark.parametrize("op", ["send", "type", "arm", "enter", "select", "draft", "retry"])
def test_remote_cannot_supply_a_recipient_or_text(op):
    with pytest.raises(ValueError):
        lab19.call(op)


def test_no_click_counted_as_receipt_or_cross_group_credit(tmp_path, monkeypatch):
    monkeypatch.setattr(lab19, "OUT", tmp_path)

    def e(group, action, token="a"):
        return {"action": action, "at": "2026-12-21T10:00:04+08:00", "g": group, "id": token}

    data = {
        "health": {"phase": "running", "armed": True, "worker": 1},
        "progress": {"pid": 1},
        "age": 2,
        "groups": {},
        "delivery": [
            e(1, "reserved"),
            e(1, "submit"),
            e(2, "submit"),
            e(2, "uncertain"),
            e(1, "confirmed"),
            e(1, "confirmed"),
            e(3, "draft-stop"),
            e(7, "confirmed"),
        ],
    }
    events = lab19.summarize(data["delivery"])
    assert len(events) == 3 and sum(e["action"] == "confirmed" for e in events) == 1
    lab19.save(data)
    report = (tmp_path / "report.html").read_text("utf8")
    assert all(x in report for x in ("一群 1 条", "二群 0 条", "三群 0 条", "回执待核", "草稿停发"))
    assert "只生成建议，不发送" not in report


def test_fixed_desktop_path_uses_no_clipboard_or_enter():
    root = Path(__file__).resolve().parents[1] / "desktop"
    worker = (root / "lab19/AutoReply.cs").read_text("utf8")
    assert all(
        k not in worker for k in ("SendInput(", "Clipboard", "VK_RETURN", "SendKeys", "keybd_event")
    )
    assert (
        worker.index("ledger.Take(active")
        < worker.index("foreach(char c")
        < worker.index("await Inspect(v,'D')")
        < worker.index("Press(new Point(ready.x")
    )
    assert "FileMode.CreateNew" in worker and "editor==FocusedControl()" in worker
    assert "check.ticket==v.ticket" in worker
