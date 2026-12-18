from datetime import date

import httpx
import pytest

from polaris.engine import Polaris
from polaris.fixtures import ORDER, question
from polaris.tools import SimulationTools


def test_modes_and_paused_channel(tmp_path):
    e = Polaris(tmp_path)
    e.set_mode("observe")
    e.dispatch("purchase.required", "e", ORDER)
    with pytest.raises(ValueError):
        e.approve(1)
    e.set_mode("auto")
    e.dispatch("customer.message", "q", question("在吗", channel="qianniu", room="QN-1"))
    assert e.state()["outbox_count"] == 1
    e.dispatch("purchase.required", "new", {**ORDER, "order_id": "X"})
    assert e.state()["outbox_count"] == 1
    e.channel("wecom", False)
    e.dispatch("customer.message", "a", question())
    e.channel("wecom", True)
    e.tick(2000000000)
    assert not [t for t in e.state()["tasks"] if t["status"] == "preview"]


def test_chat_isolation_and_data_sources(tmp_path):
    e = Polaris(tmp_path)
    for i, (query, expected) in enumerate(
        [("查缺货样品", "没有现货"), ("查未知商品", ""), ("查受限商品", ""), ("查故障商品", "")]
    ):
        e.dispatch("customer.message", str(i), question(query, "owner", True))
        t = e.state()["tasks"][0]
        assert (
            (expected in t["text"] and t["status"] == "preview")
            if expected
            else (t["status"] == "review" and not t["text"])
        )
    tools = SimulationTools()
    assert tools.knowledge("包装说明", "external").status == "available"
    assert tools.knowledge("仓库流程", "external").status == "denied"
    assert tools.knowledge("仓库流程", "internal").status == "available"
    assert tools.knowledge("仓库流程", "internal", date(2031, 1, 1)).status == "expired"


def test_untrusted_mimo_endpoint_refused(tmp_path):
    from polaris.model import MiMo

    (tmp_path / ".env").write_text("MIMO_API_KEY=test", "utf-8")
    (tmp_path / "config.yaml").write_text(
        "llm: {base_url: 'https://invalid.example', model: mimo-v2.5-pro}", "utf-8"
    )
    with pytest.raises(ValueError):
        MiMo.from_website(tmp_path)


@pytest.mark.parametrize(
    "case,outcome", [("success", "draft"), ("bad", "review"), ("timeout", "timeout")]
)
def test_agent_probe_offline(tmp_path, monkeypatch, case, outcome):
    monkeypatch.chdir(tmp_path)
    pytest.importorskip("parlant.sdk")
    from polaris.model import MiMo

    a = Polaris(tmp_path)

    def provider(req):
        assert req.url.host == "token-plan-cn.xiaomimimo.com"
        assert "BX01" in req.content.decode()
        if case == "timeout":
            raise httpx.ReadTimeout("secret")
        return httpx.Response(
            200,
            json={
                "content": [
                    {
                        "type": "text",
                        "text": "山水红盒有现货，请问您需要多少套？"
                        if case == "success"
                        else "成本15元，保证今天发货",
                    }
                ],
                "usage": {"input_tokens": 20, "output_tokens": 10},
            },
        )

    result = a.probe(MiMo("test", transport=httpx.MockTransport(provider)))
    assert result["outcome"] == outcome and "secret" not in str(a.state())
    if case == "success":
        assert result["input_tokens"] == 20 and result["cost"] is None
    assert not a.state()["outbox_count"] and not a.state()["tasks"]


def test_inflight_takeover_discards_model_result(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    pytest.importorskip("parlant.sdk")
    from polaris.model import MiMo

    a = Polaris(tmp_path)

    def provider(req):
        a.takeover("G-C", True)
        a.takeover("G-C", False)
        return httpx.Response(
            200, json={"content": [{"type": "text", "text": "山水红盒有现货，请问需要多少套？"}]}
        )

    result = a.probe(MiMo("test", transport=httpx.MockTransport(provider)))
    assert result["outcome"] == "superseded" and not result["draft"]


def test_website_model_upgrade(tmp_path):
    from polaris.model import MODEL, MiMo

    (tmp_path / ".env").write_text("MIMO_API_KEY=test", "utf-8")
    (tmp_path / "config.yaml").write_text(
        "llm: {base_url: 'https://token-plan-cn.xiaomimimo.com/anthropic', model: mimo-v2.5-pro}",
        "utf-8",
    )
    assert MiMo.from_website(tmp_path)
    assert MODEL == "mimo-v2.6-pro"
