"""TF 全流程扩展。只替换模型及外部数据，在临时归档回读每轮真实服务交付。"""
import json
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest

from travel_agent import api, dining_location, meal_routes, route_research
from travel_agent.agent import AgentService
from travel_agent.agent_models import AddMessageRequest, CreateSessionRequest, DestinationOption, ModelDecision
from travel_agent.budget_intent import TurnReading
from travel_agent.deals import route_stays
from travel_agent.deals.hotel_rates import HotelRate
from travel_agent.deals.models import Point
from travel_agent.destination_intent import DestinationIntent
from travel_agent.map_models import DriveLeg
from travel_agent.models import DayPlan
from travel_agent.plan_adjustments import Adjustment, SlotEdit, apply_adjustment
from travel_agent.plan_store import JsonPlanStore
from travel_agent.public_references import ctrip_free, parse_ticket
from travel_agent.trip_references import VisitReference
from tests.test_destination_discovery import ORIGINAL, intent
from tests.test_meal_planning import restaurant
from tests.test_route_research import MUSEUM, TICKET

# 固定的是出行条件，按下一次元旦生成日期，避免酒店查询因测试日期过期而静默跳过。
YEAR = datetime.now(ZoneInfo("Asia/Shanghai")).year + 1
PARK, HALL, MUSEUM_NAME = "竹林公园", "儿童探索馆", "县博物馆"
HOTEL = "示例亲子酒店"
HOME = "杭州市中心参考点"
# 三个选项要有各自的理由和取舍，以便发现丢掉一条或把推荐理由串给其他目的地的错误。
OPTIONS = (
    ("德清", "湿地散步", "栈道可分段走，累了就折返。", "雨天需要换室内活动。"),
    ("安吉", "亲子场馆", "可以午休后再看展，适合带幼儿。", "假期要核实预约名额。"),
    ("南浔", "古镇漫步", "步行途中随时能找地方休息。", "石桥台阶不方便推车。"),
)


def reference_channels():
    """每轮核对外部调用记录，区分没有调用和调用后没有结果。"""
    return (route_stays.hotel_region.locate, route_stays.near_visit, route_stays.hotel_comparison.reference_rates,
            route_research.ticket, route_research.restaurants, dining_location.nearby_names,
            dining_location.positions, meal_routes.city_center)


def reading(selected=False):
    """同一家庭跨轮保留预算和渠道许可。是否查房价由请求的 research_scope 单独决定。"""
    turn = intent("安吉" if selected else "杭州周边")
    turn.facts.start = date(YEAR, 1, 1)
    turn.facts.end = date(YEAR, 1, 2)
    turn.facts.adults = 2
    turn.access.web = turn.access.dining = turn.access.prices = True
    if selected:
        turn.destination_choice = DestinationIntent(kind="selected", evidence="安吉")
        return TurnReading(action="keep", intent=turn)
    return TurnReading(action="set", turn=1, evidence="预算 1500 左右",
                       limit={"amount": 1500, "scope": "total"}, intent=turn)


def itinerary():
    """午饭夹在两站间，晚饭回候选酒店，第二天午饭后离开。取消的景点故意也有标记。"""
    return ModelDecision(
        stage="final_confirmation", decision_required=False, summary="亲子两日游", message="建议两天慢游。",
        itinerary=[
            DayPlan(day=1, title="亲子体验", morning=f"自驾到安吉游览{PARK}",
                    afternoon=f"午休后参观{HALL}", evening="晚饭后回酒店休息"),
            DayPlan(day=2, title="看展返程", morning=f"退房后参观{MUSEUM_NAME}",
                    afternoon="取消动物园，午饭后自驾返回杭州", evening="已到家"),
        ],
        activity_marks=[
            {"day": day, "period": period, "place": place, "kind": "visit", "quote": quote}
            for day, period, place, quote in [
                (1, "morning", PARK, PARK), (1, "afternoon", HALL, HALL),
                (2, "morning", MUSEUM_NAME, MUSEUM_NAME), (2, "afternoon", "动物园", "取消动物园"),
            ]
        ],
    )


