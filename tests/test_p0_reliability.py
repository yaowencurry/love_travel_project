"""P0 离线扩展集。真实 SDK 异常类型，合成消息和传输结果，不计入每日百题。"""
import asyncio
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from openai import APITimeoutError

from scripts.baseline.pressure import Admission
from travel_agent.agent_models import AgentSession, ChatMessage
from travel_agent.budget_intent import TurnReading, interpret_budget
from travel_agent.llm import LLMConfig, OpenAIChatClient, planning_schema
from travel_agent.run_metrics import Measurements, current, phase
from travel_agent.turn_intent import Access, Facts, TurnIntent


def intent(**facts):
    """初始不开放外部工具，验证改排不会重新取得权限。"""
    return TurnIntent(mode="plan", facts=Facts(**facts), access=Access(**dict.fromkeys(Access.model_fields, False)))


async def submit(session, text, reading):
    """通过真实的预算解析和跨轮状态提交入口，保留下一轮的原文定位。"""
    session.messages.append(ChatMessage(role="user", content=text))
    session.budget_state = await interpret_budget(session, None, AsyncMock(return_value=reading))
    return session.budget_state


async def test_p0_01_change_dates_and_people_after_reload():
    """P0-01 先改日期再改人数，保留出发地、目的地和人均口径，重算跨月结束日。"""
    s = AgentSession()
    original = intent(origin="南京", destination="杭州", travelers=2, start="2027-03-01", days=2)
    await submit(s, "南京去杭州，两人3月1日起两天，人均800，离线排", TurnReading(
        action="set", limit={"scope": "per_person", "amount": 800}, turn=1, evidence="人均800", intent=original))
    s = AgentSession.model_validate_json(s.model_dump_json())
    await submit(s, "改到3月31日，其他照旧", TurnReading(action="keep", intent=intent(start="2027-03-31")))
    changed = intent(travelers=3)
    changed.access.prices = True
    state = await submit(s, "加一人，其他照旧", TurnReading(action="keep", intent=changed))
    assert state.intent.facts.end == date(2027, 4, 1)
    trip = state.intent.request(s)
    assert (trip.origin, trip.destination, trip.days, trip.budget_cny) == ("南京", "杭州", 2, 2400)
    assert not state.intent.access.prices


async def test_p0_02_clear_and_reset():
    """P0-02 明确待定、删除条件、换行程时都不从旧稿补回。"""
    s = AgentSession()
    await submit(s, "南京去杭州，两人3月1日起两天", TurnReading(action="keep", intent=intent(
        origin="南京", destination="杭州", travelers=2, start="2027-03-01", days=2)))
    state = await submit(s, "日期和人数待定", TurnReading(action="keep", intent=intent(flexible=True, travelers=None)))
    assert not state.intent.facts.start and not state.intent.facts.travelers
    fresh = intent(destination="北京")
    fresh.reset = True
    state = await submit(s, "另开一趟去北京", TurnReading(action="keep", intent=fresh))
    assert not state.intent.facts.origin and not state.intent.facts.days


@pytest.mark.parametrize("failure,left,retries", [
    (httpx.ConnectTimeout, 30, 1), (httpx.ReadTimeout, 30, 0), (httpx.ConnectTimeout, 3, 0),
])
async def test_p0_03_only_retry_before_send(failure, left, retries):
    """P0-03 真实 SDK 包装的建连超时最多再试一次，不延长原时限，不重发已发送的请求。"""
    error = APITimeoutError(request=httpx.Request("POST", "https://example.invalid"))
    error.__cause__ = failure("fixture")
    create = AsyncMock(side_effect=error)
    client = OpenAIChatClient(LLMConfig(api_key="fixture"))
    client._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    metrics = Measurements()
    token = current.set(metrics)
    try:
        with phase("intent", until=asyncio.get_running_loop().time() + left), pytest.raises(APITimeoutError):
            await client._complete({})
        assert create.await_count == 1 + retries
        assert metrics.rules.get("gateway.connect_retry", 0) == retries
    finally:
        current.reset(token)


async def test_p0_04_stop_after_disconnected_jobs():
    """P0-04 成功响应打断连续失败。熔断后排空已入场请求，排队任务不能建目录。"""
    gate = Admission(1)
    lost = [{"seconds": 5, "cause": "ConnectTimeout"}] * 2
    async with gate.slot():
        gate.observe(lost)
        gate.observe([{"seconds": 4, "received": True}])
        gate.observe(lost)
        gate.observe(lost)
        assert not gate.stopped
        gate.observe(lost)
    async with gate.slot() as limit:
        assert limit is None and gate.active == 0


def test_p0_05_compact_schema_preserves_constraints():
    """P0-05 降低传输体积不能删掉真实标题或放宽日程、人数的校验。"""
    schema = planning_schema()
    day = schema["$defs"]["DayPlan"]
    assert "title" in day["required"] and day["properties"]["title"]["type"] == "string"
    assert "title" not in day
    assert schema["$defs"]["TripRequest"]["properties"]["travelers"]["maximum"] == 20
