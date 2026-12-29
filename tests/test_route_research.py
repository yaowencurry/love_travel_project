"""RS01–RS12 行程参考资料扩展测试。以下响应均为离线合成，不作为真实商家和票价。"""
import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from travel_agent import route_research as route
from travel_agent.agent_models import AgentSession, AgentSnapshot, ModelDecision
from travel_agent.budget_intent import BudgetState
from travel_agent.deals import route_stays
from travel_agent.deals.hotel_rates import HotelRate
from travel_agent.delivery import build_delivery
from travel_agent.models import DayPlan, TripRequest
from travel_agent.public_references import album_url, ctrip_free, parse_restaurant, parse_ticket, ticket_link
from travel_agent.trip_references import ReferenceItem, scope, with_research
from travel_agent.turn_intent import Access, Facts, TurnIntent

TICKET = "https://touch.piao.qunar.com/touch/detail_123.html"
FOOD = "https://www.dianping.com/shop/123/photos/album"
MUSEUM = "https://gs.ctrip.com/html5/you/sight/demo/123.html"


def sample():
    """选用与复现行程不同的城市，避免只有安吉才有查询结果。"""
    f=Facts(destination="南京",days=2,start="2035-04-10",travelers=3,adults=2,child_ages=[3],
            profile="family_with_kids")
    intent=TurnIntent(mode="plan",facts=f,access=Access(**dict.fromkeys(Access.model_fields,True)))
    state=BudgetState(through="1",intent=intent,limit={"amount":1000,"scope":"total"})
    session=AgentSession(budget_state=state)
    plan=ModelDecision(stage="final_confirmation",message="两日安排",summary="行程",decision_required=False,
        itinerary=[DayPlan(day=1,title="游览",morning="游览甲园",afternoon="取消乙园",evening="休息"),
                   DayPlan(day=2,title="返回",morning="备选：丙园",afternoon="返程",evening="到家")],
        activity_marks=[{"day":day,"period":period,"place":name,"kind":"visit","quote":quote}
            for day,period,name,quote in [(1,"morning","甲园","游览甲园"),(1,"afternoon","乙园","取消乙园"),
                                         (2,"morning","丙园","备选：丙园"),(2,"evening","甲园","游览甲园")]])
    return session,plan


def test_rs01_same_product_and_party():
    """儿童价、亲子套票和其他景点的价格不得用于成人票，计算只覆盖已知成人。"""
    def product(name,price):
        return f'<div class="mp-ticket-item row"><h6 class="mp-ticket-title">{name}</h6><strong class="mp-ticket-sale mp-price">&yen;<em class="mp-price-num">{price}</em></strong></div>'
    body="<title>甲园门票-去哪儿网门票预订</title>"+product("甲园门票儿童票",15)+product("甲园门票亲子票",90)
    assert parse_ticket("甲园",body,TICKET,2) is None
    body+=product("甲园门票成人票-标准价",60)
    quote=parse_ticket("甲园",body,TICKET,2)
    assert "¥120" in quote.detail and "¥180" not in quote.detail
    assert parse_ticket("乙园",body,TICKET,2) is None
    assert ticket_link("https://touch.piao.qunar.com/touch/detail.htm?id=123")==TICKET
    assert not ticket_link("https://other.test/touch/detail_123.html")


def test_rs02_free_is_not_missing():
    """主景点、编号、城市和免费标识缺一不可，网友评论不作为免费依据。"""
    def page(**updates):
        data=dict(isFree=True,businessId=123,poiName="甲馆",districtName="南京",
                  tagCollection={"tagNameList":["免费开放","需提前预约"]})
        source=json.dumps({"props":{"pageProps":{"initialState":{"baseData":data|updates}}}})
        return f'<script id="__NEXT_DATA__">{source}</script>评论：免费'
    assert "需提前预约" in ctrip_free("甲馆",page(),MUSEUM,"南京").detail
    for bad in [dict(isFree=False),dict(businessId=99),dict(districtName="北京"),dict(poiName="乙馆")]:
        assert not ctrip_free("甲馆",page(**bad),MUSEUM,"南京")


def test_rs03_branch_and_location():
    """门店详情必须匹配同一编号的地址和人均，主管城市错误时拒绝。"""
    html='<title>示例店-相册-南京市美食-大众点评网</title><p class="address"><a href="/shop/123/map">甲路1号</a></p><span class="price">人均:<strong>¥99</strong></span>'
    assert "¥99" in parse_restaurant("南京",html,FOOD).detail
    assert parse_restaurant("北京",html,FOOD) is None
    assert not parse_restaurant("南京",html.replace("123","124"),FOOD)
    assert not album_url("http://www.dianping.com.fake.org/shop/123")


async def test_rs04_scope_and_channel_isolation(monkeypatch):
    """不授权、禁用渠道、纯咨询、旧回合和被取消的景点都不能触发查询。"""
    session,plan=sample()
    assert route.visits(plan)==[(1,"甲园")]
    for fn in ("ticket","restaurants","stays"):
        monkeypatch.setattr(route,fn,AsyncMock(side_effect=AssertionError("禁止外发")))
    assert await route.enrich(session,plan) is None
    with with_research("rates"):
        session.intent.mode="advice"
        assert await route.enrich(session,plan) is None
        session.intent.mode="plan"
        session.intent.access.web=False
        result=await route.enrich(session,plan)
        assert not result.stays and not result.dining and not result.tickets
    assert scope.get() is None


