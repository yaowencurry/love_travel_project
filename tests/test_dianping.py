"""点评离线契约测试。只使用合成商户，永远不打开个人浏览器。"""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from mcp.types import CallToolResult

from travel_agent.agent_models import AgentSession, ChatMessage
from travel_agent.context_builder import AgentContextBuilder
from travel_agent.dianping import DiningQuery, DiningResult, Restaurant, enrich, parse_search
from travel_agent.dining_policy import dining_query
from travel_agent.research_policy import notes_allowed, web_allowed

QUERY = DiningQuery(city="成都", keyword="火锅")
SHOP = Restaurant(name="甲店", url="https://www.dianping.com/shop/abc", region="春熙路")


def test_scope():
    """城市和品类之外的信息不发送；出发地、多城、禁用和否定词不能误触发。"""
    assert dining_query(["从上海去成都，查大众点评找火锅，电话123456"], [], "") == QUERY
    assert dining_query(["成都重庆两地美食"], [], "") is None
    assert dining_query(["推荐餐厅"], [], "") is None
    assert dining_query(["成都火锅", "改去杭州，推荐餐厅"], ["成都"], "成都") == DiningQuery(city="杭州", keyword="美食")
    assert dining_query(["成都火锅", "改去冰岛，推荐餐厅"], ["成都"], "成都") is None
    assert dining_query(["不要推荐餐厅，成都玩两天"], [], "") is None
    assert dining_query(["不要查大众点评", "成都火锅"], [], "") is None
    assert dining_query(["只查小红书", "成都火锅"], [], "") is None
    assert dining_query(["不用大众点评", "现在可以查大众点评，成都火锅"], [], "") == QUERY
    assert dining_query(["成都不要吃火锅，想吃川菜"], [], "").keyword == "川菜"
    assert not notes_allowed(["只查大众点评"]) and not web_allowed(["只查大众点评"])


def test_trust_boundary():
    """过滤站外链接和额外字段，单条无效记录不影响合法餐厅。"""
    body = {"keyword": QUERY.keyword, "city": {"name": QUERY.city}, "results": [
        {"name": "假链接", "url": "https://www.dianping.com.evil/shop/1"},
        {**SHOP.model_dump(), "reviews": ["用户原文"], "phone": "private"}, SHOP.model_dump()]}
    result = parse_search(QUERY, CallToolResult(content=[], structuredContent=body))
    assert result.shops == [SHOP] and "private" not in result.model_dump_json()
    body["city"]["name"] = "上海"
    assert not parse_search(QUERY, CallToolResult(content=[], structuredContent=body)).shops
    for state in ("login_required", "verification_required", "unavailable"):
        failure = CallToolResult(content=[], isError=True, structuredContent={"state": state})
        assert parse_search(QUERY, failure).state == state


async def test_detail_is_bound_to_branch():
    """同名门店按链接隔离；详情缺失时保留搜索结果。"""
    client = SimpleNamespace(call_tool=AsyncMock())
    for url, expected in [(SHOP.url, "4.6"), (SHOP.url + "2", None)]:
        client.call_tool.return_value = CallToolResult(content=[], structuredContent={
            "url": url, "name": SHOP.name, "rating": "4.6", "dishes": ["合成菜名"]})
        result = await enrich(client, SHOP)
        assert result.rating == expected and result.region == SHOP.region


async def test_context_dining_and_replay():
    """模型与前端共享同一次查店，自动推进不重复请求。禁止联网时不读取历史候选。"""
    builder = AgentContextBuilder()
    builder.dianping = SimpleNamespace(search=AsyncMock(return_value=DiningResult(query=QUERY, state="found", shops=[SHOP])))
    message = "只查大众点评，成都推荐火锅店"
    session = AgentSession(messages=[ChatMessage(role="user", content=message)])

    async def build(text):
        return await builder.build(session=session, stage="requirements_review", user_message=text,
                                   pending_decision=None, next_stage=None)

    first = await build(message)
    event = next(e for e in first.events if e.data.get("tool") == "dianping_search")
    assert first.payload["dianping"] == event.data["dianping"]
    session.events.extend(first.events)
    assert (await build("")).payload["dianping"] == first.payload["dianping"]
    assert "dianping" not in (await build("不要联网，成都推荐火锅店")).payload
    assert "dianping" not in (await build("成都天气怎么样")).payload
    builder.dianping.search.assert_awaited_once_with(QUERY)
    builder.dianping.search.side_effect = asyncio.CancelledError
    with pytest.raises(asyncio.CancelledError):
        await build(message)
