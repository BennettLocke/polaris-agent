"""Tests of the preview-only station's controls and report evidence."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from desktop.diagnostics import lab18, metrics18

HERE = Path(__file__).resolve().parents[1] / "desktop" / "lab18"


def row(g, t, judge=0, preview=0, withdrawn=0, fresh=0):
    at = (datetime(2026, 12, 20, tzinfo=UTC) + timedelta(seconds=t)).isoformat()
    return {
        "at": at,
        "g": g,
        "judge": judge,
        "preview": preview,
        "withdrawn": withdrawn,
        "fresh": fresh,
    }


def measured(folder, *rows):
    (folder / "reads.jsonl").write_text(
        "".join(json.dumps(x) + "\n" for x in rows), encoding="utf8"
    )
    return metrics18.measure(folder)


def test_no_double_count_and_no_cross_group_pairing(tmp_path):
    m = measured(
        tmp_path,
        row(1, 0, 2, 1, 0, 1),
        row(1, 1, 2, 2),
        row(2, 3, 4, 0, 1),
        row(1, 7, 2, 2),
        row(3, 11),
        row(1, 89, 4, 0, 1, 1),
        row(1, 90, 4, 0, 1),
    )
    assert (m["generated"], m["withdrawn"], m["completed"]) == (1, 2, 1)
    assert m["rounds"] == 1 and m["slow"] == 1 and m["gaps"][0] == 82


def test_cancelled_and_expired_are_not_complete(tmp_path):
    m = measured(
        tmp_path,
        row(3, 0, 2, 2),
        row(3, 305, 4, 0, 1),
        row(2, 310, 3, 2),
        row(2, 320, 5),
        row(2, 331, 4, 0, 1),
        row(1, 340, 2, 1),
        row(1, 342, 4, 0, 1),
    )
    assert m["generated"] == 2 and m["completed"] == 0


def test_unknown_data_is_never_certified(tmp_path):
    m = measured(tmp_path, {}, row(4, 2), row(1, 60, 2, 2), row(1, 1, 4, 0, 1))
    assert m["invalid"] == 3 and not m["completed"]


@pytest.mark.parametrize("op", ["send", "launch", "paste", "arm", "switch", "retry", "enter"])
def test_no_send_or_launch_control(op):
    with pytest.raises(ValueError):
        lab18.call(op)


def test_payload_is_not_a_sender():
    build = (HERE / "build.ps1").read_text("utf8")
    worker = (HERE / "Worker.cs").read_text("utf8")
    assert all(x not in build for x in ("VerifiedRoute.cs", "BatchPlan.cs", "Queue17.cs"))
    assert all(
        x not in worker
        for x in (
            "SendKeys",
            "Clipboard",
            "SendInput(",
            "keybd_event",
            "VK_RETURN",
            "0x0102",
            "WM_PASTE",
        )
    )
    assert "if(g<1||g>3||g==active||!Quiet())return;" in worker
    assert "if(!Quiet()||!Front())return false;" in worker
    assert "if(!Hit(pt,0))return;" in worker


def test_report_keeps_local_and_live_results_separate(tmp_path, monkeypatch):
    monkeypatch.setattr(lab18, "OUT", tmp_path)
    d = {
        "health": {"armed": True, "phase": "running", "worker": 7},
        "progress": {"pid": 6, "hint": "EXPIRED"},
        "groups": {},
        "age": 34,
        "metrics": measured(tmp_path, row(1, 0)),
        "erp": {
            "at": 100,
            "ok": True,
            "source": 1,
            "sku": "<invalid>",
            "stock": "short",
            "latencyMs": 304,
            "revision": "123",
        },
    }
    lab18.save(d)
    html = (tmp_path / "report.html").read_text("utf8")
    assert "心跳过期" in html and "EXPIRED" not in html
    assert "模拟回放" in html and "企业微信现场" in html and "&lt;invalid&gt;" in html
    assert len(lab18.display(d)[1]) == 3


def test_replay_is_bound_to_matching_worker():
    result = {
        "revision": "a" * 64,
        "ok": True,
        "groups": [180] * 3,
        "restoredBatches": 18,
        "cleanRereads": 180,
        "duplicatePairs": 144,
    }
    present = {"health": {"version": "a" * 64}}
    assert lab18.stream_matches(result, present)
    assert not lab18.stream_matches(result, {"health": {"version": "b" * 64}})
    assert not lab18.stream_matches(dict(result, groups=[180, 179, 180]), present)