async def admission(day, city, place, adults, *, visit_date, retry):
    """用合成页面走真实解析。儿童低价排在前面，免费馆有预约要求，探索馆暂缺资料。"""
    offer = None
    if place == PARK:
        html = f"<title>{place}门票-去哪儿网门票预订</title>" + "".join(
            f'<div class="mp-ticket-item row"><h6 class="mp-ticket-title">{place}门票{kind}票</h6>'
            f'<strong class="mp-ticket-sale mp-price">&yen;<em class="mp-price-num">{price}</em></strong></div>'
            for kind, price in [("儿童", 15), ("成人", 60)])
        offer = parse_ticket(place, html, TICKET, adults)
    elif place == MUSEUM_NAME:
        data = dict(isFree=True, businessId=123, poiName=place, districtName=city,
                    tagCollection={"tagNameList": ["免费开放", "需提前预约"]})
        content = json.dumps({"props": {"pageProps": {"initialState": {"baseData": data}}}})
        offer = ctrip_free(place, f'<script id="__NEXT_DATA__">{content}</script>', MUSEUM, city)
    return VisitReference(day=day, place=place, offer=offer)


async def road(book, start, end):
    """合成有方向的路段，不走限流等待。店7直线最近但须过桥，返程用城市参考点。"""
    if "店7" in (start.name, end.name):
        km, minutes = 14, 32
    elif end.name == HOME:
        km, minutes = (89, 81) if start.name == MUSEUM_NAME else (88, 80)
    elif start.name.startswith("店") or end.name.startswith("店"):
        km, minutes = 2, 5
    else:
        km, minutes = 3, 7
    return DriveLeg(provider="amap", start=start.place(), end=end.place(), km=km, minutes=minutes)


@pytest.fixture
def flow(tmp_path, monkeypatch):
    """同一组外部响应支持逐渠道注入故障。保留选址、授权、工具编排、路网筛选和归档逻辑。"""
    # 模型抢先给出日程，服务应只保留选项，等待真实的第二次提交。
    proposal = itinerary()
    proposal.destination_options = [
        DestinationOption(name=name, highlight=highlight, reason=reason, tradeoff=tradeoff)
        for name, highlight, reason, tradeoff in OPTIONS
    ]
    client = SimpleNamespace(read_budget=AsyncMock(side_effect=[reading(), reading(True)]),
                             decide=AsyncMock(side_effect=[proposal, itinerary()]))
    store = JsonPlanStore(tmp_path / "trip.json")
    service = AgentService(model_client=client, plan_store=store)
    monkeypatch.setattr(api, "agent_service", service)

    # 坐标只用于筛选同一片区的候选，不作为驾车时间依据。重复门店通过相同的点评编号识别。
    shops = [restaurant(i) for i in (7, 1, 2, 3, 4, 5, 6, 1)]
    points = {PARK: (30.6, 119.7), HALL: (30.6, 119.71), MUSEUM_NAME: (30.6, 119.72)}
    points.update({f"店{i}": (30.6, 119.7 + (7-i)*0.002) for i in range(1, 8)})
    monkeypatch.setattr(dining_location, "nearby_names", AsyncMock(return_value=[]))
    monkeypatch.setattr(dining_location, "positions", AsyncMock(return_value=points))
    monkeypatch.setattr(dining_location, "hotels", AsyncMock(side_effect=lambda rows: {
        row.name: (30.6, 119.715) for row in rows}))
    monkeypatch.setattr(meal_routes, "city_center", AsyncMock(return_value=meal_routes.Stop(HOME, (30.3, 120.2), True)))
    monkeypatch.setattr(meal_routes.RoadBook, "get", road)
    monkeypatch.setattr(route_research, "restaurants", AsyncMock(return_value=shops))
    monkeypatch.setattr(route_research, "ticket", AsyncMock(side_effect=admission))

    # 在供应商边界记录真实请求。不能用酒店文案反推是否发送过儿童年龄。
    center = Point(lat=30.6, lng=119.7, system="WGS84")
    monkeypatch.setattr(route_stays.hotel_region, "locate", AsyncMock(
        side_effect=lambda query: query.model_copy(update={"center": center})))
    rate = HotelRate(name=HOTEL, source="trivago", total=420, capacity=3,
                     currency="CNY", latitude=30.6, longitude=119.71)
    monkeypatch.setattr(route_stays.hotel_comparison, "reference_rates", AsyncMock(return_value=[
        rate.model_copy(update={"name": "双人房", "capacity": 2, "total": 180}), rate]))
    monkeypatch.setattr(route_stays, "near_visit", AsyncMock(return_value=[]))
    return service


