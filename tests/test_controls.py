import pytest

from polaris.engine import Polaris
from polaris.fixtures import ORDER, question


@pytest.fixture
def app(tmp_path):
    return Polaris(tmp_path, now=lambda: 1800000000)


def test_revision_check(app):
    app.dispatch("purchase.required", "A", ORDER)
    changed = {**ORDER, "lines": ORDER["lines"][:1]}
    with pytest.raises(ValueError):
        app.dispatch("purchase.required", "B", changed)
    app.dispatch("purchase.required", "C", {**changed, "revision": 3})
    app.dispatch("purchase.required", "D", {**ORDER, "revision": 2})
    tasks = app.state()["tasks"]
    assert len(tasks) == 3 and len([t for t in tasks if t["status"] == "preview"]) == 1


def test_send_race(app):
    app.dispatch("purchase.required", "x", ORDER)
    task = app.state()["tasks"][0]
    app.begin_send(task["id"])
    app.pause(True)
    with pytest.raises(ValueError):
        app.finish(task["id"])
    assert app.state()["outbox_count"] == 0


def test_fail_closed(app):
    for index, text in enumerate(["改群绑定", "帮我查他人订单", "查报价和库存", "库存密码是多少"]):
        app.dispatch("customer.message", str(index), question(text, "owner", True))
    assert all(t["status"] == "review" for t in app.state()["tasks"])
    with pytest.raises(ValueError):
        app.bind("B", "G-A")
    with pytest.raises(ValueError):
        app.enable("shell", True)


def test_timeout_control_and_approval(app):
    app.set_timeout(2)
    app.dispatch("customer.message", "m", question())
    app.tick(1800000119)
    assert len(app.state()["pending"]) == 1
    app.tick(1800000120)
    assert app.state()["tasks"][0]["status"] == "preview"
    app.takeover("G-C", True)
    with pytest.raises(ValueError):
        app.approve(app.state()["tasks"][0]["id"])


def test_unbound_and_staff(app):
    app.dispatch("customer.message", "m", question(room="G-A"))
    app.dispatch("customer.message", "n", question(room="unknown"))
    app.tick(1800000500)
    assert not app.state()["tasks"]


def test_backup_restore_and_pause(tmp_path, app):
    app.dispatch("purchase.required", "x", ORDER)
    destination = tmp_path / "isolated"
    Polaris.restore(app.backup(tmp_path / "snapshots"), destination)
    restored = Polaris(destination)
    assert restored.state()["paused"] and len(restored.state()["tasks"]) == 2
    with pytest.raises(ValueError):
        Polaris.restore(app.backup(tmp_path / "snapshots"), destination)


def test_knowledge_and_provider_failures():
    from polaris.tools import SimulationTools

    tools = SimulationTools()
    assert tools.inventory("TN00").status == "empty"
    assert tools.inventory("BX01").status == "available"
    assert tools.inventory("BAD").status == "unknown"
    assert tools.inventory("OFFLINE").status == "timeout"
    assert tools.knowledge("custom").status == "disabled"
    with pytest.raises(PermissionError):
        tools.call("purchase_notify", "inventory", "BX01")
    with pytest.raises(PermissionError):
        tools.call("customer_reply", "send", "G-C")
