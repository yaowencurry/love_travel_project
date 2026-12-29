"""离线验证个人模型接入，不依赖真实凭证，不产生模型费用。"""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from travel_agent.agent_models import ModelDecision
from travel_agent.llm import FallbackModelClient, LLMConfig, MissingLLMConfigError, OpenAIChatClient


@pytest.fixture
def deepseek(monkeypatch: pytest.MonkeyPatch) -> OpenAIChatClient:
    # 模拟开发机与个人配置共存。即使预置其他模型的凭据，也只能访问指定服务。
    monkeypatch.setenv("TRAVEL_AGENT_PROVIDER", "deepseek")
    monkeypatch.setenv("AIROUTER_API_KEY", "unused-gateway")
    monkeypatch.setenv("TRAVEL_AGENT_FALLBACK_API_KEY", "unused-backup")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-only-private")
    monkeypatch.delenv("DEEPSEEK_MODEL", raising=False)
    return OpenAIChatClient()


def test_deepseek_isolates_credentials(deepseek: OpenAIChatClient, monkeypatch: pytest.MonkeyPatch):
    config = deepseek.resolved_config
    assert config.api_key == "test-only-private"
    assert config.api_key not in repr(config)
    assert config.base_url == "https://api.deepseek.com"
    assert config.model == "deepseek-flash"
    assert not FallbackModelClient().has_fallback
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-v4-pro")
    assert LLMConfig.from_env().model == "deepseek-v4-pro"
    monkeypatch.delenv("DEEPSEEK_API_KEY")
    with pytest.raises(MissingLLMConfigError, match="DEEPSEEK_API_KEY"):
        LLMConfig.from_env()


@pytest.mark.asyncio
async def test_deepseek_json_contract_and_repair(deepseek: OpenAIChatClient):
    # 第一次返回合法 JSON 但缺必填字段，第二次应使用同一份 schema 修正。
    decision = ModelDecision(stage="requirements_review", message="请确认目的地", summary="确认行程")
    create = AsyncMock(side_effect=[
        SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])
        for text in ("{}", decision.model_dump_json(), '{"verdict":"无推荐","mentions":[]}')
    ])
    deepseek._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    assert await deepseek.decide(stage=decision.stage, payload={"user_message": "去杭州"}) == decision
    assert create.await_count == 3
    # 复核单独使用同一客户端，只读本轮证据。
    assert "证据审核员" in create.await_args_list[-1].kwargs["messages"][0]["content"]
    for call in create.await_args_list[:2]:
        request = call.kwargs
        assert request["response_format"] == {"type": "json_object"}
        assert request["extra_body"]["thinking"]["type"] == "disabled"
        assert "extracted_request" in request["messages"][0]["content"]
        assert json.loads(request["messages"][1]["content"])["payload"]["user_message"] == "去杭州"
        assert "test-only-private" not in str(request)


@pytest.mark.asyncio
async def test_deepseek_errors_do_not_leak_upstream_content(deepseek: OpenAIChatClient):
    # 服务商可能在鉴权错误中回显凭证片段，前端会持久化错误信息。
    class AuthError(Exception):
        status_code = 401

    create = AsyncMock(side_effect=AuthError("test-only-private"))
    deepseek._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    with pytest.raises(RuntimeError, match="密钥无效") as info:
        await deepseek.decide(stage="requirements_review", payload={})
    assert "test-only-private" not in str(info.value)
