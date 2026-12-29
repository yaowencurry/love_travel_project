"""安吉旧归档回放。只构造合成消息和行程，不保留线上会话标识或模型输出。"""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from travel_agent.agent import AgentService
from travel_agent.agent_models import AgentSession, AgentSnapshot, ChatMessage, ModelDecision
from travel_agent.agent_loop import PlanningPaused
from travel_agent.context_builder import AgentContextBuilder
from travel_agent.models import DayPlan, TripRequest
from travel_agent.plan_store import JsonPlanStore
from tests.test_planning_loop import LocalResearch, ScriptedPlanner

START = datetime(2026, 12, 24, 12, 8, tzinfo=ZoneInfo("Asia/Shanghai"))
DATES = "2026-12-26 上午 - 2026-12-27 下午"


def answer(value, title="重新规划"):
    """复用线上历史卡片提交格式，覆盖自定义输入和默认重试。"""
    return f"确认当前卡片全部问题：\n- {title}：{value}"


RETRY = answer("按原要求重新规划")
CHANGES = ["两天的活动", answer("1600"), answer(DATES, "出行时间"), RETRY,
           answer("1800"), answer("1800"), RETRY]


def day(index):
    if index == 2:
        return DayPlan(day=2, title="返程", morning="博物馆", afternoon="回家", evening="休息")
    return DayPlan(day=index, title="安吉", morning="室内乐园", afternoon="小镇", evening="休息")


def archived(changes):
    """复现旧的一日游已交付，后续多次失败只追加用户消息、没有新快照的状态。"""
    history = ["周六两大一小去安吉，想去HelloKitty乐园", "请确认孩子身高",
               answer("1 米以下免票", "孩子身高档位"), "已安排一日游", *changes]
    return AgentSession(
        stage="plan_draft" if changes else "completed",
        messages=[ChatMessage(role="assistant" if i in (1, 3) else "user", content=text, created_at=START)
                  for i, text in enumerate(history)],
        answered_decisions={"child_info": "1 米以下免票", **({"travel_date": DATES} if len(changes) >= 3 else {})},
        pending_decision=PlanningPaused("行程天数与已确认要求不一致").card("plan_draft") if changes else None,
        trip_request=TripRequest(origin="杭州富阳", destination="安吉 Hello Kitty 乐园", days=1,
                                 travelers=3, budget_cny=3000, interests=["亲子", "主题乐园", "自驾"]),
        snapshots=[AgentSnapshot(stage="completed", summary="一日游", itinerary=[day(1)])],
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("changes,days,budget", [
    (CHANGES[:1], 2, 3000), (CHANGES[:2], 2, 1600), (CHANGES[:3], 2, 1600),
    (CHANGES, 2, 1800), ([answer(DATES, "出行时间")], 2, 3000),
    ([*CHANGES, "改为三天"], 3, 1800), ([*CHANGES, "总预算改为 2200 元"], 2, 2200),
    (["1800", answer("1800", "酒店"), "提前两天订票"], 1, 3000),
    (["第2天安排什么", "酒店预算改为 800 元"], 1, 3000),
])
async def test_request_matches_weather_and_review(changes, days, budget):
    session = archived(changes)
    builder = AgentContextBuilder(research_provider=LocalResearch(), xhs_research_provider=LocalResearch())
    ctx = await builder.build(session=session, stage="plan_draft", user_message=changes[-1],
                              pending_decision=session.pending_decision, next_stage="budget_tradeoff")
    request = ctx.payload["resolved_request"]
    assert (request["days"], request["budget_cny"]) == (days, budget)
    dates = ctx.payload["temporal_context"]["date_range"]
    assert dates == ctx.payload["weather_context"]["date_range"]
    assert (dates["start"], dates["end"]) == ("2026-12-26", f"2026-12-{25+days}")
    assert (session.trip_request.days, session.trip_request.budget_cny) == (1, 3000)


@pytest.mark.asyncio
async def test_old_card_recovers_after_reload(tmp_path):
    """从持久化旧任务点击一次重试，核对工具、交付、回读，不允许多跑一轮。"""
    session = archived(CHANGES)
    store = JsonPlanStore(tmp_path / "plans.json")
    store.save(session)
    correct = session.trip_request.model_copy(update={"days": 2, "budget_cny": 1800})
    planner = ScriptedPlanner(ModelDecision(stage="final_confirmation", message="两日游", summary="安吉两日游",
                                            extracted_request=correct, itinerary=[day(1), day(2)]))
    service = AgentService(plan_store=store, model_client=planner, research_provider=LocalResearch(),
                           xhs_research_provider=LocalResearch())
    await service.add_message(session.id, message=RETRY, decision_id=session.pending_decision.id)
    await service.wait_for_idle()
    saved = store.get(session.id).session
    assert saved.stage == "completed" and saved.pending_decision is None
    assert (saved.trip_request.days, saved.result.budget.budget_cny) == (2, 1800)
    assert len(planner.calls) == 1 and len(saved.result.itinerary.days) == 2
    assert len(saved.snapshots[0].itinerary) == 1 and not saved.result.bookings


@pytest.mark.asyncio
async def test_conflict_is_editable_and_keeps_corrected_request(tmp_path):
    """模型连续返回旧草案时仍然拦截，保留修订，允许用户逐项改值。"""
    session = archived(CHANGES)
    store = JsonPlanStore(tmp_path / "conflict.json")
    store.save(session)
    stale = ModelDecision(stage="plan_draft", message="旧草案", summary="一日游",
                          extracted_request=session.trip_request, itinerary=[day(1)])
    planner = ScriptedPlanner(stale, stale, stale)
    service = AgentService(plan_store=store, model_client=planner, research_provider=LocalResearch(),
                           xhs_research_provider=LocalResearch())
    await service.add_message(session.id, message=RETRY, decision_id=session.pending_decision.id)
    await service.wait_for_idle()
    saved = store.get(session.id).session
    assert len(planner.calls) == 3 and len(saved.snapshots) == 1
    assert (saved.trip_request.days, saved.trip_request.budget_cny) == (2, 1800)
    assert [(i.title, i.options) for i in saved.pending_decision.decision_items] == [
        ("行程天数", ["2 天"]), ("总预算", ["1800 元"])]
    ctx = await service.context_builder.build(session=saved, stage="plan_draft", next_stage=None,
        user_message=answer("3\n- 总预算：2100", "行程天数"), pending_decision=saved.pending_decision)
    assert (ctx.resolved_request.days, ctx.resolved_request.budget_cny) == (3, 2100)
