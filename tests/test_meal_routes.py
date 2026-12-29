"""DR01–DR13 自驾餐次扩展。模拟有方向的路网，门牌和商家均为合成数据。"""
from unittest.mock import AsyncMock
import asyncio
import pytest

from travel_agent import meal_routes as roads
from travel_agent import route_research, dining_location
from travel_agent.map_models import DriveLeg
from travel_agent.models import DayPlan, TripRequest
from travel_agent.meal_planning import Window, allocate
from travel_agent.trip_references import with_research
from tests.test_meal_planning import restaurant
from tests.test_route_research import sample

PARK = roads.Stop("公园", (32,118))
STAY = roads.Stop("候选住宿", (32,118.05))
HOME = roads.Stop("南京市中心参考点", (32,118.8), True)


def leg(km: float, minutes: int) -> DriveLeg:
    """仅用数值测试比较器。路段方向另由 DR05 验证。"""
    return DriveLeg(provider="amap",start=PARK.place(),end=STAY.place(),km=km,minutes=minutes)


def test_dr01_bridge_detour():
    """近在河对岸也可能绕路。即使店到酒店只需两分钟，绕行超标也要舍弃。"""
    trip = roads.Journey(PARK, STAY)
    assert roads.evaluate(restaurant(1),trip,leg(12,22),leg(1,2),leg(5,9)) is None
    assert roads.evaluate(restaurant(1),trip,leg(7,20),leg(1,2),leg(6,10)) is None


def test_dr02_return_detour():
    """同样距离的两家餐厅，只有顺返程方向的一家通过。用餐停车时间不得计作路网耗时。"""
    trip = roads.Journey(PARK, HOME)
    direct = leg(90,81)
    choice = roads.evaluate(restaurant(1),trip,leg(6,11),leg(85,74),direct)
    assert choice and "多约 1 公里、4 分钟" in choice.reason and HOME.name in choice.reason
    assert not roads.evaluate(restaurant(2),trip,leg(6,11),leg(87,74),direct)
    assert not roads.evaluate(restaurant(2),trip,leg(6,11),leg(85,78),direct)
    assert not roads.evaluate(restaurant(2),trip,leg(30,35),leg(61,47),direct)


def test_dr03_missing_leg():
    """缺直达证据时不能声称顺路。仅使用已经核实、确实近的本地路段。"""
    trip = roads.Journey(PARK,HOME)
    near = roads.evaluate(restaurant(1),trip,leg(1.4,6),None,None)
    assert near and "待核" in near.reason and "多约" not in near.reason
    assert not roads.evaluate(restaurant(1),trip,leg(5.8,12),None,None)
    assert not roads.evaluate(restaurant(1),trip,None,leg(1.1,4),leg(20,20))


def test_dr04_anchor_order():
    """优先采用同一餐前后两站，晚饭回候选酒店，末日午饭不返回退房酒店。"""
    points = {"公园":PARK.point,"美术馆":(32,118.07)}
    midday = roads.journey(Window(1,"lunch","公园","美术馆",True),points,STAY,HOME,None)
    assert midday.start == PARK and midday.end.name == "美术馆"
    evening = roads.journey(Window(1,"dinner","公园","",True),points,STAY,HOME,None)
    assert evening.start == PARK and evening.end == STAY
    last = roads.journey(Window(2,"lunch","公园","",False),points,None,HOME,HOME)
    assert last.start == PARK and last.end == HOME


async def test_dr05_cache_direction_and_cancel(monkeypatch):
    """只在一次查询内复用同向结果。反向和新会话单独请求，任务取消不吞掉。"""
    query = AsyncMock(side_effect=[leg(6,11),leg(7,16),TimeoutError(),TimeoutError(),asyncio.CancelledError()])
    monkeypatch.setattr(roads.amap,"route",query)
    book = roads.RoadBook()
    assert (await book.get(PARK,STAY)).minutes == (await book.get(PARK,STAY)).minutes == 11
    assert (await book.get(STAY,PARK)).minutes == 16
    assert not await roads.RoadBook().get(PARK,STAY)
    with pytest.raises(asyncio.CancelledError):
        await roads.RoadBook().get(PARK,STAY)
    assert query.await_count == 5


async def test_dr06_keep_evidence_and_limits(monkeypatch):
    """不允许因车程被淘汰的远店重新从直线池补入，保证不同天不重复。"""
    slots = [Window(1,"lunch","公园","",True), Window(2,"lunch","公园","",False)]
    shops = [restaurant(1),restaurant(2),restaurant(3)]
    points = {"公园":PARK.point, "店1":(32,118.001),"店2":(32,118.002),"店3":(32,118.003)}
    async def query(a,b):
        if "店1" in (a.name,b.name):
            return leg(16,40)
        if b.name == HOME.name:
            return leg(90,75)
        return leg(2,7)
    monkeypatch.setattr(roads.amap,"route",query)
    pools = await roads.road_pools(slots,shops,points,{},HOME,2)
    meals = allocate(slots,shops,points,{},roads=pools)
    assert [len(m.options) for m in meals] == [1,1]
    assert {s.name for m in meals for s in m.options} == {"店2","店3"}
    assert not any(m.options for m in allocate(slots,shops,points,{},roads=[[],[]]))


async def test_dr07_center_and_privacy(monkeypatch):
    """参考点只能来自唯一匹配的行政区。拒绝门牌、未知地点和歧义返回。"""
    monkeypatch.setenv("AMAP_WEB_SERVICE_KEY","local-test")
    row = {"name":"南京市","level":"city","center":"118.8,32"}
    get = AsyncMock(side_effect=[{"districts":[row,row]}, {"districts":[row]}])
    monkeypatch.setattr(roads.amap,"_get",get)
    assert await roads.city_center("某街道住宅小区") is None and get.await_count == 0
    assert await roads.city_center("南京") is None
    assert await roads.city_center("南京") == HOME
    assert get.await_args.kwargs == {"keywords":"南京","subdistrict":0}


