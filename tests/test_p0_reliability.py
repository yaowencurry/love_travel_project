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


@pytest.mark.parametrize("raw,quote,amount", [
    ("三人共900，2027年3月14日", "三人共900", 900),
    ("预算１，２３０，２０２７年", "１，２３０", 1230),
    ("合计1,230,500,2028年", "1,230,500", 1230500),
])
def test_p0_06_budget_followed_by_year(raw, quote, amount):
    """P0-06 复现 M13-1。年份不能补成千分位，真实千分位也不能被拆开。"""
    from travel_agent.money_evidence import positions
    assert positions(raw, quote, amount)
    assert not positions(raw, raw, amount * 1000 + 202)
    assert not positions(raw, raw, 1)


async def test_p0_06_real_turn_and_followup():
    """沿用冻结 M13 原话。模拟模型仅返回实际摘录，核对服务端保留金额且无需纠错。"""
    from scripts.baseline.report import CASES
    original, change = next(c["messages"] for c in CASES if c["id"] == "M13")
    s = AgentSession(messages=[ChatMessage(role="user", content=original)])
    read = AsyncMock(return_value=TurnReading(action="set", evidence="三人共900", turn=1,
        limit=dict(scope="total", amount=900), intent=intent(
            origin="广州", destination="佛山", days=1, travelers=3, start="2027-03-14")))
    s.budget_state = await interpret_budget(s, None, read)
    read.assert_awaited_once()
    state = await submit(s, change, TurnReading(action="keep", intent=intent()))
    assert state.intent.request(s).budget_cny == 900


def test_p0_07_feedback_targets_unmet_slots_only():
    """P0-07 一条改排同时包含必去时段、删减和保留项。反馈只应包含实际缺口。"""
    from travel_agent.agent_loop import AgentLoopRefiner
    from travel_agent.agent_models import ModelDecision
    from travel_agent.models import DayPlan
    from travel_agent.review_questions import STALE_ROUTE
    from travel_agent.revision import stale_route

    payload = {"requires_revision": True, "turn_intent": {
        "required_visits": [{"place": "意风区"}, {"place": "北京", "day": 1, "period": "evening"}],
        "removed_places": ["水上公园"]}}
    day = DayPlan(day=1, title="北京", morning="逛意风区", afternoon="去水上公园", evening="休息")
    decision = ModelDecision(stage="plan_draft", message="回北京", summary="回北京", itinerary=[day])
    assert stale_route(decision, payload)
    revised = AgentLoopRefiner().refine_payload(payload, decision, [STALE_ROUTE.instruction], 2)
    instructions = revised["agent_loop"]["instruction"]
    assert all(term in instructions for term in ("第1天晚上", "北京", "水上公园"))
    assert "意风区" not in instructions
    day.afternoon, day.evening = "海河散步", "乘城际返回北京"
    assert not stale_route(decision, payload)


async def test_p0_08_meal_budget_requires_one_verbatim_clause():
    """P0-08 用 Q09 的真实输入模拟跨分句摘录。改正引用后仍只记录一顿饭的费用。"""
    import json
    from scripts.baseline.report import CASES

    original = next(c["messages"][0] for c in CASES if c["id"] == "Q09")
    session = AgentSession(messages=[ChatMessage(role="user", content=original)])
    meal = dict(category="meals", scope="total", purpose="cap", amount=120)
    answers = [TurnReading(action="keep", turn=1, expense=meal, expense_evidence=q, intent=intent())
               for q in ("两个人午餐，总预算120", "总预算120")]
    reader = AsyncMock(side_effect=answers)
    state = await interpret_budget(session, None, reader)
    correction = json.loads(reader.await_args.args[0])["correction"]["issues"][0]
    assert correction["code"] == "unverified_expense" and "一个分句" in correction["hint"]
    assert state.limit is None and [e.model_dump() for e in state.expenses] == [meal]
