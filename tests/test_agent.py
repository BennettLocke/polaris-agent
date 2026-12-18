import asyncio
from unittest.mock import patch

import pytest


def test_registered_rules(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    p = pytest.importorskip("parlant.sdk")
    from polaris.parlant_policy import register

    with (
        patch.object(p.Server, "create_agent", autospec=True) as create,
        patch.object(p.Agent, "create_policy", autospec=True) as rule,
    ):
        server = object.__new__(p.Server)
        agent = object.__new__(p.Agent)
        create.return_value = agent
        asyncio.run(register(server))
        assert rule.await_count >= 2
        assert rule.await_args_list[0].kwargs["evaluation_func"] == p.MATCH_ALWAYS
        assert len(rule.await_args_list[1].kwargs["tools"]) == 1
