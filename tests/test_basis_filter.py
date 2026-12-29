"""分享链接仅使用用户选择的出处。"""

from travel_agent.note_queries import latest_link

A = "https://www.xiaohongshu.com/explore/a"
B = "https://www.xiaohongshu.com/explore/b"


def test_last_link():
    assert latest_link([A + "，" + B]) == B


def test_discard():
    assert latest_link([A, "不看这篇"]) is None
    assert latest_link([A, "不看这篇", B]) == B


def test_pick():
    assert latest_link([A + " " + B, "只读第1篇"]) == A
    assert latest_link([A, "只读第3篇"]) is None


def test_unique():
    assert latest_link([A + " " + A + " " + B, "只读第2篇"]) == B
    assert latest_link([A, "【规划依据·备注】" + B]) == A


import pytest

from travel_agent.agent_models import AgentSession, ChatMessage
from travel_agent.models import TripRequest
from travel_agent.note_research import cli_research_event
from travel_agent.xhs_cli import XhsCliResearchProvider

REQ = TripRequest(origin="上海", destination="杭州", days=2)


@pytest.mark.asyncio
async def test_unknown_number():
    s = AgentSession(messages=[ChatMessage(role="user", content=A + " 只读第5篇")])
    e = await cli_research_event(XhsCliResearchProvider(command="nonexistent"), s, REQ)
    assert not e.data["searched"] and e.data["reason"] == "invalid_selection"


from travel_agent.research_policy import allows_research


def test_local_only():
    assert not allows_research(AgentSession(), "只用我贴的资料")


from travel_agent.research_policy import notes_allowed


def test_web():
    assert not notes_allowed(["只查网页", "确认"])
    assert notes_allowed(["跳过小红书", "恢复小红书"])


from travel_agent.research_policy import web_allowed


def test_notes_only():
    assert not web_allowed(["只查小红书", "确认"])
    assert web_allowed(["只查小红书", "恢复网页"])


@pytest.mark.asyncio
async def test_missing_link():
    s = AgentSession(messages=[ChatMessage(role="user", content="只读分享链接")])
    e = await cli_research_event(XhsCliResearchProvider(command="nonexistent"), s, REQ)
    assert e.data["reason"] == "missing_link"


def test_change_city():
    assert latest_link([A, "目的地改为北京"]) is None
