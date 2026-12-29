"""复现周六两天游被误判为一天，以及旧归档中城市占用日期答案的问题。"""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from travel_agent.agent_loop import AgentLoopRefiner, PlanningPaused
from travel_agent.agent_models import AgentSession, ChatMessage, DecisionItem, ModelDecision
from travel_agent.context_builder import AgentContextBuilder
from travel_agent.decision_policy import DecisionPolicy
from travel_agent.models import TripRequest
from travel_agent.travel_context import TravelContextProvider, TemporalContext

FRIDAY = datetime(2026, 12, 18, 23, 10, tzinfo=ZoneInfo("Asia/Shanghai"))


@pytest.mark.parametrize(("text", "days"), [
    ("周六去安吉玩两天", 2), ("周六两天一晚", 2), ("下周一出发，11天", 11), ("明天去玩三天两晚", 3),
    ("后天出发，2 日游", 2), ("周六到周日，原先计划三天", 2),
    ("周六去玩，提前两天订票", 1), ("周六出发，第2天去爬山", 1),
    ("2026-12-19 上午 - 2026-12-19 下午，原计划两天", 1),
])
def test_explicit_end_beats_duration(text, days):
    dates = TravelContextProvider().resolve_temporal_context(user_message=text, now=FRIDAY).date_range
    assert (dates.end - dates.start).days + 1 == days


def test_origin_is_not_a_date_and_legacy_answer_is_restored():
    policy = DecisionPolicy()
    origin = "确认当前卡片全部问题：\n- 出发城市：杭州"
    dates = "本轮只确认「出发时间」：周六"
    session = AgentSession(messages=[ChatMessage(role="user", content=x) for x in (dates, origin)],
                           answered_decisions={"travel_date": "杭州"})
    policy.record_user_decision(session, "继续")
    assert session.answered_decisions == {"origin": "杭州", "travel_date": "周六"}
    city = DecisionItem(title="出发城市", summary="出发日期会影响车票", recommended_option="杭州")
    assert policy._decision_key_for_item(city) == "origin"
    fresh = AgentSession()
    policy.record_user_decision(fresh, origin)
    assert fresh.answered_decisions == {"origin": "杭州"}


@pytest.mark.asyncio
async def test_replan_uses_original_weekday_and_full_range():
    # 在下周重试，仍应使用用户首次提问时的周六，并把相同的时间交给天气和行程复核。
    text = "确认当前卡片全部问题：\n- 重新规划：按原要求重新规划"
    session = AgentSession(messages=[
        ChatMessage(role="user", content="周六去安吉玩两天", created_at=FRIDAY),
        ChatMessage(role="user", content="确认当前卡片全部问题：\n- 出发城市：杭州", created_at=FRIDAY),
        ChatMessage(role="user", content=text),
    ], trip_request=TripRequest(origin="杭州", destination="安吉", travelers=3, days=2,
                                budget_cny=3000, interests=["亲子"]), answered_decisions={"travel_date": "杭州"})
    DecisionPolicy().record_user_decision(session, text)
    provider = TravelContextProvider(now_provider=lambda: FRIDAY.replace(day=24))
    ctx = await AgentContextBuilder(travel_context_provider=provider).build(
        session=session, stage="requirements_review", user_message=text,
        pending_decision=None, next_stage=None,
    )
    payload = ctx.payload
    assert payload["answered_decisions"] == {"origin": "杭州"}
    dates = payload["temporal_context"]["date_range"]
    assert (dates["start"], dates["end"]) == ("2026-12-19", "2026-12-20")
    assert payload["weather_context"]["date_range"] == dates
    actual = TemporalContext.model_validate(payload["temporal_context"])
    decision = ModelDecision(stage="plan_draft", message="草案", summary="两天游", temporal_context=actual)
    assert all(issue.instruction != "出行日期不一致" for issue in AgentLoopRefiner().review_issues("plan_draft", payload, decision))
    # 真正冲突仍应拦截，并给出可改日期的卡片，不能通过删除复核来消除死循环。
    actual.date_range.end = actual.date_range.start
    loop = AgentLoopRefiner()
    loop.max_iterations = 1
    with pytest.raises(PlanningPaused) as paused:
        await loop.refine(session=session, stage="plan_draft", payload=payload, decision=decision,
                          decide=None, emit_thinking=None)
    card = paused.value.card("plan_draft")
    assert card.decision_items[0].input_type == "date_range"
    assert "2026-12-20" in card.summary