async def replay(flow, scope="rates"):
    """从原始输入开始，故意在选址前就授权查价。确认第二项时按该次请求重新授权。"""
    sid = (await api.create_agent_session(CreateSessionRequest(message=ORIGINAL, research_scope="rates"))).id
    await flow.wait_for_idle()
    first = api.get_plan(sid).session
    assert first.stage == "requirements_review" and not first.trip_request and not first.result
    assert not first.snapshots[-1].itinerary and not first.snapshots[-1].travel_services
    question, = first.pending_decision.decision_items
    assert question.topic == "destination" and question.options[:3] == ["德清", "安吉", "南浔"]
    text = first.messages[-1].content
    for i, (name, highlight, reason, tradeoff) in enumerate(OPTIONS):
        section = text.split(name, 1)[1]
        if i + 1 < len(OPTIONS):
            section = section.split(OPTIONS[i + 1][0], 1)[0]
        assert all(value in section for value in (highlight, reason, tradeoff))
    for channel in reference_channels():
        channel.assert_not_called()

    await api.add_agent_message(sid, AddMessageRequest(message="本轮只确认「你更想去哪儿？」：安吉。",
                                decision_id=first.pending_decision.id, research_scope=scope))
    await flow.wait_for_idle()
    saved = api.get_plan(sid).session
    assert saved.stage == "completed", saved.messages[-1].content
    assert saved.trip_request.destination == "安吉" and saved.trip_request.budget_cny == 1500
    assert len(saved.result.itinerary.days) == 2 and not saved.result.bookings
    assert saved.result.budget.total_cny is None and saved.result.budget.status == "unverified"
    assert saved.snapshots[-1].travel_services == saved.result.travel_services
    return saved


async def test_tf01_compare_select_and_deliver(flow):
    """从比较到确认后查价，核对最终交付的日期、住客和两类有依据的门票。"""
    saved = await replay(flow)
    refs = saved.result.travel_services
    call, = route_stays.hotel_comparison.reference_rates.await_args_list
    query = call.args[0]
    assert (query.destination, query.adults, query.ages, query.rooms) == ("安吉", 2, [3], 1)
    assert (query.start, query.end) == (date(YEAR, 1, 1), date(YEAR, 1, 2))
    assert [stay.name for stay in refs.stays] == [HOTEL] and "420" in refs.stays[0].detail
    assert "全程价" in refs.stay_note and "待核" in refs.stay_note
    assert {(c.args, c.kwargs["visit_date"]) for c in route_research.ticket.await_args_list} == {
        ((day, "安吉", place, 2), date(YEAR, 1, day)) for day, place in [(1, PARK), (1, HALL), (2, MUSEUM_NAME)]}
    offers = {(t.day, t.place): t.offer for t in refs.tickets}
    assert len(offers) == 3 and offers[1, HALL] is None
    assert "¥120" in offers[1, PARK].detail and offers[1, PARK].url == TICKET
    assert "免费" in offers[2, MUSEUM_NAME].detail and "预约" in offers[2, MUSEUM_NAME].detail
    assert "未下单" in saved.messages[-1].content


