"""Replay ten unconfigured group arrivals with Flask's test client and an isolated database."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "website"))
from test_purchase import Purchases
from random import SystemRandom
from hashlib import sha256


def run():
    rnd = SystemRandom()
    case = Purchases()
    case.setUp()
    try:
        case.schedule24("2026-12-21 20:10")
        labels = rnd.sample(
            [
                x + y
                for x in ["海棠", "明月", "景春", "三清", "泉水", "乌龙"]
                for y in ["打样", "案场", "配送", "订货", "茶叶", "展览"]
            ],
            10,
        )
        ev = [[label, "群聊", True, "有未读"] for label in labels]
        report = dict(
            scan=dict(visible=10, dots=10, other=0, total=1, skipped=0, page=0), events=ev
        )
        for i in range(2):
            assert case.b("scan25", **report).json["ok"]
        d = case.b().json["duty"]
        assert sorted(d["rooms"]) == [1, 2, 3] + list(range(5, 15)) and len(d["directory"]) == 10
        assert all(x[1:4] == ["客户群", 1, True] for x in d["directory"].values())
        body = {}
        for g in range(5, 15):
            body[g] = dict(
                case.body24,
                room=g,
                anchor=sha256(labels[g - 5].encode()).hexdigest()[:32],
                revision=1,
            )
            assert case.b("dutyNew", **body[g]).json["ok"]
        handoff = rnd.sample(list(body), 4)
        case.move24(298)
        for g in handoff:
            assert case.b("dutyStop", **body[g]).json["ok"]
        assert case.b().json["job"] is None
        case.move24(2)
        done = 0
        for g in sorted(set(body) - set(handoff)):
            for target in [4, g]:
                assert case.b("dutyCheck", **body[g]).json["ok"]
                job = case.b().json["job"]
                assert job["room"] == target and job["duty"]["group"] == labels[g - 5]
                assert (job["kind"] == "值班提醒") == (target == 4)
                for name in ("take", "submit", "confirmed"):
                    assert case.b(name, job).json["ok"]
                case.move24(31)
                done += 1
        case.move24(4 * 3600)
        for g in sorted(set(body) - set(handoff)):
            assert case.b("dutyNew", **dict(body[g], anchor="2" * 32)).json["ok"]
        assert case.b().json["job"] is None
        rows = case.b().json["duty"]["rows"]
        assert len([x for x in rows.values() if x["state"] == "已回复"]) == 6
        print(
            "Isolated groups",
            len(labels),
            "manual takeovers",
            len(handoff),
            "ordered notice and reply pairs",
            done // 2,
            "external sends",
            0,
        )
    finally:
        case.doCleanups()


if __name__ == "__main__":
    run()
