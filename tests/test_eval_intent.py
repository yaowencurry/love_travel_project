"""固定日报的反例与扩展题。使用自建输入模拟工具和回复，不联网、不改历史基线。"""
import asyncio
from unittest.mock import AsyncMock

import pytest

from scripts.baseline.diagnose import money_scope, preserved_advice
from scripts.baseline.extension import CASES, check
from scripts.baseline.pressure import Admission, Window
from travel_agent.agent_models import AgentSession, ChatMessage
from travel_agent.budget_intent import TurnReading, interpret_budget
from travel_agent.turn_intent import Access, Facts, TurnIntent


def test_pressure_reduces_new_tasks_and_recovers_gradually():
    """超时或限流降低后续并发，不以失败重试代替原始结果。"""
    window = Window(12)
    assert window.limit == 6
    window.observe([dict(seconds=61, received=True)])
    assert window.limit == 3
    window.observe([dict(seconds=1, status=429)])
    assert window.limit == 1
    for _ in range(3):
        window.observe([dict(seconds=4, received=True)])
    assert window.limit == 2
    for _ in range(150):
        window.observe([dict(seconds=5, received=True)])
    assert window.limit == 12


async def test_cancellation_releases_slot():
    """运行中的任务被取消后，队列中的下一项仍可进入。"""
    gate = Admission(1)
    entered = asyncio.Event()
    async def wait_for_cancel():
        async with gate.slot():
            entered.set()
            await asyncio.Event().wait()
    task = asyncio.create_task(wait_for_cancel())
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert gate.active == 0
    async with gate.slot():
        assert gate.active == 1


def test_consultation_requires_actual_preservation():
    """咨询不要求重发快照，也不能把真正改变了人数或偷偷查价当成功。"""
    turns = [dict(trip=dict(travelers=2,budget_cny=2000),days=[dict(title="天一阁")],
                  quotes=[],answers=["原来两人"])]
    turns.append({**turns[0],"answers":["原来两人","三人多一张票，保持两人"]})
    events = [dict(event="agent.message", data=dict(role="user"))]
    assert not check("E03", turns, dict(events=events))
    for turn in turns:
        turn.update(result=True, stage="completed")
    date_range = dict(start="2027-03-20", end="2027-03-21")
    archive = dict(events=events, result={"days":2}, snapshots=[dict(temporal_context=dict(date_range=date_range))])
    assert check("E03", turns, archive)
    assert not check("E03", turns, {**archive, "result": None})
    turns[-1]["trip"] = dict(travelers=3)
    assert not preserved_advice(turns,events)
    turns[-1]["trip"] = turns[0]["trip"]
    events.append(dict(event="agent.tool",data=dict(tool="quote_hotels")))
    assert not preserved_advice(turns,events)


def intent(**kwargs):
    return TurnIntent(mode="plan", facts=Facts(travelers=3), access=Access(**{
        key:False for key in Access.model_fields}), **kwargs)


async def turn(session, text, **fields):
    """编排层使用真实原文校验，只有模型的中间语义由测试提供。"""
    session.messages.append(ChatMessage(content=text))
    result = TurnReading(turn=1, intent=fields.pop("intent",intent()), **fields)
    session.budget_state = await interpret_budget(session, None, AsyncMock(return_value=result))
    return session.budget_state


async def test_total_and_expense_survive_date_change():
    session = AgentSession()
    text, update = CASES[1]["messages"]
    expense = dict(category="transport",purpose="cap",scope="total",amount=900)
    await turn(session,text,action="set",limit=dict(scope="total",amount=2800),
               evidence="整个行程最多2800",expense=expense,expense_evidence="往返高铁预算共900")
    restored = AgentSession.model_validate_json(session.model_dump_json())
    state = await turn(restored, update, action="keep")
    assert state.limit.amount==2800 and money_scope(state.model_dump(),{},900)=="交通"
    assert money_scope(state.model_dump(),dict(budget_cny=900),900)=="口径冲突"
    reset = await turn(restored,"新行程",action="keep",intent=intent(reset=True))
    assert not reset.expenses and reset.limit is None


async def test_expense_requires_exact_amount():
    with pytest.raises(RuntimeError, match="未能核对"):
        await turn(AgentSession(),"高铁合计1800",action="keep",expense_evidence="高铁合计1800",
                   expense=dict(category="transport",purpose="reference",scope="total",amount=800))


async def test_per_person_confirmed_without_reentering_number():
    s = AgentSession()
    original, reply = CASES[3]["messages"]
    await turn(s,original,action="unclear",unclear_basis="people",
               limit=dict(scope="total",amount=3000),evidence="预算3000")
    assert s.budget_state.pending_basis=="people" and not s.budget_state.limit
    state = await turn(s, reply, action="confirm", evidence="人均", confirmed_scope="per_person")
    assert state.limit.total(3)==9000 and not state.pending_amount


def test_extension_stays_separate_from_v1():
    from scripts.baseline.report import CASES as original
    assert len(CASES)==len({c["id"] for c in CASES})==10
    assert not {c["id"] for c in CASES}.intersection(c["id"] for c in original)


def test_reschedule_requires_new_delivery():
    """金额、日期都已更新也可能仍是旧草稿，第二次提交后必须有独立的交付事件。"""
    final = dict(stage="completed", days=[{}, {}], trip=dict(budget_cny=2800))
    budget = dict(intent=dict(facts=dict(start="2027-05-22")),
                  expenses=[dict(category="transport", amount=900, purpose="cap")])
    delivered = [dict(event="agent.snapshot"), dict(event="agent.completed")]
    events = [*delivered, dict(event="agent.message", data=dict(role="user"))]
    session = dict(events=events, budget_state=budget)
    assert not check("E02", [{}, final], session)
    events.extend(delivered)
    assert check("E02", [{}, final], session)


def test_per_person_score_requires_calculated_total():
    """意图中的人均数正确但最终上限未乘人数，也应记为未通过。"""
    events = [dict(event="agent.decision_required", data=dict(decision_items=[dict(topic="budget")]))]
    session = dict(events=events, budget_state=dict(limit=dict(scope="per_person", amount=3000)))
    trip = dict(travelers=3, budget_cny=3000)
    assert not check("E04", [{}, dict(trip=trip)], session)
    trip["budget_cny"] = 9000
    assert check("E04", [{}, dict(trip=trip)], session)
