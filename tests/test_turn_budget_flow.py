"""用户原话、含糊金额、决策卡和异步生命周期的回归用例，不依赖外部模型。"""
import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from travel_agent.agent_models import AgentSession, ChatMessage, DecisionItem, ModelDecision
from travel_agent.budget_intent import BudgetLimit, BudgetState, TurnReading, interpret_budget
from travel_agent.semantic_context import prepare_turn, questions
from travel_agent.turn_intent import Access, Facts, TurnIntent


def reading(action="keep", evidence="", amount=None, **changes):
    """只模拟模型的结构化返回；证据、权限、跨轮数值与取消均交给正式服务代码。"""
    intent = TurnIntent(mode="plan", facts=Facts(origin="西安", destination="成都", days=2, travelers=2),
                        access=Access(**{k:False for k in Access.model_fields}), **changes)
    return TurnReading(action=action, intent=intent, turn=1, evidence=evidence,
                       limit=BudgetLimit(scope="total",amount=amount) if amount else None)


async def send(session, text, result):
    session.messages.append(ChatMessage(content=text))
    reader = AsyncMock(return_value=result)
    await prepare_turn(session, None, reader)
    return json.loads(reader.await_args.args[0])


async def test_unresolved_amount_recovered_and_confirmed_without_retyping():
    """数字只来自最初那条消息。跨重启、改期后确认不允许模型偷偷改金额。"""
    session = AgentSession()
    await send(session, "我们两个人坐动车一共1600", reading("unclear", "一共1600", 1600))
    assert session.budget_state.pending_amount == 1600
    assert session.intent.request(session).budget_cny is None
    session = AgentSession.model_validate_json(session.model_dump_json())
    ctx = await send(session, "推迟一天出发", reading())
    assert ctx["pending_amount"] == 1600 and session.budget_state.limit is None
    await send(session, "是两人整趟总额", reading("confirm", "两人整趟总额", 8888))
    assert session.intent.request(session).budget_cny == 1600
    assert session.budget_state.pending_amount is None


@pytest.mark.parametrize("change,expected", [("dismiss",4200),("set",3600),("clear",None),("reset",None)])
async def test_other_cost_cannot_replace_known_trip_limit(change,expected):
    session = AgentSession()
    await send(session, "整趟4200", reading("set","整趟4200",4200))
    await send(session, "大巴合计800", reading("unclear","合计800",800))
    assert session.intent.request(session).budget_cny==4200
    updates = {"dismiss":("那笔是车票",reading("dismiss","是车票")),
               "set":("新上限3600",reading("set","上限3600",3600)),
               "clear":("不限了",reading("clear","不限了")),
               "reset":("另开行程",reading(reset=True))}
    await send(session,*updates[change])
    assert session.intent.request(session).budget_cny == expected
    assert session.budget_state.pending_amount is None


async def test_no_fake_pending_confirmation():
    """不能从助手估价、跨行程金额或原话里截取的低位数字恢复预算。"""
    for result in (reading("confirm","确认"),reading("unclear","1800",1800)):
        session = AgentSession(messages=[ChatMessage(content="确认看到18000元")])
        with pytest.raises(RuntimeError,match="未能核对"):
            await interpret_budget(session,None,AsyncMock(return_value=result))


def test_optional_meal_question_does_not_replace_real_decisions():
    """无餐价、改排、总额明确都不能自动产生必答项，但用户主动要求先选择时保留。"""
    s = AgentSession(budget_state=BudgetState(through="user",intent=reading().intent,
        limit=BudgetLimit(scope="total",amount=1600)))
    meal = DecisionItem(topic="meal_budget",title="是否将午饭计入？")
    transport = DecisionItem(topic="transport",title="先选哪种交通？")
    d = ModelDecision(stage="plan_draft", message="有一项选择",summary="交通",decision_items=[meal,transport])
    assert questions(s,d)==[transport]
    s.intent.ask_meal_budget=True
    assert questions(s,d)==[meal,transport]


async def test_timeout_preserves_last_committed_state(monkeypatch):
    """缩短测试的等待窗口模拟超时，超时不能重取、部分写回或把旧数据变成新回答。"""
    import travel_agent.budget_intent as budget
    assert budget.TURN_TIMEOUT_SECONDS == 100
    monkeypatch.setattr(budget,"TURN_TIMEOUT_SECONDS",0.02)
    session = AgentSession(messages=[ChatMessage(content="我改主意了")])
    before=session.model_dump()
    reader = AsyncMock(side_effect=asyncio.sleep)
    async def delayed(_):
        await asyncio.sleep(10)
        return reading()
    reader.side_effect=delayed
    with pytest.raises(RuntimeError,match="超时"):
        await prepare_turn(session,None,reader,lambda _:None)
    assert reader.await_count==1 and session.model_dump()==before


async def test_cancel_slow_reader_stops_task_and_never_applies_old_facts():
    started=asyncio.Event()
    released=asyncio.Event()
    async def delayed(_):
        started.set()
        try:
            await asyncio.sleep(10)
        finally:
            released.set()
    session=AgentSession(messages=[ChatMessage(content="先去厦门")])
    task=asyncio.create_task(prepare_turn(session,None,delayed,lambda _:None))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert released.is_set() and session.budget_state is None


async def test_do_not_conflate_general_budget_with_a_previous_transport_clause():
    """分项名来自另一分句时只要求模型复判，不把数字强行升级为已确认预算。"""
    text = "骑车到湖边，三人一共2100"
    reader = AsyncMock(side_effect=[reading("unclear", text, 2100),reading("set","三人一共2100",2100)])
    state = await interpret_budget(AgentSession(messages=[ChatMessage(content=text)]),None,reader)
    assert state.limit.amount == 2100 and state.pending_amount is None
    correction = json.loads(reader.await_args.args[0])["correction"]
    assert correction["issues"][0]["code"] == "missing_scope"
