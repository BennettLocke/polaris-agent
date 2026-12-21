"""Synthetic failure and recovery probes. Never launches or modifies a real chat app."""

import json
import re
import subprocess as sp
import sys
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import soak

ROOT = soak.ROOT


def evidence():
    start = datetime.now(UTC) - timedelta(hours=3)
    rows = []
    for i in range(30):
        pair = (start + timedelta(seconds=i * 36), start + timedelta(seconds=i * 36 + 6))
        rows.extend(
            [
                f"{8 + i:02d}-{op} {ts.isoformat()}"
                for op, ts in zip(("a-attempt", "b-verified"), pair)
            ]
        )
    return {"events": rows, "verified": 30, "pending": False, "dry": 500}


def synthetic():
    checks = {}
    rules = {
        "done": True,
        "rules": {"passed": 10000, "total": 10000},
        "archive": {str(i): True for i in range(13)},
        "baseline": 300,
    }
    ocr = {"done": True, "total": 2000, "exact": 1991}
    bubbles = {"done": True, "total": 200, "exact": 200, "passed": 200}
    checks["nominal"] = not soak.gate(evidence(), rules, ocr, bubbles)
    checks["threshold"] = soak.gate(evidence(), rules, dict(ocr, exact=1979), bubbles) == "ocr"
    checks["missing-dry"] = soak.gate(dict(evidence(), dry=495), rules, ocr, bubbles) == "desktop"
    checks["lost-receipt"] = (
        soak.gate(
            dict(evidence(), pending=True, events=evidence()["events"][:-1], verified=29),
            rules,
            ocr,
            bubbles,
        )
        == "desktop"
    )
    checks["rule-block"] = soak.gate(evidence(), dict(rules, baseline=299), ocr, bubbles) == "rules"
    checks["bubble-block"] = (
        soak.gate(evidence(), rules, ocr, dict(bubbles, passed=199)) == "bubbles"
    )
    for label in ("missing", "twice", "short", "broken", "reverse", "over-limit"):
        event = evidence()
        rows = event["events"]
        if label == "missing":
            del rows[8]
        if label == "twice":
            rows[12] = rows[10]
        if label == "short":
            key, stamp = rows[14].split()
            rows[14] = (
                key + " " + (datetime.fromisoformat(stamp) - timedelta(milliseconds=1)).isoformat()
            )
        if label == "broken":
            rows[1] = "bad"
        if label == "reverse":
            rows.reverse()
        if label == "over-limit":
            rows.extend(rows[:2])
            event["verified"] = 31
        try:
            soak.audit(event)
        except ValueError:
            checks[label] = True
        else:
            checks[label] = False
    for i in range(1, 6):
        elapsed = sum(soak.STAGES[:i])
        checks["stage-" + str(i)] = (
            soak.stage_for(elapsed) == (i, 0) and soak.stage_for(elapsed - 0.1)[0] == i - 1
        )
    checks["expired"] = not soak.fresh((datetime.now(UTC) - timedelta(seconds=90)).isoformat(), 15)
    checks["missing-health"] = not soak.fresh(None)
    with tempfile.TemporaryDirectory() as temp:
        f = Path(temp) / "state.json"
        f.write_text('{"at":', "utf8")
        checks["torn"] = not soak.load(f)
        soak.put(f, evidence())
        checks["repaired"] = len(soak.audit(soak.load(f))) == 30
    return checks


def cli(*args, timeout=60):
    return sp.run(
        [sys.executable, "-I", "-B", "-X", "utf8", *args],
        check=False,
        capture_output=True,
        timeout=timeout,
        creationflags=sp.CREATE_NO_WINDOW,
    )


def run():
    checks = synthetic()
    t = time.monotonic()
    try:
        cli("-c", "import time;time.sleep(20)", timeout=0.7)
        checks["hang"] = False
    except sp.TimeoutExpired:
        checks["hang"] = time.monotonic() - t < 5
    checks["exit-code"] = cli("-c", "raise SystemExit(19)").returncode == 19
    checks["restart"] = cli("-c", "print(71)").stdout.strip() == b"71"
    # Test a real synthetic child, not an active station process.
    checks["ocr-child"] = soak.runjob(0)["rules"] == 200
    res = {"at": time.time(), "checks": checks, "isolated": {}, "failed": [], "done": False}
    path = ROOT / "results/faults.json"
    for case in (
        "test_advice",
        "test_rehearsal",
        "test_accuracy",
        "test_continuity",
        "test_bench151",
        "test_groups",
        "test_recovery",
        "test_integrated",
        "test_adaptive",
        "test_v15",
    ):
        p = cli(case + ".py")
        match = re.search(rb"Ran (\d+) tests?", p.stderr)
        if p.returncode or not match:
            res["failed"].append(case)
        else:
            res["isolated"][case] = int(match.group(1))
        soak.put(path, res)
    res["failed"].extend(k for k, v in checks.items() if not v)
    res.update(tests=sum(res["isolated"].values()), faults=len(checks), at=time.time(), done=True)
    soak.put(path, res)
    print(json.dumps(res))
    return int(bool(res["failed"]))


if __name__ == "__main__":
    raise SystemExit(run())
