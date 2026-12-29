"""亲子住宿追问扩展集 H01–H06。全用合成响应，无需联网；不得把离线命中算成真实库存。"""
import json
from datetime import datetime
from unittest.mock import AsyncMock, Mock

import pytest

from travel_agent.agent_models import AgentSession, ChatMessage, ModelDecision
from travel_agent.budget_intent import BudgetState, TurnReading, interpret_budget
from travel_agent.context_builder import AgentStageContext
from travel_agent.deals import adapters, client, dialogue, routeanyday
from travel_agent.deals.hotel_request import hotel_search, wants_hotel
from travel_agent.deals.planning import brief
from travel_agent.recommendation_policy import Citation, Sources
from travel_agent.travel_context import TravelContextProvider, TemporalContext
from travel_agent.turn_intent import Access, TurnIntent

QUESTION = "住宿具体酒店推荐哪个？价格多少?"


def family():
    """日期来自全程，单项查询故意不填日期和成人数，覆盖原先漏参的分支。"""
    return TurnIntent(mode="advice", lookup_only=True, access=dict.fromkeys(Access.model_fields, True),
        facts=dict(destination="安吉Hello Kitty乐园", city="湖州", route=["安吉","安吉"],
                   travelers=3, profile="family_with_kids", start="2030-03-16", end="2030-03-17",
                   adults=2, child_ages=[4]),
        pricing=dict(action="search", kinds=["hotel"], evidence=QUESTION))


def hotel_row(**updates):
    """供应商必须回显同一间房、同一年龄、同一晚全程报价；地理位置在地标附近。"""
    return dict(name="测试酒店", offer_id="stay1", observed_at="2030-01-01T00:00:00Z",
                guests={"adults":2,"children":1,"child_ages":[4]}, lat=30.624, lng=119.736,
                check_in="2030-03-16", check_out="2030-03-17", nights=1,
                amenities=["最多2位成人"],price_scope="entire_stay",price={"currency":"CNY","amount":532}) | updates


def response(*rows):
    return dict(currency="CNY", freshness={"cached":False,"observed_at":"2030-01-01T00:00:00Z"},
                results=list(rows))


@pytest.mark.asyncio
async def test_h01_restore_then_search_before_writing(monkeypatch):
    """H01 旧会话已说年龄。哪怕回复模型不提工具，也必须先查且只查一次。"""
    old = family()
    old.facts.adults, old.facts.child_ages = None, []
    user = ChatMessage(content="两大一小，孩子4岁")
    session = AgentSession(messages=[user, ChatMessage(role="assistant",content="可以住两晚，孩子5岁？"),
                                     ChatMessage(content=QUESTION)],
                           budget_state=BudgetState(through=user.id,intent=old))
    # 意图模型只认出需要查价，和真实失败一样，漏掉成人数与年龄。
    reader = AsyncMock(return_value=TurnReading(action="keep",intent=old.model_copy(deep=True)))
    session.budget_state = await interpret_budget(session, None, reader)
    assert json.loads(reader.await_args.args[0])["legacy_party"] == ["两大一小、4岁"]
    assert session.intent.facts.child_ages == [4] and session.intent.facts.adults == 2
    seen = []
    async def source(query, *, trip_only):
        seen.append(query)
        assert not trip_only
        assert adapters.arguments(query)["stay"] == dict(checkIn="20300316",checkOut="20300317",adults=2,
                                                       roomCount=1,children=[{"age":4}])
        return routeanyday.parse(query,response(hotel_row()))
    monkeypatch.setattr(dialogue.provider,"search",source)
    writer=AsyncMock(return_value=ModelDecision(stage="plan_draft",summary="已查价",message="测试酒店，全程532元。"))
    reply=await dialogue.decide_with_prices(session,"plan_draft",QUESTION,
        AgentStageContext(payload={"interaction_policy":""}),writer,Mock())
    assert len(seen)==writer.await_count==1 and seen[0].destination=="安吉HelloKitty乐园"
    assert writer.await_args.kwargs["payload"]["trip_prices"]["rows"][0]["name"]=="测试酒店"
    assert reply.consultation and reply.results.offers[0].total==53200