def test_dr08_transport_and_return():
    """用户明确不自驾时绝不调用驾车排序。仅有酒店或购买返程票不能推断到家。"""
    assert not roads.driving_requested(["不要自驾"],["自驾去景区"])
    assert not roads.driving_requested(["坐地铁"],["逛公园"])
    assert roads.driving_requested([],["午休后自驾返程"])
    day = DayPlan(day=2,title="次日",morning="出发",afternoon="回酒店",evening="休息")
    assert not roads.returns_home(day,"杭州")
    day.afternoon = "提前购买返程票"
    assert not roads.returns_home(day,"杭州")
    day.afternoon = "午餐后自驾返回杭州"
    assert roads.returns_home(day,"杭州")
    day.afternoon = "取消返程，继续住一晚"
    assert not roads.returns_home(day,"杭州")


async def test_dr09_unauthorized(monkeypatch):
    """有出行条件也不得绕过禁网、禁餐饮或未勾选查询。"""
    session, decision = sample()
    session.intent.facts.preferences = ["自驾"]
    forbidden = AsyncMock(side_effect=AssertionError("不应联网"))
    monkeypatch.setattr(dining_location,"nearby_names",forbidden)
    monkeypatch.setattr(roads,"road_pools",forbidden)
    assert await route_research.enrich(session,decision) is None
    session.intent.access.web = False
    with with_research("rates"):
        assert not (await route_research.enrich(session,decision)).meals
    assert forbidden.await_count == 0


async def test_dr10_request_origin(monkeypatch):
    """选址后的早期意图可能没保存出发地，最终请求明确出发城市时仍按其返程。"""
    session, plan = sample()
    session.trip_request = TripRequest(origin="上海",destination="南京",days=2,travelers=3,interests=["自驾"])
    monkeypatch.setattr(route_research,"stays",AsyncMock(return_value=([],"无报价")))
    monkeypatch.setattr(route_research,"restaurants",AsyncMock(return_value=[restaurant(1)]))
    monkeypatch.setattr(route_research,"ticket",AsyncMock(side_effect=TimeoutError()))
    monkeypatch.setattr(dining_location,"positions",AsyncMock(return_value={}))
    monkeypatch.setattr(dining_location,"nearby_names",AsyncMock(return_value=["附近店"]))
    monkeypatch.setattr(roads,"city_center",AsyncMock(return_value=HOME))
    monkeypatch.setattr(roads,"road_pools",AsyncMock(return_value=[[],[],[],[]]))
    with with_research("public"):
        info = await route_research.enrich(session,plan)
    roads.city_center.assert_awaited_once_with("上海")
    assert roads.road_pools.await_args.args[-1] == 2
    assert not info.dining and not any(m.options for m in info.meals)


async def test_dr11_village_and_branch(monkeypatch):
    """城乡两种地址需同一主店名、村名与门牌，城市前缀及“村”字的省略不能丢掉近店。"""
    food = {"adname":"示例县","name":"示例山水农庄·本地菜","address":"东山村杏花自然村24号","location":"118,32"}
    monkeypatch.setattr(roads.amap,"_get",AsyncMock(return_value={"pois":[food]}))
    assert await dining_location.locate("示例","山水农庄","公路线东山杏花自然村24号") == (32,118)
    assert not await dining_location.locate("示例","山水农庄","公路线西山杏花自然村24号")
    assert not await dining_location.locate("示例","山水农庄","公路线东山杏花自然村241号")
    assert not await dining_location.locate("示例","山水","公路线东山杏花自然村24号")
    assert dining_location.same_address("东山杏花1号","杏花自然村1号")


async def test_dr12_retry_one_leg(monkeypatch):
    """高德暂时限流时只补当前段，下一次复用成功值。"""
    query = AsyncMock(side_effect=[ValueError("暂时限流"),leg(6.5,10)])
    monkeypatch.setattr(roads.amap,"route",query)
    book = roads.RoadBook()
    assert (await book.get(PARK,STAY)).minutes == 10
    assert (await book.get(PARK,STAY)).km == 6.5 and query.await_count == 2


async def test_dr13_unique_source_name(monkeypatch):
    """不同平台叫法须由同城唯一映射佐证。重试保留场馆全名，不误用旁边其他场馆。"""
    from travel_agent import public_references as pages
    from tests.test_trip_choices import page, product, URL
    row = {"name":"植物展览中心","adname":"南京市","business":{"alias":"松林公园"},"location":"118,32"}
    monkeypatch.setenv("AMAP_WEB_SERVICE_KEY","local-test")
    monkeypatch.setattr(roads.amap,"_get",AsyncMock(return_value={"pois":[row]}))
    monkeypatch.setattr(pages,"discover",AsyncMock(return_value=[URL]))
    monkeypatch.setattr(pages,"read_public",AsyncMock(return_value=page(product("松林公园门票成人票","27"))))
    ticket = await pages.ticket(1,"南京","植物展览中心",2,retry=True)
    assert ticket.offer and "¥54" in ticket.offer.detail and ticket.place=="植物展览中心"
    row2 = dict(row,location="118.4,32.1")
    monkeypatch.setattr(roads.amap,"_get",AsyncMock(return_value={"pois":[row,row2]}))
    assert not await dining_location.venue_aliases("南京","植物展览中心")
    pages.discover.reset_mock()
    await pages.ticket(1,"南京","南京市博物馆",2,retry=True)
    assert all("南京市博物馆" in c.args[0] for c in pages.discover.await_args_list)
