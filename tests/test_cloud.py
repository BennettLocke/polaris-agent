import pytest

from polaris.cloud import apply_rule
from polaris.engine import Polaris
from polaris.fixtures import question


def test_apply_rule(tmp_path):
    p = Polaris(tmp_path)
    try:
        rule = lambda rev, m, pause=False: apply_rule(
            p, {"revision": rev, "minutes": m, "paused": pause}
        )
        rule(1, 5)
        p.dispatch("customer.message", "old", question())
        old = p.state()["pending"][0]
        rule(2, 3)
        assert old == p.state()["pending"][0] and old["revision"] == 1
        p.dispatch("customer.message", "staff", question("我来处理", "staff"))
        p.dispatch("customer.message", "new", question())
        waiting = p.state()["pending"][0]
        assert waiting["revision"] == 2 and 178 <= waiting["deadline"] - p.now() <= 180
        p.pause(True)
        rule(3, 3, True)
        rule(4, 3)
        assert p.get("paused") and not p.state()["pending"]
        p.pause(False)
        assert not p.get("paused")
        rule(5, 4, True)
        p.pause(False)
        assert p.get("paused")
        for rev, m in [(4, 2), (6, 0), (6, True), (5, 7)]:
            with pytest.raises(ValueError):
                rule(rev, m)
        assert p.get("timeout") == 4
    finally:
        p.close()
