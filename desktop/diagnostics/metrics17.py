"""Read-only B lab log aggregation. No chat, screen, account or network inputs."""

import json
from collections import Counter
from datetime import datetime
from itertools import pairwise


def measure(run):
    skipped = 0

    def events(log):
        nonlocal skipped
        for suffix in (".previous", ""):
            f = run / (log + ".jsonl" + suffix)
            if not f.is_file():
                continue
            with f.open("rb") as stream:
                for line in stream:
                    try:
                        row = json.loads(line)
                        if not isinstance(row, dict):
                            raise TypeError
                        dt = datetime.fromisoformat(row["at"])
                        if dt.tzinfo is None:
                            raise ValueError
                    except (ValueError, KeyError, TypeError):
                        skipped += 1
                        continue
                    yield dt.timestamp(), row

    def largest(seq):
        return round(max((r - l for l, r in pairwise(seq)), default=0), 2)

    def sweep(visits):
        seen = set()
        rounds = 0
        for _, g in visits:
            seen.add(g)
            if len(seen) == 3:
                rounds += 1
                seen.clear()
        return rounds

    attempts = {}
    confirmed = {}
    mismatches = []
    phases = Counter()
    extra_actions = 0
    for at, row in events("trace"):
        phase = row.get("phase")
        phases[phase] += 1
        if len(confirmed) == 9 and phase in (
            "draft",
            "draft-check",
            "reserved",
            "checking",
            "search",
            "query",
            "search-check",
        ):
            extra_actions += 1
            mismatches.append("after-budget")
        if phase not in ("reserved", "verified"):
            continue
        i = row.get("slot")
        g = row.get("target")
        if type(i) is not int or not 0 <= i < 9 or g != 1 + (i + 2) % 3:
            mismatches.append("invalid-slot")
            continue
        if phase == "reserved":
            if i in attempts or row.get("current") != g:
                mismatches.append("reservation")
            attempts[i] = row.get("strategy")
        else:
            if i in confirmed or i not in attempts:
                mismatches.append("confirmation")
            confirmed[i] = at

    manager = Counter()
    pauses = []
    for at, row in events("manager"):
        k = row.get("kind")
        manager[k] += 1
        if k in ("input", "restart", "paused", "launch"):
            pauses.append(at)
    visits = []
    core = []
    ocr = []
    for t, row in events("reads"):
        g = row.get("current")
        if type(g) is not int or not 1 <= g <= 3:
            mismatches.append("invalid-read")
            continue
        if visits and visits[-1][0] > t:
            mismatches.append("clock")
        visits.append((t, g))
        core.append(row.get("coreMB", 0))
        ocr.append(row.get("ocrMB", 0))
    times = [t for t, _ in visits]
    post = []
    if len(confirmed) == 9:
        start = max(confirmed.values())
        post = [v for v in visits if v[0] > start]
    last_break = max(pauses, default=0)
    idle_visits = [v for v in visits if v[0] >= last_break]
    continuous = []
    for t, g in post:
        if t < last_break:
            continue
        if continuous and t - continuous[-1][0] > 60:
            continuous.clear()
        continuous.append((t, g))

    def span(series):
        return int(series[-1][0] - series[0][0]) if series else 0

    return {
        "start": int(times[0]) if times else 0,
        "end": int(times[-1]) if times else 0,
        "seconds": span(visits),
        "maxRead": largest(times),
        "maxGroup": [largest([t for t, g in visits if g == i]) for i in (1, 2, 3)],
        "count": len(visits),
        "rounds": sweep(visits),
        "idleMaxGroup": [largest([t for t, g in idle_visits if g == i]) for i in (1, 2, 3)],
        "idleSeconds": span(idle_visits),
        "idleRounds": sweep(idle_visits),
        "after": len(post),
        "extraActions": extra_actions,
        "afterRounds": sweep(post),
        "afterSeconds": span(post),
        "continuousSeconds": span(continuous),
        "continuousRounds": sweep(continuous),
        "pauses": manager["input"],
        "blocked": manager["paused"],
        "restarts": manager["restart"],
        "reloads": manager["reload"],
        "defers": phases["defer"],
        "queries": phases["query"],
        "routes": {str(38 + i): route for i, route in attempts.items()},
        "verified": len(confirmed),
        "invalid": mismatches[:10],
        "skipped": skipped,
        "coreMB": max(core, default=0),
        "ocrMB": max(ocr, default=0),
        "lastCoreMB": core[-1] if core else 0,
        "lastOcrMB": ocr[-1] if ocr else 0,
    }