@pytest.mark.parametrize("field",["missing_age","multi_room","multi_city","changed_party","ambiguous_date"])
def test_h02_ask_before_sending(field):
    """H02 缺年龄、多个住宿地或人数冲突不得擅自查询。"""
    i=family()
    if field=="missing_age": i.facts.child_ages=[]
    if field=="multi_room": i.pricing.rooms=2
    if field=="multi_city": i.facts.route=["杭州","安吉"]
    if field=="changed_party": i.facts.travelers=4
    if field=="ambiguous_date": i.facts.flexible=True
    with pytest.raises(client.SearchError):
        hotel_search(i,QUESTION)


def test_h03_permissions():
    """H03 禁网、自动推进、历史和原文不符均禁止触发；已明确的新区间优先。"""
    i=family()
    assert not wants_hotel(i,"") and not wants_hotel(i,"不查价")
    i.access.prices=False
    assert not wants_hotel(i,QUESTION)
    i.access.prices=True
    i.pricing.action="history"
    assert not wants_hotel(i,QUESTION)
    i.pricing.action="search"
    i.pricing.start=i.facts.end
    with pytest.raises(client.SearchError,match="退房"):
        hotel_search(i,QUESTION)


@pytest.mark.asyncio
async def test_h04_child_echo_and_radius(monkeypatch):
    """H04 即使供应商忽略查询范围，其他城市或年龄不匹配的报价也不能交给模型。"""
    query=hotel_search(family(),QUESTION)
    foreign=hotel_row(lat=30.26,lng=120.17)
    wrong=hotel_row(guests=dict(adults=2,children=1,child_ages=[6]))
    missing=hotel_row(guests=dict(adults=2,children=1))
    call=AsyncMock(return_value={"structuredContent":response(foreign, wrong, missing,hotel_row())})
    monkeypatch.setattr(routeanyday,"tools_call",call)
    result=await routeanyday.search(query)
    params=call.await_args.args[2]
    assert params["guests"]=={"adults":2,"children":1,"child_ages":[4]}
    assert params["lat"]==30.62364 and params["radius_km"]==10
    assert len(result.offers)==1 and 0<result.offers[0].distance<1
    with pytest.raises(client.QuoteUnavailable,match="公里以外"):
        routeanyday.parse(query,response(foreign))
    with pytest.raises(client.QuoteUnavailable):
        routeanyday.parse(query,response(wrong,missing))
    sources=Sources(prices=brief(result),hotel_required=["occupancy"])
    assert not sources.supports(Citation(kind="住宿",name="测试酒店",facts={"occupancy":"最多2位成人"}))


@pytest.mark.parametrize("date",["2030-01-08","2030-01-12","2030-10-01"])
def test_h05_calendar_is_not_a_quote(date):
    """H05 工作日、周末和假期均不能由日历推断房价。"""
    temporal=TemporalContext(current_time=datetime.now(), timezone="Asia/Shanghai",
                             date_range={"start":date,"end":date}, explanation="测试")
    result=TravelContextProvider().resolve_holiday_context(temporal)
    assert result.price_risk=="待核实" and "价" not in "".join(result.notes)


@pytest.mark.asyncio
async def test_h06_trip_only_error_keeps_advice(monkeypatch):
    """H06 指定渠道不可用时不切源、不丢行程，也不用模型猜价。"""
    i=family()
    i.pricing.trip_only=True
    s=AgentSession(budget_state=BudgetState(through="last",intent=i))
    search=AsyncMock(side_effect=client.ToolNotListed("该来源未开放酒店工具。"))
    monkeypatch.setattr(dialogue.provider,"search",search)
    writer=AsyncMock()
    reply=await dialogue.decide_with_prices(s,"plan_draft",QUESTION,AgentStageContext(payload={}),writer,Mock())
    assert search.await_args.kwargs=={"trip_only":True} and reply.consultation
    assert "未开放" in reply.decision.message and not reply.results
    writer.assert_not_awaited()


