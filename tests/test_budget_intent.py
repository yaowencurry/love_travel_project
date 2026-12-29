"""预算来源、重放和模型边界。离线替身只模拟模型读数，不在产品内生成参考价。"""
import json
from unittest.mock import AsyncMock

import pytest

from travel_agent.agent import AgentService
from travel_agent.agent_models import AgentSession, ChatMessage, DecisionItem, ModelDecision
from travel_agent.budget_intent import BudgetLimit, BudgetReading, BudgetState, interpret_budget
from travel_agent.decision_policy import DecisionPolicy
from travel_agent.domain import PlanEvaluator, CandidatePlan
from travel_agent.models import BudgetSummary, TripRequest
from travel_agent.plan_store import JsonPlanStore
from tests.test_planning_loop import LocalResearch, ScriptedPlanner, draft


def change(text, amount, turn=1, scope="total"):
    return BudgetReading(action="set", evidence=text, turn=turn, limit=BudgetLimit(scope=scope, amount=amount))


@pytest.mark.asyncio
async def test_latest_user_amount_governs_review_and_survives_restart(tmp_path):
    """合成旧归档含 12000 元的旧答案。即使规划模型沿用旧字段，也不向用户推荐旧值。"""
    request = TripRequest(origin="杭州", destination="西安", days=1, travelers=3, budget_cny=12000)
    old = "确认当前卡片全部问题：\n- 总预算：12000"
    session = AgentSession(stage="plan_draft", trip_request=request, answered_decisions={"budget":"12000"},
                           messages=[ChatMessage(content=old), ChatMessage(role="assistant", content="已记下")])
    store = JsonPlanStore(tmp_path / "budget.json")
    store.save(session)
    decision = draft(valid=True, stage="final_confirmation")
    decision.extracted_request = request
    planner = ScriptedPlanner(decision)
    text = "调整一下，预算调整到 30000"
    planner.read_budget = AsyncMock(return_value=change(text, 30000, 2))
    service = AgentService(model_client=planner, plan_store=store, research_provider=LocalResearch(),
                           xhs_research_provider=LocalResearch())
    await service.add_message(session.id, message=text)
    await service.wait_for_idle()
    saved = store.get(session.id).session
    assert saved.stage == "completed" and not saved.pending_decision
    assert saved.result.budget.budget_cny == saved.trip_request.budget_cny == 30000
    assert saved.result.budget.status == "unverified"
    payload, = planner.calls
    assert payload["resolved_request"]["budget_cny"] == 30000
    assert "budget" not in payload["answered_decisions"]
    assert saved.messages[0].content == old
    assert (await interpret_budget(saved, None, planner.read_budget)).limit.amount == 30000
    planner.read_budget.assert_awaited_once()


@pytest.mark.asyncio
async def test_model_classifies_room_price_clear_and_per_person():
    session = AgentSession(messages=[ChatMessage(content="一人两千，玩两天")])
    reader = AsyncMock(side_effect=[
        change("一人两千", 2000, scope="per_person"), BudgetReading(action="keep"),
        BudgetReading(action="clear", turn=1, evidence="这次不设上限")])
    session.budget_state = await interpret_budget(session, None, reader)
    assert session.budget_state.limit.total(3) == 6000
    session.messages.append(ChatMessage(content="如果一晚3000呢？"))
    session.budget_state = await interpret_budget(session, None, reader)
    assert session.budget_state.limit.total(4) == 8000
    session.messages.append(ChatMessage(content="这次不设上限"))
    assert (await interpret_budget(session, None, reader)).limit is None
    assert json.loads(reader.call_args.args[0])["users"] == [{"turn":1, "text":"这次不设上限"}]


@pytest.mark.asyncio
async def test_no_assistant_evidence_or_truncated_number():
    session = AgentSession(messages=[ChatMessage(role="assistant", content="12000 元"),
                                     ChatMessage(content="最多 30000")])
    reader = AsyncMock(side_effect=[change("12000 元", 12000), change("3000", 3000)])
    with pytest.raises(RuntimeError, match="未能核对"):
        await interpret_budget(session, None, reader)
    assert session.budget_state is None


@pytest.mark.asyncio
async def test_no_limit_does_not_inherit_model_default(tmp_path):
    planner = ScriptedPlanner(ModelDecision(stage="requirements_review", message="请提供人数", summary="确认人数",
        extracted_request=TripRequest(origin="杭州",destination="西安",days=10,budget_cny=3000),
        decision_items=[DecisionItem(title="预算和行程长度怎么取舍？", budget_purpose="tradeoff",
                                     options=["提高预算", "缩短天数"]), DecisionItem(title="出行人数")]))
    planner.read_budget = AsyncMock(return_value=BudgetReading(action="keep"))
    service = AgentService(model_client=planner, plan_store=JsonPlanStore(tmp_path / "no-limit.json"),
                           research_provider=LocalResearch(), xhs_research_provider=LocalResearch())
    initial = await service.create_session("想去西安玩十天")
    await service.wait_for_idle()
    session = service.get_session(initial.id)
    assert session.trip_request.budget_cny is None
    assert [item.title for item in session.pending_decision.decision_items] == ["出行时间","出行人数"]
    assert BudgetSummary.from_quotes([], None).status == "unverified"


def test_tradeoff_requires_verified_cost_and_user_limit():
    request = TripRequest(origin="上海",destination="杭州",days=1)
    offer = CandidatePlan(id="one",title="单项",strategy="实价",summary="交通",
                          estimated_total_cny=1500,tradeoff="不含餐费")
    assert PlanEvaluator().evaluate(request,[offer],None) is None
    request.budget_cny = 1000
    state = BudgetState(through="user", limit=BudgetLimit(scope="total",amount=1000))
    session = AgentSession(budget_state=state)
    decision = ModelDecision(stage="budget_tradeoff", message="路线", summary="待核实", extracted_request=request,
                             decision_items=[DecisionItem(title="总预算",budget_purpose="set_limit")])
    assert not DecisionPolicy().decision_items_from_decision(decision, session)
    decision.plan_evaluation = PlanEvaluator().evaluate(request,[offer],None)
    item, = DecisionPolicy().decision_items_from_decision(decision, session)
    assert item.title == "预算取舍" and "1500" in item.summary and "1000" in item.summary
