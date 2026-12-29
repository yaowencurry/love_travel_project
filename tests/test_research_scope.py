"""覆盖真实对话中表达的周末偏好与攻略检索限制。"""
from datetime import datetime, timezone

import pytest

from travel_agent.agent_models import AgentSession, ChatMessage
from travel_agent.context_builder import AgentContextBuilder
from travel_agent.models import TripRequest
from travel_agent.research_policy import allows_research
from travel_agent.travel_context import TravelContextProvider


@pytest.mark.asyncio
async def test_search_opt_out_blocks_prefetch_and_model_tool(monkeypatch):
    """用户随后只选交通，不能恢复对攻略和笔记提供方的访问。"""
    request = TripRequest(origin="上海", destination="苏州", days=2, travelers=2, budget_cny=2000)
    session = AgentSession(trip_request=request, messages=[
        ChatMessage(role="user", content="周末玩两天，不联网查攻略，不预订。"),
        ChatMessage(role="assistant", content="请联网查攻略"),
    ])
    builder = AgentContextBuilder()

    async def unexpected(*args, **kwargs):
        pytest.fail("禁用检索时不应访问外部资料")

    monkeypatch.setattr(builder, "_search_travel_references", unexpected)
    monkeypatch.setattr(builder, "_search_xhs_photo_spots", unexpected)
    monkeypatch.setattr("travel_agent.source_pipeline.cli_research_event", unexpected)
    context = await builder.build(session=session, stage="plan_draft", user_message="高铁往返",
                                  pending_decision=None, next_stage=None)
    assert "travel_references" not in context.payload["available_tools"]
    assert context.payload["travel_references"] == context.payload["note_sources"] == []
    assert await builder.observe(session, request, "travel_references", context) == []
    assert allows_research(session, "现在可以联网查攻略")
    assert not allows_research(session, "请联网查天气，不要查攻略")


def test_unspecified_weekend_does_not_lock_dates():
    """周末偏好保留待确认，明确本周或下周仍按自然周解析。"""
    now = datetime(2026, 12, 19, 10, tzinfo=timezone.utc)
    provider = TravelContextProvider()
    def dates(text: str):
        return provider.resolve_temporal_context(user_message=text, now=now).date_range
    assert dates("周末去苏州两天，先帮我选日期") is None
    assert dates("这个周末去苏州").start.day == 19
    assert dates("下周末去苏州").start.day == 26


@pytest.mark.asyncio
async def test_blocking_notes_does_not_disable_requested_guides(monkeypatch):
    """网页和笔记的开关按渠道生效，下一阶段也要沿用用户限制。"""
    text = "明天上海到杭州两天，查询联网攻略、不查小红书、不查价、不预订"
    session = AgentSession(trip_request=TripRequest(origin="上海", destination="杭州", days=2),
                           messages=[ChatMessage(role="user", content=text)])
    calls = []

    async def web(*args):
        calls.append("web")
        return []

    async def blocked(*args, **kwargs):
        pytest.fail("用户已禁止检索笔记")

    builder = AgentContextBuilder()
    monkeypatch.setattr(builder, "_search_travel_references", web)
    monkeypatch.setattr(builder, "_search_xhs_photo_spots", blocked)
    monkeypatch.setattr("travel_agent.source_pipeline.cli_research_event", blocked)
    await builder.build(session=session, stage="plan_draft", user_message="确认继续",
                        pending_decision=None, next_stage=None)
    assert calls == ["web"]
    assert not allows_research(session, "不要联网，不查小红书")


def test_first_turn_guide_target_only_uses_known_cities():
    """只发已识别地名，未确定路线、未要求检索和仅限笔记的请求不发网页查询。"""
    from travel_agent.research_policy import initial_guide_target
    text = "查询联网攻略、不查小红书"
    target = initial_guide_target([text], ["杭州", "苏州"])
    assert target.model_dump() == {"destination": "杭州、苏州", "days": 2}
    assert not initial_guide_target([text], ["杭州", "某某私宅"])
    assert not initial_guide_target(["只查小红书", text], ["杭州"])
    assert not initial_guide_target(["明天去杭州"], ["杭州"])
    assert not allows_research(AgentSession(), "不要查询联网攻略")
