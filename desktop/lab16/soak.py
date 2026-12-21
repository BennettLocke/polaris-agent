"""B-owned bounded stability stages. No UI/input primitives. Only local synthetic jobs."""

import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RUN = ROOT / "run"
RESULT = ROOT / "results"
STAGES = (1800, 7200, 28800, 86400, 259200)
LABELS = ("30 分钟", "2 小时", "8 小时", "24 小时", "72 小时")


def load(file):
    try:
        return json.loads(file.read_text("utf-8-sig"))
    except (OSError, ValueError):
        return {}


def put(file, data):
    tmp = file.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), "utf8")
    for trial in range(8):
        try:
            os.replace(tmp, file)
            return
        except PermissionError:
            time.sleep(0.05)
    raise OSError("report busy")


def audit(progress):
    """Validate the actual durable B ledger; attempts are never inferred from timers."""
    if (
        type(progress.get("verified", 0)) is not int
        or not 0 <= progress.get("verified", 0) <= 30
        or type(progress.get("pending", False)) is not bool
        or not isinstance(progress.get("events", []), list)
    ):
        raise ValueError("schema")
    rows = []
    prev = None
    events = progress.get("events", [])
    if len(events) > 60 or len(events) != 2 * progress.get("verified", 0) + int(
        progress.get("pending", False)
    ):
        raise ValueError("length")
    for i, event in enumerate(events):
        if not isinstance(event, str):
            raise ValueError("event")  # noqa: TRY004 - malformed evidence
        key, stamp = event.split(" ", 1)
        n = 8 + i // 2
        if key != f"{n:02d}-{('a-attempt', 'b-verified')[i % 2]}":
            raise ValueError("id")
        at = datetime.fromisoformat(stamp)
        if at.tzinfo is None:
            raise ValueError("timezone")
        gap = None if prev is None else (at - prev).total_seconds()
        if gap is not None and (gap < 0 or (i % 2 == 0 and gap < 30)):
            raise ValueError("time")
        if i % 2:
            rows[-1]["check"] = stamp
        else:
            rows.append(
                {
                    "n": n,
                    "group": (2, 3, 1)[i // 2 % 3],
                    "route": "list" if i // 2 % 6 < 3 else "search",
                    "attempt": stamp,
                    "gap": round(gap, 3) if gap is not None else None,
                }
            )
        prev = at
    return rows


def gate(progress, rules, ocr, bubbles):
    rows = audit(progress)
    if (
        len(rows) != 30
        or progress.get("pending")
        or progress.get("dry") != 500
        or not all("check" in x for x in rows)
    ):
        return "desktop"
    if not (
        rules.get("done")
        and rules["rules"]["total"] == rules["rules"]["passed"] == 10000
        and len(rules["archive"]) == 13
        and all(rules["archive"].values())
        and rules["baseline"] == 300
    ):
        return "rules"
    if not (ocr.get("done") and ocr["total"] == 2000 and 1980 <= ocr["exact"] <= ocr["total"]):
        return "ocr"
    if not (
        bubbles.get("done") and bubbles["total"] == bubbles["passed"] == bubbles["exact"] == 200
    ):
        return "bubbles"
    return ""


def all_gates(progress):
    try:
        first = gate(
            progress, *(load(RESULT / (name + ".json")) for name in ("rules", "ocr", "bubbles"))
        )
        if first:
            return first
        extra = load(RESULT / "faults.json")
        if not (
            extra.get("done")
            and extra["tests"] >= 117
            and extra["faults"] >= 25
            and len(extra["checks"]) == extra["faults"]
            and all(extra["checks"].values())
            and not extra["failed"]
        ):
            return "faults"
        corrected = load(RESULT / "corrected.json")
        if not (
            corrected.get("done")
            and corrected.get("total") == 2000
            and 1980 <= corrected["exact"] <= 2000
        ):
            return "corrected"
    except (ValueError, TypeError, KeyError, AttributeError):
        return "invalid-evidence"
    return ""


def child(index):
    # One synthetic activation and a real OCR pass with no customer data.
    sys.path.insert(0, str(Path.cwd()))
    sys.path.insert(0, str(ROOT))
    import bench
    import watch as w
    from PIL import ImageFont

    fonts = [
        ImageFont.truetype(str(Path(os.environ["WINDIR"]) / "Fonts/msyh.ttc"), n)
        for n in range(14, 18)
    ]
    reader = w.LocalTextRecognizer()
    score = bench.rules(200)
    hits = 0
    for i in range(index * 10, index * 10 + 10):
        text, pix = bench.render(i % 2000, fonts)
        spans = reader.read(pix, w.Box(0, 0, pix.shape[1], pix.shape[0]), single_line=True)
        hits += int(bench.b.norm(bench.checked_line(reader, pix, spans)) == bench.b.norm(text))
    print(json.dumps({"rules": score["passed"], "exact": hits, "total": 10}))
    return 0 if score["passed"] == 200 and hits >= 9 else 1


def runjob(index):
    p = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-X",
            "utf8",
            str(Path(__file__).resolve()),
            "--case",
            str(index),
        ],
        timeout=25,
        check=False,
        capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if p.returncode:
        raise RuntimeError("case")
    return json.loads(p.stdout.decode().strip().splitlines()[-1])


