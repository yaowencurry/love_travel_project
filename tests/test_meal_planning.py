"""MR01–MR15 离线场景。门店、坐标和价格为合成数据，真实回放单独验收。"""
import asyncio
from unittest.mock import AsyncMock


from travel_agent import dining_location, public_references, route_research
from travel_agent.activity_semantics import ActivityMark
from travel_agent.deals.models import Point
from travel_agent.meal_planning import Window, allocate, windows
from travel_agent.models import DayPlan
from travel_agent.trip_references import ReferenceItem, TravelReferences, with_research
from travel_agent.turn_intent import Facts
from tests.test_route_research import sample


def restaurant(number: int) -> ReferenceItem:
    """故意让价格与距离不一致，避免推荐顺序只由返回次序决定。"""
    return ReferenceItem(name=f"店{number}", source="大众点评", per_person=80-number,
                         detail=f"人民路{number}号 · 人均参考 ¥{80-number}",
                         url=f"https://www.dianping.com/shop/{number}/photos/album")


def route():
    """两天一晚，第二天下午回家。第一天午餐需兼顾两处游览，晚餐考虑住宿。"""
    days = [DayPlan(day=1, title="游览", morning="游览乙园、甲园", afternoon="参观丙馆", evening="休息"),
            DayPlan(day=2, title="回家", morning="游览丁园", afternoon="自驾返回上海", evening="到家")]
    marks = [ActivityMark(day=d, period=p, place=name, kind="visit", quote=name)
             for d, p, name in [(1,"morning","甲园"), (1,"morning","乙园"),
                                (1,"afternoon","丙馆"), (2,"morning","丁园")]]
    return windows(days, marks, Facts(origin="上海", days=2, end_period="evening"))


def test_mr01_window_order_and_return():
    """同一时段按原文位置，不把早上第一站作为午饭前最后一站。"""
    lunch, dinner, next_lunch, home = route()
    assert (lunch.before, lunch.after) == ("甲园", "丙馆")
    assert dinner.before == "丙馆" and dinner.lodging
    assert next_lunch.before == "丁园" and not next_lunch.lodging
    assert home.skip and not next_lunch.skip


def test_mr02_meal_diversity_and_reason():
    """三顿各两家，各自有距离证据，住宿不会跨到退房后的午餐。"""
    shops = [restaurant(i) for i in range(1,7)]
    points = {s.name: (32, 118 + i * .002) for i,s in enumerate(shops)}
    points.update(甲园=(32,118), 丙馆=(32,118.001), 丁园=(32,118.005))
    meals = allocate(route(), shops, points, {"候选甲": (32,118.01)})
    assert [len(m.options) for m in meals] == [2,2,2,0]
    assert len({s.name for m in meals for s in m.options}) == 6
    assert all("甲园" in s.reason and "丙馆" in s.reason for s in meals[0].options)
    assert "候选甲" in meals[1].options[0].reason and meals[1].options[0].name == "店6"
    assert all("候选甲" not in s.reason and "丁园" in s.reason for s in meals[2].options)


def test_mr03_no_invented_matches():
    """店少时可少列，不能把远店、未定位门店或返程后的餐次补满。"""
    spots = {"甲园": (32,118), "店1": (32,118.002), "店2": (32,119)}
    meals = allocate(route(), [restaurant(i) for i in (1,2,3)], spots, {})
    assert [s.name for s in meals[0].options] == ["店1"]
    assert all(not m.options and m.context for m in meals[1:])


def test_mr04_same_street_number():
    """跨门面的门牌可匹配两端，其他门牌和异街同号不得通过。"""
    match = dining_location.same_address
    assert match("人民路17-19号","街道人民路19号")
    assert not match("人民路17-19号","人民路18号")
    assert not match("人民路17号","人民路171号")
    assert not match("人民路17号","民主路17号")


async def test_mr05_convert_hotel(monkeypatch):
    """只把酒店公开坐标发给坐标转换服务。转换失败时不能拿原始 GPS 计算。"""
    monkeypatch.setenv("AMAP_WEB_SERVICE_KEY","test")
    get = AsyncMock(side_effect=[{"locations":"118.003,32.002"}, ValueError()])
    monkeypatch.setattr(dining_location.amap, "_get", get)
    stay = ReferenceItem(name="酒店", source="test", detail="资料",point=Point(lat=32,lng=118,system="WGS84"))
    assert await dining_location.hotels([stay]) == {"酒店":(32.002,118.003)}
    assert not await dining_location.hotels([stay])
    assert set(get.await_args.kwargs) == {"locations","coordsys"} and "point" not in stay.model_dump()