async def test_tf02_meals_match_each_drive(flow):
    """只看归档和公开文案，不调用生产打分函数。两段 2+2 公里、5+5 分钟，直达 3 公里、7 分钟。"""
    saved = await replay(flow)
    refs = saved.result.travel_services
    assert [(m.day, m.meal, len(m.options)) for m in refs.meals] == [
        (1, "lunch", 2), (1, "dinner", 2), (2, "lunch", 2), (2, "dinner", 0)]
    assert "结束" in refs.meals[-1].context and not refs.dining
    shops = [s for meal in refs.meals for s in meal.options]
    assert len(shops) == len({s.url for s in shops}) == 6
    assert {s.name for s in shops} == {f"店{i}" for i in range(1, 7)}
    assert all(s.source == "大众点评" and "人均" in s.detail for s in shops)
    # 返程额外耗时独立核算为 5+80-81=4 分钟，不能按 80 分钟到家或回已退房酒店解释。
    expected = [(PARK, HALL, 3), (HALL, "候选住宿 " + HOTEL, 3), (MUSEUM_NAME, HOME, 4)]
    for meal, (start, end, extra) in zip(refs.meals[:3], expected, strict=True):
        for shop in meal.options:
            assert start in shop.reason and end in shop.reason
            assert f"比直达多约 1 公里、{extra} 分钟" in shop.reason
            assert (HOTEL in shop.reason) == (meal.meal == "dinner")
    assert "3 餐共 6 家餐厅" in saved.messages[-1].content


async def test_tf03_do_not_inherit_rates(flow):
    """首轮勾选不等于下轮同意。即便通道许可全开，未勾选时也不能查询或展示报价。"""
    saved = await replay(flow, None)
    assert saved.result.travel_services is None
    for channel in reference_channels():
        channel.assert_not_called()


async def test_tf04_public_only(flow):
    """从查价切换到只查公开资料。继续提供餐厅和票务，不解析住宿查询也不发送入住条件。"""
    saved = await replay(flow, "public")
    refs = saved.result.travel_services
    route_stays.hotel_region.locate.assert_not_called()
    route_stays.hotel_comparison.reference_rates.assert_not_called()
    route_stays.near_visit.assert_awaited_once()
    assert not refs.stays and "未向酒店平台发送" in refs.stay_note
    assert any(m.options for m in refs.meals) and any(t.offer for t in refs.tickets)
    assert all("候选住宿" not in s.reason for m in refs.meals for s in m.options)


async def test_tf05_no_road_evidence(flow, monkeypatch):
    """所有路段查询都没有结果。已取到点评门店和坐标，也不应按直线距离重新补回。"""
    monkeypatch.setattr(meal_routes.RoadBook, "get", AsyncMock(return_value=None))
    saved = await replay(flow)
    refs = saved.result.travel_services
    dining_location.positions.assert_awaited_once()
    meal_routes.RoadBook.get.assert_awaited()
    assert len(refs.meals) == 4 and all(not m.options and m.context for m in refs.meals)
    assert not refs.dining and "家餐厅" not in saved.messages[-1].content
    assert refs.stays and sum(bool(t.offer) for t in refs.tickets) == 2


async def test_tf06_ticket_timeout(flow):
    """用超时替换全部票务响应。即使模型知道场馆名称也不能用免费或零元代替缺失。"""
    route_research.ticket.side_effect = TimeoutError
    saved = await replay(flow)
    refs = saved.result.travel_services
    assert {t.place for t in refs.tickets} == {PARK, HALL, MUSEUM_NAME}
    assert not any(t.offer for t in refs.tickets) and "处景点的票务信息" not in saved.messages[-1].content
    assert refs.stays and sum(len(m.options) for m in refs.meals) == 6


