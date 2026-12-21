"""The A dashboard must not certify an incorrect B ledger."""

from datetime import UTC, datetime, timedelta

import pytest

from desktop.diagnostics import lab17


def log(order=range(38, 47), spacing=30):
    events = []
    start = datetime(2026, 12, 20, tzinfo=UTC)
    for step, n in enumerate(order):
        at = start + timedelta(seconds=step * (spacing + 4))
        events.extend(
            [
                f"{n}-a-attempt {at.isoformat()}",
                f"{n}-b-verified {(at + timedelta(seconds=4)).isoformat()}",
            ]
        )
    return {"events": sorted(events), "verified": len(events) // 2, "pending": False}


def test_reorder_between_groups_and_resume():
    p = log([39, 40, 38, 41, 42, 43, 44, 45, 46])
    rows = lab17.audit(p)
    assert [r["group"] for r in rows] == [1, 2, 3, 3, 1, 2, 3, 1, 2]
    assert all(r["wait"] == 30 for r in rows[1:])
    p.update(events=p["events"][:-1], verified=8, pending=True)
    assert "ok" not in lab17.audit(p)[-1]
    with pytest.raises(ValueError):
        lab17.audit({**p, "pending": False})


@pytest.mark.parametrize(
    "invalid",
    [
        log([38, 39, 38]),
        log([41]),
        log([47]),
        log([37]),
        log(spacing=29.99),
        {"events": None},
        {"events": ["error"]},
        {"events": [3]},
        {"verified": False},
        {"pending": "false"},
        {"verified": 1},
        {"events": ["38-a-attempt 2026-01-01T12:00:00"], "pending": True},
        {"events": log()["events"][1:]},
        {"events": log()["events"][0:1] + log()["events"][2:]},
    ],
)
def test_broken_ledger(invalid):
    with pytest.raises(ValueError):
        lab17.audit(invalid)


def test_only_fixed_controls():
    for op in ("arm", "send", "reply", "edit", "script", "group", None):
        with pytest.raises(ValueError):
            lab17.call(op)


def test_report(tmp_path, monkeypatch):
    monkeypatch.setattr(lab17, "OUT", tmp_path)
    d = {
        "health": {"phase": "running"},
        "age": 0,
        "progress": log(),
        "groups": {"echo": [1, 1, 1, 0, 0, 0, 1, 1, 1]},
        "steps": [{"issue": "<script>"}],
    }
    lab17.save(d)
    view = (tmp_path / "report.html").read_text(encoding="utf8")
    assert "&lt;script&gt;" in view and "<script>" not in view
    assert [g[1:3] for g in lab17.display(d)[1]] == [["3/3", 2]] * 3


def test_metrics_do_not_mix_input_and_crash_or_overstate_soak(tmp_path):
    import json

    from desktop.diagnostics.metrics17 import measure

    start = datetime(2026, 12, 20, tzinfo=UTC)

    def event(offset, **kwargs):
        return json.dumps({"at": (start + timedelta(seconds=offset)).isoformat(), **kwargs}) + "\n"

    records = []
    for i in range(9):
        g = 1 + (i + 2) % 3
        records.append(
            event(i * 40, phase="reserved", current=g, target=g, slot=i, strategy="search")
        )
        records.append(event(i * 40 + 5, phase="verified", current=g, target=g, slot=i))
    (tmp_path / "trace.jsonl").write_text("".join(records), encoding="utf8")
    (tmp_path / "manager.jsonl").write_text(
        event(0, kind="launch") + event(345, kind="input") + event(360, kind="launch"),
        encoding="utf8",
    )
    (tmp_path / "reads.jsonl.previous").write_text(event(5, current=3), encoding="utf8")
    entries = [
        event(t, current=1 + i % 3)
        for i, t in enumerate((330, 335, 340, 361, 370, 380, 490, 495, 503))
    ]
    (tmp_path / "reads.jsonl").write_text("".join(entries) + "partial", encoding="utf8")
    m = measure(tmp_path)
    assert m["rounds"] == 3 and m["count"] == 10
    assert m["verified"] == 9 and not m["invalid"] and m["routes"]["39"] == "search"
    assert m["pauses"] == 1 and not m["restarts"]
    assert m["afterRounds"] == 3 and m["continuousRounds"] == 1 and m["continuousSeconds"] == 13
    assert m["maxRead"] == 325 and m["skipped"] == 1
    assert m["idleRounds"] == 2 and m["extraActions"] == 0
    with (tmp_path / "trace.jsonl").open("a", encoding="utf8") as log_file:
        log_file.write(event(340, phase="draft"))
    check = measure(tmp_path)
    assert check["extraActions"] == 1 and "after-budget" in check["invalid"]
    (tmp_path / "trace.jsonl").write_text(
        "".join(records).replace('"target": 1', '"target": 2'), encoding="utf8"
    )
    assert measure(tmp_path)["invalid"]
