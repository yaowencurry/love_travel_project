"""验证来源检索边界。测试只使用构造的响应，不依赖个人小红书账号。"""
import json

import pytest

from travel_agent.agent_models import AgentSession, ModelDecision, PhotoSpotRecommendation, XhsNoteExample
from travel_agent.decision_policy import DecisionPolicy
from travel_agent.models import TripRequest
from travel_agent.note_research import cli_research_event
from travel_agent.research import AgentReachResearchProvider
from travel_agent.xhs_cli import XhsCliResearchProvider, XhsResearchUnavailableError

REQUEST = TripRequest(origin="杭州", destination="安吉", days=2, travelers=2, budget_cny=2000)


@pytest.mark.asyncio
async def test_login_failure_is_not_a_search_and_is_cached(monkeypatch):
    provider = XhsCliResearchProvider(command="xhs")
    calls = []

    async def run(command):
        calls.append(command[1])
        raise XhsResearchUnavailableError("not_authenticated")

    monkeypatch.setattr(provider, "_run_json", run)
    session = AgentSession()
    first = await cli_research_event(provider, session, REQUEST)
    session.events.append(first)
    second = await cli_research_event(provider, session, REQUEST)
    assert first.data["outcome"] == "not_authenticated"
    assert first.data["status"] == "degraded"
    assert first.data["searched"] is False and second.data["cached"] is True
    assert calls == ["status"]


@pytest.mark.asyncio
async def test_link_reads_body_without_keyword_search(monkeypatch):
    provider = XhsCliResearchProvider(command="xhs")
    url = "https://www.xiaohongshu.com/explore/note-1"

    async def run(command):
        if command[1] == "status":
            return {"authenticated": True}
        assert command == ["xhs", "read", url, "--json"]
        return {"items": [{"note_card": {"title": "余村停车", "desc": "游客中心旁有停车场。"}}]}

    monkeypatch.setattr(provider, "_run_json", run)
    result = await provider.research(REQUEST, ["想按这篇走：" + url])
    assert result.outcome == "found" and not result.searched
    assert result.notes[0].excerpt == "游客中心旁有停车场。"


@pytest.mark.asyncio
@pytest.mark.parametrize(("items", "expected"), [([], "empty"), ([{"id": "n", "title": "停车"}], "failed")])
async def test_empty_search_and_unreadable_detail_are_distinct(monkeypatch, items, expected):
    provider = XhsCliResearchProvider(command="xhs")

    async def run(command):
        if command[1] == "status":
            return {"authenticated": True}
        if command[1] == "search":
            assert "停车" in command[2]
            return {"items": items}
        return {}

    monkeypatch.setattr(provider, "_run_json", run)
    result = await provider.research(REQUEST, ["在哪停车"])
    assert result.outcome == expected and result.searched
    assert result.notes == []


def test_nested_web_sources_keep_individual_links():
    # 模拟安吉历史会话的双层序列化，同时覆盖同一来源重复出现的情况。
    text = "Title: 余村\nURL: https://example.com/a\nHighlights:\n停车场"
    other = "Title: 灵峰\nURL: https://example.com/b\nHighlights:\n步行入口"
    inner = json.dumps({"content": [{"type": "text", "text": t} for t in [text, text, other]]})
    raw = json.dumps({"content": [{"type": "text", "text": inner}]})
    refs = AgentReachResearchProvider()._parse_references(raw, "安吉")
    assert [(r.title, r.url) for r in refs] == [("余村", "https://example.com/a"), ("灵峰", "https://example.com/b")]


def test_only_read_notes_can_be_cited():
    actual = XhsNoteExample(title="真实标题", url="https://example.com/a", excerpt="正文")
    fake = XhsNoteExample(title="无依据", url="https://example.com/b")
    spot = PhotoSpotRecommendation(spot_name="余村", best_time="", pose_idea="", route_hint="",
                                   xhs_examples=[fake, actual.model_copy(update={"excerpt": "被改写"})])
    decision = ModelDecision(stage="plan_draft", message="", summary="", photo_spots=[spot])
    DecisionPolicy().attach_payload_context(decision, {"note_sources": [actual.model_dump()]})
    assert decision.photo_spots[0].xhs_examples == [actual]