async def test_mr06_async_filters_and_readback(monkeypatch):
    """门店先返回时等到住宿完成。按人均限制排除超额项，归档只存已核实说明。"""
    session, plan = sample()
    session.intent.dining_max_per_person = 78
    async def slow(*args):
        await asyncio.sleep(.02)
        return [ReferenceItem(name="住宿甲", source="高德地图", detail="同城",
                              point=Point(lat=32,lng=118))], "仅供位置参考"
    monkeypatch.setattr(route_research,"stays",slow)
    monkeypatch.setattr(route_research,"ticket",AsyncMock(side_effect=TimeoutError))
    monkeypatch.setattr(route_research,"restaurants",AsyncMock(return_value=[restaurant(1),restaurant(2)]))
    monkeypatch.setattr(dining_location,"positions",AsyncMock(return_value={"店2":(32,118)}))
    with with_research("public"):
        result = await route_research.enrich(session,plan)
    loaded = TravelReferences.model_validate_json(result.model_dump_json())
    assert [s.name for s in loaded.meals[1].options] == ["店2"]
    assert "住宿甲" in loaded.meals[1].options[0].reason and not loaded.dining


async def test_mr07_search_dedup_and_avoid(monkeypatch):
    """多个检索返回相同门店时只核验一次，不再先截两家，也不会混入已排除商家。"""
    urls = [f"https://www.dianping.com/shop/{i}" for i in range(1,6)]
    search = AsyncMock(return_value=urls)
    monkeypatch.setattr(public_references, "discover", search)
    pages = AsyncMock(return_value="详情")
    monkeypatch.setattr(public_references, "read_public", pages)
    monkeypatch.setattr(public_references, "parse_restaurant",
                        lambda city, body, url: restaurant(int(url.split("/")[4])))
    result = await public_references.restaurants("南京", ("店2",), ("甲园","乙园"))
    assert [s.name for s in result] == ["店1","店3","店4","店5"]
    assert search.await_count == 5 and pages.await_count == 5


def test_mr08_final_local_dinner():
    """晚餐后才返程则保留晚餐。下午才到的行程不凭空加一顿当地午饭。"""
    day = DayPlan(day=1,title="一日",morning="出发",afternoon="游览甲园",evening="晚餐后返程")
    lunch, dinner = windows([day], [], Facts(start_period="afternoon", end_period="evening"))
    assert lunch.skip and not dinner.skip


def test_mr09_hotel_changes_rank():
    """同一景点搭配两家不同的住宿，第一推荐应随返店距离变化。"""
    slot = Window(1,"dinner","甲园","",True)
    locations = {"甲园":(32,118),"店1":(32,117.99),"店2":(32,118.01)}
    shops = [restaurant(1), restaurant(2)]
    for name in ("店1","店2"):
        meal = allocate([slot],shops,locations,{"酒店":locations[name]})[0]
        assert meal.options[0].name == name


async def test_mr10_official_alias_only(monkeypatch):
    """正式名与用户叫法可能不同，不能错用恰好以景点名开头的餐厅坐标。"""
    poi = {"adname":"示例县","name":"城市自然园","location":"118,32","business":{"alias":"公园；自然园"}}
    other = {"adname":"示例县","name":"自然园·自助餐厅","location":"118.1,32"}
    monkeypatch.setattr(dining_location.amap, "_get", AsyncMock(return_value={"pois":[other,poi]}))
    assert await dining_location.locate("示例","自然园") == (32,118)
    poi["business"] = {}
    assert not await dining_location.locate("示例","自然园")
    # 地图常为正式名称补充“景区”，附属停车场和售票处必须继续排除。
    assert dining_location.named_poi("自然园", "自然园景区", None)
    assert not dining_location.named_poi("自然园", "自然园景区停车场", None)
    assert not dining_location.named_poi("自然园", "自然园景区售票处", None)


def test_mr11_no_reuse_when_supply_is_short():
    """四家店分给三顿，原先允许两家重复。现在先保证三顿有店，再把多出的一家分给其中一顿。"""
    shops = [restaurant(i) for i in range(1,5)]
    points = {s.name:(32,118) for s in shops}
    points.update(甲园=(32,118), 丙馆=(32,118), 丁园=(32,118))
    meals = allocate(route(),shops,points,{})
    names = [s.name for m in meals for s in m.options]
    assert len(names) == len(set(names)) == 4
    assert sorted(len(m.options) for m in meals) == [0,1,1,2]


