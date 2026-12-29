"""验证无需确认的行程交付和无本地命令时的搜索通路，不访问公网。"""
import json

import httpx
import pytest

from travel_agent.exa import search_exa
from travel_agent.models import TripRequest
from travel_agent.research import AgentReachResearchProvider, AgentReachUnavailableError


@pytest.mark.asyncio
async def test_direct_exa_in_service_without_cli(monkeypatch):
    # 验证只读接口继续走原服务，不传入完整对话、出发地或旅客偏好。
    def reply(request):
        query = json.loads(request.content)["params"]["arguments"]["query"]
        assert "杭州" in query and "上海" not in query and "个人偏好" not in query
        result = {"content":[{"type":"text","text":"Title: 西湖\nURL: https://example.org/lake\nHighlights:\n杭州"}]}
        return httpx.Response(200,headers={"content-type":"text/event-stream"},
                              text="data: "+json.dumps({"id":1,"result":result})+"\n\n")

    async def fetch(query, limit):
        return await search_exa(query,limit,transport=httpx.MockTransport(reply))
    monkeypatch.setattr("travel_agent.research.shutil.which", lambda _: None)
    monkeypatch.setattr("travel_agent.research.search_exa", fetch)
    trip = TripRequest(origin="上海", destination="杭州", days=2, interests=["个人偏好"])
    refs = await AgentReachResearchProvider(allow_direct=True).search(trip)
    assert [ref.url for ref in refs] == ["https://example.org/lake"]
    with pytest.raises(AgentReachUnavailableError):
        await AgentReachResearchProvider(command="offline",allow_direct=True).search(trip)


@pytest.mark.asyncio
async def test_exa_errors_do_not_become_sources():
    transport=httpx.MockTransport(lambda _:httpx.Response(200,json={"id":1,"result":{"content":[],"isError":True}}))
    with pytest.raises(ValueError):
        await search_exa("杭州",2,transport=transport)
