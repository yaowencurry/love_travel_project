"""只用合成凭据和模拟客户端。验证异步隔离、配置缺失与失败时的计费边界。"""

import asyncio
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient

from travel_agent import api, llm
from travel_agent.agent import AgentService
from travel_agent.model_access import personal_key
from travel_agent.plan_store import JsonPlanStore
from tests.test_agent_api import ApiFakeModelClient

PATH = "/api/agent/sessions"
SAMPLE = "sk-synthetic-a"
OTHER = "sk-synthetic-b"


def auth(key):
    return {"Authorization": "Bearer " + key}


def test_reject_before_persist(monkeypatch):
    """代理丢头、畸形请求和非 DeepSeek 网关都必须在创建会话前失败。"""
    monkeypatch.setenv("TRAVEL_AGENT_PROVIDER", "airouter")
    with closing(TestClient(api.app)) as c:
        for headers, code in [({}, 400), (auth("invalid"), 400), (auth(SAMPLE), 409)]:
            r = c.post(PATH+"?personal=1", headers=headers, json={"message": "杭州"})
            assert r.status_code == code and SAMPLE not in r.text and "invalid" not in r.text
        # 多个辅助入口都要防止请求代理剥离用户鉴权头后意外消耗平台额度。
        for path in ("/api/planning/guide", "/api/plans/example/slot-suggestion",
                     "/api/plans/example/note-import/preview", PATH + "/example/messages"):
            assert c.post(path+"?personal=1", json={}).status_code == 400


@pytest.mark.asyncio
async def test_isolated_tasks_and_next_turn(monkeypatch, tmp_path):
    """两个浏览器请求同时返回后才释放模型任务。后续对话可以换密钥或切回默认。"""
    monkeypatch.setenv("TRAVEL_AGENT_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "platform-test")
    store = JsonPlanStore(tmp_path / "plans.json")
    service = AgentService(plan_store=store)
    monkeypatch.setattr(api, "agent_service", service)
    gate = asyncio.Event()
    observed = []
    fake = ApiFakeModelClient()

    async def decide(self, *, stage, payload):
        await gate.wait()
        config = self.resolved_config
        assert config.base_url == "https://api.deepseek.com"
        assert config.api_key not in str(payload)
        observed.append(config.api_key)
        return await fake.decide(stage=stage, payload=payload)

    # 意图识别也必须绑定当次个人凭据，不能复用其他请求或共享客户端。
    budgets = []
    async def read_budget(self, context):
        budgets.append(self.resolved_config.api_key)
        return llm.BudgetReading(action="keep")

    monkeypatch.setattr(llm.OpenAIChatClient, "read_budget", read_budget)
    monkeypatch.setattr(llm.OpenAIChatClient, "decide", decide)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="https://test") as c:
        async def start(key):
            res = await c.post(PATH+"?personal=1", headers=auth(key), json={"message":"杭州，不联网"})
            assert personal_key.get() is None and res.status_code == 200
            return res.json()["id"]

        # 同一浏览器的两个并发请求共享设备票据，但每个任务必须使用各自的模型凭据。
        await c.get("/api/source-accounts")
        ids = await asyncio.gather(start(SAMPLE), start(OTHER))
        gate.set()
        await asyncio.gather(*(task for sid in ids for task in service.tasks[sid]))
        assert sorted(observed) == sorted(budgets) == sorted([SAMPLE, OTHER])
        for key in (OTHER, None):
            r = await c.post(PATH+"/"+ids[0]+"/messages", headers=auth(key) if key else {},
                             json={"message":"调整预算，不联网"})
            assert r.status_code == 200
            await asyncio.gather(*service.tasks[ids[0]])
            assert observed[-1] == budgets[-1] == (key or "platform-test")
        saved = (tmp_path / "plans.private.json").read_text()
        assert all(secret not in saved for secret in [SAMPLE, OTHER, "platform-test"])
        assert personal_key.get() is None


@pytest.mark.asyncio
async def test_private_failure_never_uses_shared_clients(monkeypatch, tmp_path):
    """模拟上游错误回显密钥，检查对话、事件、归档及清理。平台甚至无需配置密钥。"""
    monkeypatch.setenv("TRAVEL_AGENT_PROVIDER", "deepseek")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    shared, backup = AsyncMock(), AsyncMock()
    model = llm.FallbackModelClient(primary=shared, fallback=backup)
    service = AgentService(plan_store=JsonPlanStore(tmp_path / "plans.json"), model_client=model)
    monkeypatch.setattr(api, "agent_service", service)
    closed = AsyncMock()

    class Unauthorized(Exception):
        status_code = 401

    def sdk(self):
        assert self.resolved_config.api_key == SAMPLE and not model.has_fallback
        failure = AsyncMock(side_effect=Unauthorized(SAMPLE))
        self._client = SimpleNamespace(close=closed, chat=SimpleNamespace(completions=SimpleNamespace(create=failure)))
        return self._client

    monkeypatch.setattr(llm.OpenAIChatClient, "client", property(sdk))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="https://test") as c:
        res = await c.post(PATH+"?personal=1", headers=auth(SAMPLE), json={"message":"杭州，不联网"})
        sid = res.json()["id"]
        await asyncio.gather(*service.tasks[sid])
        data = (await c.get(PATH+"/"+sid)).text
        assert "个人 DeepSeek 密钥无效" in data
        assert SAMPLE not in data + (tmp_path / "plans.private.json").read_text()
    closed.assert_awaited_once()
    shared.decide.assert_not_awaited()
    backup.decide.assert_not_awaited()