async def test_mr12_verified_poi_fallback(monkeypatch):
    """门票已核实的官方场馆同名同城，只有明确 GCJ02 的点能补入高德距离计算。"""
    import json
    session, plan = sample()
    site = "https://gs.ctrip.com/html5/you/sight/demo/123.html"
    def offer(system):
        poi = dict(isFree=True,businessId=123,poiName="甲园",districtName="南京",
                   tagCollection={"tagNameList":["免费开放"]},
                   ggCoordinate={"coordinateType":system,"latitude":32,"longitude":118})
        source = json.dumps({"props":{"pageProps":{"initialState":{"baseData":poi}}}})
        body = f'<script id="__NEXT_DATA__">{source}</script>'
        return public_references.ctrip_free("甲园", body, site, "南京")
    assert offer("BD09").point is None
    ticket = route_research.VisitReference(day=1,place="甲园",offer=offer("GCJ02"))
    monkeypatch.setattr(route_research,"ticket",AsyncMock(return_value=ticket))
    monkeypatch.setattr(route_research,"stays",AsyncMock(return_value=([], "待核")))
    monkeypatch.setattr(route_research,"restaurants",AsyncMock(return_value=[restaurant(1)]))
    monkeypatch.setattr(dining_location,"positions",AsyncMock(return_value={"店1":(32,118.01)}))
    with with_research("public"):
        info = await route_research.enrich(session,plan)
    assert "甲园" in info.meals[0].options[0].reason and not info.dining


def test_mr13_price_comparison():
    """比较只限这一餐返回的店，远处低价店不能影响差价，不推断儿童用餐金额。"""
    spots = {"甲园":(32,118),"店1":(32,118.001),"店6":(32,118.003),"店9":(32,119)}
    options = allocate(route(), [restaurant(i) for i in (1,6,9)],spots,{})[0].options
    assert len(options) == 2 and "少 5 元" in options[1].reason
    assert "最低" not in options[0].reason


def test_mr14_rest_between_visit_and_dinner():
    """上午参观、下午午睡，晚餐不再以上午的游览点为起点。"""
    session, plan = sample()
    plan.itinerary[0].afternoon = "午饭后留在住处午睡"
    slots = windows(plan.itinerary, route_research.verified_marks(plan), session.intent.facts)
    points = {"甲园": (32,118), "店1": (32,118.01), "店2": (32,118.1)}
    meals = allocate(slots, [restaurant(1), restaurant(2)], points, {"酒店": (32,118.1)})
    dinner = meals[1].options[0]
    assert dinner.name == "店2" and "酒店" in dinner.reason and "甲园" not in dinner.reason


async def test_mr15_poi_destination_routes_city_queries(monkeypatch):
    """用户选的是景点时，在同一行政区查餐厅与住宿。日程和票务保留原始景点名。"""
    session, plan = sample()
    session.intent.facts.destination = "甲园"
    monkeypatch.setenv("AMAP_WEB_SERVICE_KEY","test")
    poi = {"name":"甲公园","cityname":"示例市","adname":"示例县","business":{"alias":"甲园"}}
    monkeypatch.setattr(dining_location.amap,"_get",AsyncMock(return_value={"pois":[poi]}))
    monkeypatch.setattr(route_research,"ticket",AsyncMock(side_effect=TimeoutError))
    monkeypatch.setattr(route_research,"stays",AsyncMock(return_value=([], "待核")))
    monkeypatch.setattr(route_research,"restaurants",AsyncMock(return_value=[]))
    with with_research("public"):
        await route_research.enrich(session,plan)
    assert route_research.restaurants.await_args.args[0] == "示例县"
    assert route_research.stays.await_args.args[1:4] == ("示例县","甲园",False)
    assert route_research.ticket.await_args.args[1:3] == ("示例县","甲园")
    assert session.intent.facts.destination == "甲园"
    # 同名异地歧义不可按第一条推断，禁止联网时连定位都不发起。
    poi2 = dict(poi,cityname="另一市",adname="另一县")
    monkeypatch.setattr(dining_location.amap,"_get",AsyncMock(return_value={"pois":[poi,poi2]}))
    assert await dining_location.visit_city("甲园") is None
    session.intent.access.web=False
    with with_research("rates"):
        await route_research.enrich(session,plan)
    assert dining_location.amap._get.await_count == 1