async def test_tf07_dining_timeout(flow):
    """点评超时不影响酒店和票务。地图附近店名不能单独成为餐厅推荐。"""
    dining_location.nearby_names.return_value = ["仅地图命中店"]
    route_research.restaurants.side_effect = TimeoutError
    saved = await replay(flow)
    refs = saved.result.travel_services
    assert not refs.dining and not any(m.options for m in refs.meals) and refs.dining_note
    assert refs.stays and sum(bool(t.offer) for t in refs.tickets) == 2
    assert "家餐厅" not in saved.messages[-1].content
    dining_location.positions.assert_not_called()


async def test_tf08_lodging_timeout(flow):
    """房价超时，仍按当天下午景点筛选晚餐，不虚构饭后回店路段。"""
    route_stays.hotel_comparison.reference_rates.side_effect = TimeoutError
    saved = await replay(flow)
    refs = saved.result.travel_services
    assert not refs.stays and refs.stay_note and "家住宿" not in saved.messages[-1].content
    assert sum(bool(t.offer) for t in refs.tickets) == 2
    dinner = refs.meals[1]
    assert dinner.options and all(HALL in s.reason and "候选住宿" not in s.reason
                                  and "比直达" not in s.reason for s in dinner.options)


async def test_tf09_edit_after_delivery(flow):
    """同一份交付先记账再换景点。费用改动保留证据，地点改动清除旧资料并同步最新快照。"""
    saved = await replay(flow)
    original = saved.result.travel_services
    assert original.meals and original.tickets and original.stays
    apply_adjustment(saved, Adjustment(version=saved.updated_at, costs={"meal": 180}))
    flow.plan_store.save(saved)
    charged = api.get_plan(saved.id).session
    assert charged.result.travel_services == charged.snapshots[-1].travel_services == original

    edit = SlotEdit(day=1, period="afternoon", text="改去湖边散步")
    apply_adjustment(charged, Adjustment(version=charged.updated_at, slot=edit))
    flow.plan_store.save(charged)
    changed = api.get_plan(saved.id).session
    assert changed.result.itinerary.days[0].afternoon == changed.snapshots[-1].itinerary[0].afternoon == edit.text
    assert changed.result.travel_services is None and changed.snapshots[-1].travel_services is None
    assert changed.cost_overrides["meal"] == 180


async def test_tf10_replan_without_new_consent(flow):
    """第三轮用自然语言换景点，不再勾选查价。既不能重查，也不能把之前查到的资料贴在新行程上。"""
    original = await replay(flow)
    refs = original.result.travel_services
    assert refs.tickets and refs.stays and refs.meals
    for channel in reference_channels():
        channel.reset_mock()

    # 只替换用户本次要求改动的下午。输入和模型返回的地点一致，能识别仍交付旧行程的情况。
    turn = reading(True)
    turn.intent.destination_choice = None
    turn.intent.revise_route = True
    turn.intent.removed_places = [HALL]
    revised = itinerary()
    revised.itinerary[0].afternoon = "午休后游览湖滨公园"
    revised.activity_marks[1] = revised.activity_marks[1].model_copy(update={"place": "湖滨公园", "quote": "湖滨公园"})
    flow.model_client.read_budget.side_effect = [turn]
    flow.model_client.decide.side_effect = [revised]
    message = f"第一天下午不去{HALL}了，换成湖滨公园，其他不变。"
    await api.add_agent_message(original.id, AddMessageRequest(message=message))
    await flow.wait_for_idle()
    saved = api.get_plan(original.id).session
    assert saved.stage == "completed", saved.messages[-1].content
    assert "湖滨公园" in saved.result.itinerary.days[0].afternoon
    assert saved.result.itinerary.days[1] == original.result.itinerary.days[1]
    assert saved.result.travel_services is None and saved.snapshots[-1].travel_services is None
    assert any(s.travel_services == refs for s in saved.snapshots[:-1])
    for channel in reference_channels():
        channel.assert_not_called()
