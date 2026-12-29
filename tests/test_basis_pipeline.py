"""同步屏障证明网页和笔记可以同时运行，模拟外部服务避免真实账号依赖。"""

import asyncio

import pytest

from travel_agent.agent_models import AgentSession
from travel_agent.models import TripRequest
from travel_agent.research import TravelReference
from travel_agent.source_pipeline import parallel_sources
from travel_agent.xhs_cli import NoteResearchResult, XhsCliResearchProvider


@pytest.mark.asyncio
async def test_concurrent(monkeypatch):
    a, b = asyncio.Event(), asyncio.Event()
    channel = XhsCliResearchProvider(command="synthetic")

    async def notes(*args):
        a.set()
        await b.wait()
        return NoteResearchResult(outcome="failed", reason="timeout")

    async def web(*args):
        b.set()
        await a.wait()
        return [TravelReference(title="测试", url="https://example.org", query="杭州", summary="合成")]

    monkeypatch.setattr(channel, "research", notes)
    async with asyncio.timeout(2):
        data = await parallel_sources(
            web,
            channel,
            AgentSession(),
            TripRequest(origin="上海", destination="杭州", days=2),
            ["杭州并行查攻略"],
        )
    assert len(data.web) == 1 and not data.notes and "仅有网页" in data.explanation


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,count",
    [
        ("从上海到杭州西湖，2人两天，只查小红书，停车入口", 1),
        ("从上海到杭州西湖，先查小红书，不联网", 0),
        ("从上海到杭州西湖，不查小红书", 0),
        ("从上海到杭州西湖，先只比预算", 0),
    ],
)
async def test_first_turn_notes_without_trip(monkeypatch, text, count):
    from travel_agent.context_builder import AgentContextBuilder

    channel = XhsCliResearchProvider(command="synthetic")
    calls = []

    async def notes(target, messages):
        calls.append(target.destination)
        return NoteResearchResult(outcome="not_authenticated", reason="not_authenticated")

    monkeypatch.setattr(channel, "research", notes)
    builder = AgentContextBuilder(xhs_research_provider=channel)
    context = await builder.build(
        session=AgentSession(),
        stage="requirements_review",
        user_message=text,
        pending_decision=None,
        next_stage=None,
    )
    assert calls == ["杭州西湖"] * count
    assert context.resolved_request is None and "quotes" not in context.payload["available_tools"]
