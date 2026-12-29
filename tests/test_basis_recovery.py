"""对检索提供方使用合成返回值，确认冷却和缓存不改变真实调用语义。"""

import asyncio
from datetime import timedelta

import pytest

from travel_agent.agent_models import AgentSession, ChatMessage, XhsNoteExample
from travel_agent.models import TripRequest
from travel_agent.note_research import cli_research_event
from travel_agent.xhs_cli import NoteResearchResult, XhsCliResearchProvider

trip = TripRequest(origin="上海", destination="杭州", days=2)
note = XhsNoteExample(title="河边", excerpt="有步道", url="https://www.xiaohongshu.com/explore/ab")


class Source(XhsCliResearchProvider):
    def __init__(self):
        self.calls = 0

    async def research(self, request, messages):
        self.calls += 1
        return NoteResearchResult(notes=[note], outcome="found", searched=True)


async def primed(message):
    provider = Source()
    session = AgentSession()
    session.events.append(await cli_research_event(provider, session, trip))
    session.messages.append(ChatMessage(role="user", content=message))
    return provider, session


@pytest.mark.asyncio
async def test_force_refresh():
    source, s = await primed("刷新笔记")
    assert not (await cli_research_event(source, s, trip)).data["cached"]
    assert source.calls == 2


@pytest.mark.asyncio
async def test_expires():
    source, s = await primed("只用5分钟内的笔记")
    s.events[0].created_at -= timedelta(minutes=6)
    assert not (await cli_research_event(source, s, trip)).data["cached"]
    assert source.calls == 2


@pytest.mark.asyncio
async def test_login():
    source, s = await primed("已重新登录小红书")
    s.events[0].data.update(outcome="not_authenticated", notes=[])
    assert not (await cli_research_event(source, s, trip)).data["cached"]
    assert source.calls == 2


@pytest.mark.asyncio
async def test_timeout(monkeypatch):
    from travel_agent.briefing import resilience

    source, s = await primed("刷新笔记")
    monkeypatch.setattr(resilience, "deadline", lambda c: 0.005)

    async def slow(*args):
        await asyncio.sleep(1)

    monkeypatch.setattr(source, "research", slow)
    result = await cli_research_event(source, s, trip)
    assert result.data["reason"] == "timeout" and not result.data["notes"]


@pytest.mark.asyncio
@pytest.mark.parametrize("message,calls", [("杭州", 2), ("不要重试", 1)])
async def test_retry(message, calls):
    import httpx

    from travel_agent.xhs_http import XhsHttpResearchProvider as Http

    count = []

    def fail(req):
        count.append(req)
        raise httpx.ConnectError("test")

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(fail), base_url="https://example.org"
    ) as client:
        with pytest.raises(httpx.ConnectError):
            await Http._status(client, [message])
    assert len(count) == calls


@pytest.mark.asyncio
async def test_dedup(monkeypatch):
    source = XhsCliResearchProvider(command="xhs", max_results=2)

    async def read(cmd):
        if cmd[1] == "status":
            return {"authenticated": True}
        if cmd[1] == "search":
            return {"items": [{"id": key, "title": "攻略"} for key in "aab"]}
        key = cmd[2].split("/")[-1]
        return {"desc": key}

    monkeypatch.setattr(source, "_run_json", read)
    result = await source.research(trip, ["上海"])
    assert [n.note_id for n in result.notes] == ["a", "b"]


@pytest.mark.asyncio
async def test_spare(monkeypatch):
    source = XhsCliResearchProvider(command="xhs", max_results=2)

    async def read(cmd):
        if cmd[1] == "status":
            return {"authenticated": True}
        if cmd[1] == "search":
            return {"items": [{"id": key, "title": "攻略"} for key in "abc"]}
        key = cmd[2].split("/")[-1]
        return {"desc": key if key != "a" else ""}

    monkeypatch.setattr(source, "_run_json", read)
    result = await source.research(trip, ["上海"])
    assert [n.note_id for n in result.notes] == ["b", "c"]


@pytest.mark.asyncio
async def test_limit(monkeypatch):
    source = XhsCliResearchProvider(command="xhs", max_results=2)

    async def read(cmd):
        if cmd[1] == "status":
            return {"authenticated": True}
        if cmd[1] == "search":
            return {"items": [{"id": key, "title": "攻略"} for key in "ab"]}
        key = cmd[2].split("/")[-1]
        return {"desc": key}

    monkeypatch.setattr(source, "_run_json", read)
    result = await source.research(trip, ["最多读1篇"])
    assert [n.note_id for n in result.notes] == ["a"]


@pytest.mark.asyncio
async def test_mismatch(monkeypatch):
    source = XhsCliResearchProvider(command="xhs", max_results=2)

    async def read(cmd):
        if cmd[1] == "status":
            return {"authenticated": True}
        if cmd[1] == "search":
            return {"items": [{"id": key, "title": "攻略"} for key in "ab"]}
        cmd[2].split("/")[-1]
        return {"desc": "正文", "note_id": "b"}

    monkeypatch.setattr(source, "_run_json", read)
    result = await source.research(trip, ["上海"])
    assert [n.note_id for n in result.notes] == ["b"]


@pytest.mark.asyncio
async def test_same_body(monkeypatch):
    source, s = await primed("交叉印证")

    async def duplicate(*args):
        return NoteResearchResult(
            outcome="found", notes=[note, note.model_copy(update={"excerpt": "有 步道"})]
        )

    monkeypatch.setattr(source, "research", duplicate)
    data = (await cli_research_event(source, s, trip)).data
    assert len(data["notes"]) == 1 and data["status"] == "degraded"


@pytest.mark.asyncio
async def test_cooldown():
    source, s = await primed("继续")
    s.events[0].data.update(outcome="failed", notes=[], reason="timeout")
    assert (await cli_research_event(source, s, trip)).data["reason"] == "cooling"
    s.messages.append(ChatMessage(role="user", content="重试小红书"))
    assert (await cli_research_event(source, s, trip)).data["outcome"] == "found"
