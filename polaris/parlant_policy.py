"""Optional Parlant 4 bridge. Never starts a model or a server at import time."""

import parlant.sdk as p

from .model import POLICY, STOCK
from .tools import SimulationTools


@p.tool
async def check_stock(context: p.ToolContext, sku: str) -> p.ToolResult:
    """查询虚构商品的可售状态。山水红盒为 BX01，缺货样品为 TN00。"""
    lookup = SimulationTools().call("customer_reply", "inventory", sku)
    return p.ToolResult(data={"status": lookup.status, "summary": lookup.message})


async def register(server: p.Server) -> p.Agent:
    agent = await server.create_agent(
        id="polaris-demo",
        name="北极星",
        instructions="只为模拟会话准备一句简短中文建议。只使用提供的商品信息，不能发送消息。",
        output_mode=p.OutputMode.BLOCK,
    )
    await agent.create_policy(
        title="客服边界",
        evaluation_func=p.MATCH_ALWAYS,
        content=POLICY,
    )
    await agent.create_policy(
        title="核对库存",
        tools=[check_stock],
        content=STOCK,
    )
    return agent


async def demo_context():
    # Embedded SDK policy evaluation. No HTTP server or second reply path.
    context = p.ToolContext(agent_id="polaris-demo", customer_id="demo", session_id="demo")
    policies = []
    for name, content in (("safety", POLICY), ("inventory", STOCK)):
        rule = p.Policy(
            id=name,
            groups=[],
            metadata={},
            _server=None,
            _container=None,
            _store_provider=None,
            content=content,
        )
        evaluation = await p.MATCH_ALWAYS(context, rule)
        if evaluation.is_relevant:
            policies.append(rule.content)
    if len(policies) != 2:
        raise PermissionError
    result = await check_stock(context, sku="BX01")
    return " ".join(policies), result.data
