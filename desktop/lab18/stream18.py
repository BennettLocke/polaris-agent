"""Exercise group continuity after OCR with no UI, network, model, or real archive."""

import json
import os
import sys
import tempfile
from pathlib import Path

if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("requires assertions")
    if Path("adaptive.py").is_file():
        # Packaged Reader15, B or local replay.
        home = Path.cwd()
    else:
        home = Path(__file__).resolve().parents[2] / "build" / "AutoIM" / "Reader15"
    release = Path(os.environ["PROGRAMDATA"]) / "Polaris-B" / "Lab18"
    if (release / "control/active.txt").is_file():
        version = (release / "control/active.txt").read_text("ascii").strip()
        modules = release / "versions" / version
    else:
        modules = home.parents[1] / "Lab18" / "Core"
        version = (modules.parent / "active.txt").read_text("ascii").strip()
    assert len(version) == 64 and all(k in "0123456789abcdef" for k in version)
    sys.path[:0] = [str(modules), str(home)]
    from scenario18 import NAMES, SIZE, Registry, Timeline, msg, w

    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "fiction"
        root.mkdir()
        registry = Registry(NAMES, (1, 2, 3))
        history = Timeline(root, registry)
        pages = {g: [f"历史样本{i}" for i in range(12)] for g in (1, 2, 3)}

        def sample(g, state):
            items = []
            marks = []
            for i, body in enumerate(pages[g]):
                item = msg(body)
                item.message.box = w.Box(326, 95 + i * 72, 526, 131 + i * 72)
                item.message.status = ""
                items.append(item)
                marks.append((body, "测试客户"))
            return history.observe(g, items, state, SIZE, marks, True)

        counts = [0] * 3
        restored = 0
        for g in pages:
            assert not sample(g, "base")["fresh"]
        for i in range(60):
            if i % 10 == 9:
                history = Timeline(root, registry)
            n = 1 + i % 5
            batch = [f"测试客户提问{i}-{j}" for j in range(n)]
            if n >= 2:
                batch[1] = batch[0]
            for g in pages:
                pages[g] = (pages[g] + batch)[-12:]
                report = sample(g, "base" if i % 10 == 9 else "append")
                assert report.get("checking") and not report["fresh"]
            for g in (3, 1, 2):
                report = sample(g, "idle")
                assert report["fresh"] == n and not report["lost"] and not report["possible"], (
                    i,
                    g,
                    n,
                    report["fresh"],
                    report["lost"],
                    report["possible"],
                )
                counts[g - 1] += report["fresh"]
                restored += history.meta["resumeFresh"]
                assert not sample(g, "idle")["fresh"]
        assert counts == [180] * 3 and restored == 18
        print(
            json.dumps(
                {
                    "revision": version,
                    "groups": counts,
                    "batches": 180,
                    "duplicatePairs": 144,
                    "restoredBatches": restored,
                    "cleanRereads": 180,
                    "ok": True,
                }
            )
        )