@pytest.mark.asyncio
@pytest.mark.parametrize(("mode", "outcome", "reads"), [
    ("success", "found", 1), ("logged_out", "not_authenticated", 0),
    ("empty", "empty", 0), ("mismatch", "failed", 0),
])
async def test_local_http_reads_verified_detail(monkeypatch, mode, outcome, reads):
    """用脱敏的 HTTP 响应模拟本地服务，验证登录、空列表和详情 ID 校验。"""
    import httpx
    from travel_agent.xhs_http import XhsHttpResearchProvider

    routes = []
    def respond(request):
        routes.append(request.url.path)
        if request.url.path.endswith("/status"):
            data = {"is_logged_in": mode != "logged_out"}
        elif request.url.path.endswith("/search"):
            data = {"feeds": [] if mode == "empty" else [{"id": "n1", "xsecToken": "test"}]}
        else:
            assert json.loads(request.content) == {"feed_id": "n1", "xsec_token": "test"}
            data = {"data": {"note": {"noteId": "other" if mode == "mismatch" else "n1",
                                      "title": "停车", "desc": "前半小时免费"}}}
        return httpx.Response(200, json={"success": True, "data": data})

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client(
        transport=httpx.MockTransport(respond), **kwargs))
    provider = XhsHttpResearchProvider("http://localhost")
    session = AgentSession()
    first = await cli_research_event(provider, session, REQUEST)
    assert (first.data["outcome"], first.data["read_count"]) == (outcome, reads)
    assert first.data["searched"] == (mode != "logged_out")
    if reads:
        session.events.append(first)
        second = await cli_research_event(provider, session, REQUEST)
        assert second.data["cached"] and not second.data["searched"]
        assert len(routes) == 3 and second.data["notes"][0]["excerpt"] == "前半小时免费"


def test_itinerary_citations_require_matching_note_and_exact_quote():
    """删除无出处或改写的引文，并从已读正文记录回填可信的原文链接。"""
    from travel_agent.models import DayPlan, NoteCitation
    original = XhsNoteExample(title="停车场", note_id="n1", url="https://www.xiaohongshu.com/explore/n1",
                              excerpt="前半小时免费")
    day = DayPlan(day=1, title="停车", morning="", afternoon="", evening="", citations=[
        NoteCitation(note_id="n1", quote="前半小时免费", url="https://example.org"),
        NoteCitation(note_id="n1", quote="全天免费"), NoteCitation(note_id="other", quote="免费")])
    decision = ModelDecision(stage="plan_draft", message="行程", summary="停车", itinerary=[day])
    DecisionPolicy().attach_payload_context(decision, {"note_sources": [original.model_dump()]})
    assert [(item.quote, item.url) for item in day.citations] == [("前半小时免费", original.url)]


def test_note_query_survives_model_rewording_but_tracks_user_changes():
    """预算确认经常改变模型对偏好的表述，同一地点和主题只需查一次。"""
    from travel_agent.note_queries import search_terms

    original = REQUEST.model_copy(update={"destination": "安吉余村（导航至游客中心）", "interests": ["电车自驾"]})
    revised = original.model_copy(update={"interests": ["2人电车出游", "预算包含餐费"]})
    messages = ["安吉余村哪里能停车和充电？不住宿。"]
    assert search_terms(original, messages) == search_terms(revised, messages + ["确认预算"]) == "安吉余村 停车 充电"
    assert search_terms(revised, messages + ["我想查徒步路线"]) == "安吉余村 徒步"
    assert search_terms(REQUEST, messages) != search_terms(original, messages)
