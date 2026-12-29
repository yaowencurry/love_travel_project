"""H07–H10 酒店地点与房价的分离验证。所有外部回包均为合成数据，不占用供应商额度。"""
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, Mock

import pytest

from tests.test_hotel_followup import family, QUESTION
from travel_agent.agent_models import AgentSession
from travel_agent.budget_intent import BudgetState, Expense
from travel_agent.context_builder import AgentStageContext
from travel_agent.deals import client, dialogue, hotel_directory, nearby_stays, roomesto
from travel_agent.deals.hotel_request import hotel_search
from travel_agent.deals.models import Results

pytestmark = pytest.mark.asyncio


def sample(**updates):
    """使用已公开门店标识，距离由测试坐标计算，故意给出不可信的消费数值。"""
    return dict(id="B0FFFSJIHT", name="安吉银润锦江城堡酒店(Hello Kitty主题乐园店)", address="天使大道8号",
                typecode="100102", location="119.736654,30.621519", distance="1", business={"cost":99}) | updates


@pytest.fixture
def maps(monkeypatch):
    monkeypatch.setenv("AMAP_WEB_SERVICE_KEY","test")
    monkeypatch.delenv("TRAVEL_ROOMESTO_ENABLED",raising=False)
    get=AsyncMock(side_effect=[{"locations":"119.740699,30.621264"},
        {"pois":[sample(), sample(), sample(location="bad"), sample(location="119.8,30.6",id="B123456789"),
                 sample(id="B333333333",name="酒店停车场"),sample(typecode="050000")]}])
    monkeypatch.setattr(nearby_stays.amap,"_get",get)
    return get


@pytest.mark.parametrize("empty", [True,False])
async def test_h07_places_do_not_turn_into_quotes(empty, maps, monkeypatch):
    """主渠道空结果或超时均可核实位置。地图不接收入住条件，不使用人均消费填房价。"""
    i=family()
    q=hotel_search(i,QUESTION)
    response=Results(query=q,offers=[],checked=datetime.now(UTC))
    search=AsyncMock(return_value=response) if empty else AsyncMock(side_effect=client.QuoteUnavailable("查询超时"))
    monkeypatch.setattr(dialogue.provider,"search",search)
    session=AgentSession(budget_state=BudgetState(through="m",intent=i))
    reply=await dialogue.decide_with_prices(session,"plan_draft",QUESTION,AgentStageContext(payload={}),AsyncMock(),Mock())
    assert reply.consultation and reply.results is None and len(reply.nearby_hotels)==1
    assert reply.nearby_hotels[0].ctrip_id=="1634853" and 380 < reply.nearby_hotels[0].meters < 400
    assert "99" not in reply.decision.message and "暂未核实" in reply.decision.message
    assert set(maps.await_args.kwargs)=={"location","types","radius","sortrule","page_size"}


@pytest.mark.parametrize("block",["trip_only","web","prices","price_cap","hard","plan","budget","history"])
async def test_h08_honor_scope(block,maps):
    """不能用地图绕开渠道和硬条件，分项费用与查价上限都要检查。"""
    i=family()
    q=hotel_search(i,QUESTION)
    state=BudgetState(through="m",intent=i)
    if block=="trip_only": i.pricing.trip_only=True
    if block=="web": i.access.web=False
    if block=="prices": i.access.prices=False
    if block=="price_cap": i.pricing.max_cny=800
    if block=="hard": i.hotel_required=["beds"]
    if block=="plan": i.mode="plan"
    if block=="budget": state.expenses=[Expense(category="lodging",purpose="cap",scope="total",amount=800)]
    if block=="history": i.pricing.action="history"
    assert await hotel_directory.lookup(q,state,(),Mock()) is None
    maps.assert_not_awaited()


async def test_h09_address_mismatch_and_map_failure(monkeypatch):
    """门牌变化时取消外站关联，地图凭据或接口失败不影响原查价提示。"""
    place=nearby_stays._place(nearby_stays._Poi(**sample(address="天使大道80号")),(30.621264,119.740699),3000)
    assert place and not place.ctrip_id
    monkeypatch.setattr(nearby_stays.amap,"_get",AsyncMock(side_effect=ValueError("服务不可用")))
    assert await nearby_stays.find_places(hotel_search(family(),QUESTION),set())==[]


async def test_h10_only_exact_matches_supply_a_price(maps,monkeypatch):
    """错误日期、年龄、门牌、状态、币种、缓存或歧义均不得成为这家店的报价。"""
    q=hotel_search(family(),QUESTION)
    hotels=await nearby_stays.find_places(q,set())
    stamp=datetime.now(UTC)
    row=dict(hotel=dict(name="Yinrun Jinjiang Castle Hotel",address="No. 8 Tianshi Avenue, Anji"),
             price=dict(total=518,currency="CNY"),taxes=dict(included_in_price=True),
             availability=dict(status="available",checked_at=stamp))
    cond=dict(destination="Anji",checkin=q.start,checkout=q.end,nights=1,adults=2,children_ages=[4],currency="CNY")
    data=dict(status="ok",query=cond,data_status="live",checked_at=stamp,results=[row])
    call=AsyncMock(return_value={"structuredContent":data})
    monkeypatch.setattr(roomesto,"tools_call",call)
    assert not await roomesto.search(q,hotels)
    call.assert_not_called()
    monkeypatch.setenv("TRAVEL_ROOMESTO_ENABLED","1")
    result=await roomesto.search(q,hotels)
    assert result["B0FFFSJIHT"].total==518 and call.await_args.args[2]["children_ages"]==[4]
    assert "¥518" in hotel_directory._line(hotels[0],result["B0FFFSJIHT"])
    for patch in (dict(data_status="stale"), dict(results=[row,row]),dict(query=cond|dict(children_ages=[5])),
                  dict(query=cond|dict(checkin=q.end)),dict(checked_at=stamp-timedelta(hours=2)),
                  dict(results=[row|dict(hotel=row["hotel"]|dict(address="18 Tianshi Avenue"))]),
                  dict(results=[row|dict(price=dict(total=518,currency="USD"))])):
        assert not roomesto.verified(data|patch,q,"Anji",hotels)
