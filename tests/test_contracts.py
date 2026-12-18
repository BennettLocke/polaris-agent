from polaris.engine import Polaris
from polaris.fixtures import ORDER, question
from polaris.maintenance import trace
from polaris.tools import Lookup


def test_purchase_trace_and_erp_receipt(tmp_path):
    agent = Polaris(tmp_path)
    agent.dispatch("purchase.required", "P1", ORDER)
    agent.approve(1)
    info = trace(agent, 1)
    assert info["warehouse"] == "W1" and info["revision"] == 1
    assert info["writeback"]["order_id"] == "S-018"
    assert info["writeback"]["target"] == "G-A"
    assert info["writeback"]["simulation"] is True
    assert len(info["writeback"]["fingerprint"]) == 64
    assert "山水红盒" not in str(info["writeback"])
    assert trace(agent, 2)["writeback"] is None


def test_intent_label_and_channel_isolation(tmp_path):
    agent = Polaris(tmp_path)
    for i, (channel, room) in enumerate([("wecom", "G-C"), ("qianniu", "QN-1")]):
        agent.dispatch(
            "customer.message",
            str(i),
            question(
                "定制500套多少钱，周五能发货吗，电话18001345678", "customer", False, channel, room
            ),
        )
    agent.tick(agent.now() + 800)
    rows = [trace(agent, t["id"]) for t in agent.state()["tasks"]]
    assert len(rows) == 2
    assert rows[0]["contact"] != rows[1]["contact"]
    for row in rows:
        assert {"报价", "定制", "交期"} <= set(row["intents"])
        assert "18001345678" not in str(row)
        assert row["next_step"] == "交给员工核对"


def test_change_erp_backend_does_not_change_permission_boundary(tmp_path):
    class EmptyWarehouse:
        def inventory(self, sku):
            return Lookup("empty", "该商品暂时无货。")

    agent = Polaris(tmp_path, inventory_provider=EmptyWarehouse())
    agent.dispatch("customer.message", "check", question("帮查红色库存", "owner", True))
    assert agent.state()["tasks"][0]["text"] == "该商品暂时无货。"
    assert not agent.state()["outbox_count"]