async def test_rs05_partial_failure_and_snapshot(monkeypatch):
    """一条渠道超时不能吞掉已核实结果，未选价格不能使整趟预算变成已核算。"""
    session,plan=sample()
    item=ReferenceItem(name="示例店",detail="人均 ¥50",source="大众点评",url=FOOD)
    monkeypatch.setattr(route,"ticket",AsyncMock(side_effect=TimeoutError))
    monkeypatch.setattr(route,"restaurants",AsyncMock(return_value=[item]))
    monkeypatch.setattr(route,"stays",AsyncMock(return_value=([],"位置待核")))
    with with_research("public"):
        result=await route.enrich(session,plan)
    assert route.stays.await_args.args[3] is False and result.dining==[item] and not result.tickets[0].offer
    final,delivery=build_delivery(AgentSnapshot(stage="final_confirmation",summary="行程",travel_services=result,
        itinerary=plan.itinerary), TripRequest(origin="上海",destination="南京",days=2,travelers=3),[],[])
    assert delivery.travel_services==final.travel_services and not delivery.bookings
    assert delivery.budget.total_cny is None and delivery.budget.status=="unverified"


def test_rs06_room_occupancy():
    """人数或年龄缺失不得按全成人查询，取真实入住和退房日。"""
    session,_=sample()
    q=route_stays.query_for(session.intent,"南京")
    assert q.ages==[3] and q.adults==2 and (q.end-q.start).days==1
    session.intent.facts.child_ages=[]
    assert not route_stays.query_for(session.intent,"南京")


async def test_rs07_limits(monkeypatch):
    """容量不足或一个房间已超整团预算时，不能只因距离近就列为首选。"""
    session,_=sample()
    rate=HotelRate(name="合适酒店",source="trivago",total=210,currency="CNY",latitude=32,longitude=118)
    monkeypatch.setattr(route_stays.hotel_comparison,"reference_rates",AsyncMock(return_value=[
        rate.model_copy(update={"name":"超限酒店","total":1100}),rate.model_copy(update={"name":"双人房","capacity":2}),rate]))
    stays,note=await route_stays.stays(session.budget_state,"南京","甲园",True,())
    assert [s.name for s in stays]==["合适酒店"] and "全程价" in note and "儿童" in note
    session.intent.hotel_required=["elevator"]
    assert not (await route_stays.stays(session.budget_state,"南京","甲园",True,()))[0]


async def test_rs08_cancel(monkeypatch):
    """取消必须传出，不能把晚到的旧查询误发成新结果。"""
    session,plan=sample()
    for name in ("ticket","restaurants","stays"):
        monkeypatch.setattr(route,name,AsyncMock(side_effect=asyncio.CancelledError))
    with with_research("rates"),pytest.raises(asyncio.CancelledError):
        await route.enrich(session,plan)
    assert plan._services is None


async def test_rs09_multiple_cities():
    """多城没有明确分晚关系时，禁止给每一天套用第一座城市的价格。"""
    session,plan=sample()
    session.intent.facts.route=["南京","扬州"]
    with with_research("rates"):
        result=await route.enrich(session,plan)
    assert not result.stays and not result.tickets and "单一目的地" in result.ticket_note


async def test_rs10_retry_only_missing(monkeypatch):
    """页面并发实测中第一次未拿到票，第二次恢复；已拿到的门店和住宿不应重查。"""
    session,plan=sample()
    ok=ReferenceItem(name="甲园门票",source="去哪儿",detail="成人参考价")
    retry=AsyncMock(side_effect=[route.VisitReference(day=1,place="甲园"),
                                 route.VisitReference(day=1,place="甲园",offer=ok)])
    monkeypatch.setattr(route,"ticket",retry)
    monkeypatch.setattr(route,"restaurants",AsyncMock(return_value=[]))
    monkeypatch.setattr(route,"stays",AsyncMock(return_value=([],"无报价")))
    with with_research("rates"):
        result=await route.enrich(session,plan)
    assert result.tickets[0].offer==ok and retry.await_count==2
    assert route.restaurants.await_count==route.stays.await_count==1


async def test_rs11_location_matches(monkeypatch):
    """同名异店不能为点评门店背书，只在地址门牌相同时显示距离。"""
    from travel_agent import dining_location as location
    monkeypatch.setenv("AMAP_WEB_SERVICE_KEY","test-only")
    def poi(name,address,x):
        return {"pois":[dict(name=name,adname="南京市",address=address,location=f"{x},32")]}
    monkeypatch.setattr(location.amap,"_get",AsyncMock(side_effect=[
        poi("甲园","南京",118.5),poi("示例店","南京人民路171号",118.501),poi("示例店二","南京人民路17号",118.52)]))
    shops=[ReferenceItem(name=n,source="大众点评",detail="人民路17号 · 人均 ¥20") for n in ["示例店","示例店二"]]
    results=await location.rank("南京",["甲园"],shops)
    assert len(results)==1 and results[0].name=="示例店二" and "直线" in results[0].detail


async def test_rs12_scope_cannot_escape(monkeypatch):
    """用户只勾选公开地点时，即使日期、人数齐全也不能传入住条件。其他并发任务不能继承授权。"""
    session,_=sample()
    monkeypatch.setattr(route_stays,"near_visit",AsyncMock(return_value=[]))
    monkeypatch.setattr(route_stays.hotel_region,"locate",AsyncMock(side_effect=AssertionError("未授权核价")))
    await route_stays.stays(session.budget_state,"南京","甲园",False,())
    async def read(value):
        with with_research(value):
            await asyncio.sleep(0)
            return scope.get()
    assert await asyncio.gather(read("public"),read("rates"),read(None))==["public","rates",None]