def test_h01_confirmed_party_is_not_reused_on_reset_or_conflict():
    """同轮提到新年龄、换行程或历史有冲突时，不能自己决定采用哪个旧年龄。"""
    from travel_agent.deals.hotel_request import retain_party
    old=family()
    new=family()
    new.facts.child_ages=[]
    new.reset=True
    retain_party(new,old,[],QUESTION)
    assert not new.facts.child_ages
    new.reset=False
    retain_party(new,old,[],"小朋友已满5岁")
    assert not new.facts.child_ages
    old.facts.child_ages=[]
    retain_party(new,old,["两大一小、4岁","两大一小、6岁"],QUESTION)
    assert not new.facts.child_ages


def test_h04_rejected_advice_still_distinguishes_price_and_room_policy():
    """只显示合法报价；被审核拦下的入住承诺不得进入最终答复。"""
    from travel_agent.harness.review import examine
    i=family()
    s=AgentSession(budget_state=BudgetState(through="last",intent=i),messages=[ChatMessage(content=QUESTION)])
    decision=ModelDecision(stage="plan_draft",message="暂不推荐。",summary="审核未通过")
    decision._evidence_refused=True
    results=routeanyday.parse(hotel_search(i,QUESTION),response(hotel_row()))
    answer=examine(s,decision,results).correction
    assert all(term in answer for term in ["测试酒店","¥532","4 岁","尚待酒店确认"])
    i.hotel_required=["beds"]
    assert not examine(s,decision,results).correction


@pytest.mark.asyncio
@pytest.mark.parametrize("partial", [{}, {"action": "search"}])
@pytest.mark.parametrize("recover", [True, False])
async def test_h17_partial_hotel_request_needs_new_evidence(partial, recover):
    """安吉线上复现。只给酒店品类与日期时不能推断查价；纠正后仍须有本轮原话。"""
    prior = ChatMessage(content="杭州去安吉Hello Kitty乐园，两大一小，孩子4岁，2030年3月16日住一晚。")
    session = AgentSession(messages=[prior, ChatMessage(role="assistant", content="已记录。"),
                                     ChatMessage(content=QUESTION)],
                           budget_state=BudgetState(through=prior.id, intent=family()))
    incomplete = family().model_dump()
    incomplete.update(mode="plan", lookup_only=False, pricing=dict(kinds=["hotel"], supported=True, **partial))
    first = TurnReading(action="keep", intent=incomplete)
    second = TurnReading(action="keep", intent=family()) if recover else first.model_copy(deep=True)
    read = AsyncMock(side_effect=[first, second])
    result = await interpret_budget(session, None, read)
    assert read.await_count == 2
    correction = json.loads(read.await_args.args[0])["correction"]["issues"][0]
    assert correction["code"] == "missing_pricing_intent"
    assert wants_hotel(result.intent, QUESTION) is recover
    if recover:
        query = hotel_search(result.intent, QUESTION)
        assert query.destination == "安吉HelloKitty乐园" and query.ages == [4] and query.adults == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["none", "history"])
async def test_h17_explicit_non_search_is_not_retried(action):
    """明确不查和沿用历史均不得通过纠错重新申请查询。"""
    intent = family()
    intent.pricing.action = action
    read = AsyncMock(return_value=TurnReading(action="keep", intent=intent))
    session = AgentSession(messages=[ChatMessage(content="不要重新查价，沿用上次酒店。")])
    state = await interpret_budget(session, None, read)
    read.assert_awaited_once()
    assert state.intent.pricing.action == action