def stage_for(seconds):
    for i, duration in enumerate(STAGES):
        if seconds < duration:
            return i, int(seconds)
        seconds -= duration
    return len(STAGES), 0


def fresh(value, limit=60):
    try:
        return -2 < time.time() - datetime.fromisoformat(value).timestamp() < limit
    except (ValueError, TypeError):
        return False


def run(parent):
    path = RUN / "soak.json"
    start = time.monotonic()
    old = load(path)
    s = {
        "at": time.time(),
        "state": "starting",
        "stage": 0,
        "elapsed": 0,
        "active": 0,
        "jobs": 0,
        "errors": 0,
        "interruptions": 0,
        "ocr_count": 0,
        "ocr_ok": 0,
        "rules": 0,
        "readings": 0,
        "max_gap": 0,
        "session": "",
    }
    if old.get("state") in ("active", "interrupted", "waiting"):
        s.update(old)
        s["interruptions"] += 1
        # An interrupted stage must prove a continuous interval again.
        s["active"] = sum(STAGES[: s["stage"]])
        s.update(state="starting", elapsed=0, at=time.time(), reason="")
    put(path, s)
    last = None
    prev = None
    nextjob = 0
    while True:
        now = time.monotonic()
        health = load(RUN / "health.json")
        p = load(RUN / "progress.json")
        good = (
            health.get("armed")
            and health.get("mode") == "passive"
            and health.get("phase") == "running"
            and health.get("pid") == parent
            and fresh(health.get("at"), 15)
            and p.get("pid") == health.get("worker")
            and p.get("phase") == "passive-ok"
            and fresh(p.get("at"), 45)
        )
        if not good:
            if last is None and now - start < 45:
                time.sleep(1)
                continue
            s.update(at=time.time(), state="interrupted", reason="desktop-heartbeat")
            put(path, s)
            return 3
        if last is None:
            issue = all_gates(p)
            if issue:
                s.update(at=time.time(), state="blocked", reason=issue)
                put(path, s)
                return 4
            s.update(
                session=health["session"],
                state="active",
                reason="",
                version=health.get("version", ""),
            )
        else:
            delta = now - last
            if (
                delta > 45
                or s["session"] != health["session"]
                or s["version"] != health.get("version", "")
            ):
                s.update(at=time.time(), state="interrupted", reason="gap")
                put(path, s)
                return 5
            s["active"] += delta
        last = now
        if prev != p["at"]:
            s["readings"] += 1
            if prev:
                s["max_gap"] = max(
                    s["max_gap"],
                    round(
                        (
                            datetime.fromisoformat(p["at"]) - datetime.fromisoformat(prev)
                        ).total_seconds(),
                        2,
                    ),
                )
            prev = p["at"]
        if now >= nextjob:
            try:
                result = runjob(s["jobs"])
                s["ocr_ok"] += result["exact"]
                s["ocr_count"] += result["total"]
                s["rules"] += result["rules"]
                s["jobs"] += 1
            except (ValueError, RuntimeError, subprocess.TimeoutExpired, OSError):
                s["errors"] += 1
                if s["errors"] >= 3:
                    s.update(at=time.time(), state="blocked", reason="replay")
                    put(path, s)
                    return 6
            nextjob = now + 60
        level, elapsed = stage_for(s["active"])
        if level > s["stage"]:
            if s["errors"] or s["ocr_ok"] * 100 < s["ocr_count"] * 99:
                s.update(at=time.time(), state="blocked", reason="stage-quality")
                put(path, s)
                return 7
            put(
                RESULT / f"stage-{s['stage']}.json",
                dict(s, finished=time.time(), elapsed=STAGES[s["stage"]], state="passed"),
            )
        s.update(at=time.time(), stage=level, elapsed=elapsed)
        if level >= len(STAGES):
            s.update(state="finished")
            put(path, s)
            return 0
        s.update(label=LABELS[level], target=STAGES[level])
        put(path, s)
        time.sleep(5)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--case":
        raise SystemExit(child(int(sys.argv[2])))
    if len(sys.argv) == 2 and sys.argv[1].isdecimal():
        raise SystemExit(run(int(sys.argv[1])))
    raise SystemExit(2)
