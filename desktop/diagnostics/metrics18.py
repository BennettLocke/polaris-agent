"""Aggregate local numeric telemetry, never suggestions or message bodies."""

import json
from datetime import datetime


def measure(folder):
    out = {
        "reads": 0,
        "rounds": 0,
        "seconds": 0,
        "invalid": 0,
        "gaps": [0] * 3,
        "events": [],
        "generated": 0,
        "withdrawn": 0,
        "completed": 0,
        "resumed": 0,
        "slow": 0,
    }
    pending = {}
    last = {}
    states = {}
    seen = set()
    start = None
    path = folder / "reads.jsonl"
    if not path.is_file():
        return out
    with path.open("rb") as f:
        for line in f:
            try:
                row = json.loads(line)
                g = row["g"]
                ts = datetime.fromisoformat(row["at"]).timestamp()
                if g not in (1, 2, 3) or g in last and ts < last[g]:
                    raise ValueError()
                state = tuple(row[k] for k in ("judge", "preview", "withdrawn"))
                if not all(isinstance(x, int) for x in state):
                    raise ValueError()
            except (ValueError, KeyError, TypeError, AttributeError, OverflowError, OSError):
                out["invalid"] += 1
                continue
            out["reads"] += 1
            start = ts if start is None else start
            out["seconds"] = round(ts - start)
            gap = round(ts - last.get(g, ts), 1)
            out["gaps"][g - 1] = max(gap, out["gaps"][g - 1])
            out["slow"] += int(gap > 55)
            last[g] = ts
            seen.add(g)
            if len(seen) == 3:
                out["rounds"] += 1
                seen.clear()
            out["resumed"] += int(row.get("resumeFresh") or 0)
            if states.get(g) == state and not row.get("fresh"):
                continue
            old = states.get(g)
            states[g] = state
            if row.get("fresh") and state[0] != 4:
                pending.pop(g, None)
            if state[1] == 2 and state[0] in (2, 3) and not state[2]:
                if g not in pending:
                    out["generated"] += 1
                pending[g] = ts
            elif state[0] == 4 and state[2]:
                if old is None or old[0] != 4 or not old[2]:
                    out["withdrawn"] += 1
                when = pending.pop(g, None)
                if when is not None and 0 <= ts - when <= 300:
                    out["completed"] += 1
            elif state[0] not in (2, 3) or state[2]:
                pending.pop(g, None)
            if old is None and not any(state) and not row.get("fresh"):
                continue
            out["events"].append(
                {
                    k: row.get(k)
                    for k in (
                        "at",
                        "g",
                        "judge",
                        "preview",
                        "fresh",
                        "source",
                        "sku",
                        "latency",
                        "stock",
                        "withdrawn",
                        "right",
                        "staff",
                        "readState",
                        "badgeCheck",
                    )
                }
            )
            out["events"] = out["events"][-32:]
    return out
