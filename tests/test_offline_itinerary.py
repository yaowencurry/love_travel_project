"""离线行程单边界回归。所有案例使用独立构造的归档，无需联网。"""
from datetime import date, time
import re

from travel_agent.agent_models import AgentSession, AgentSnapshot
from travel_agent.itinerary_export import render_itinerary
from travel_agent.map_models import ChargingStop, DriveLeg, Place
from travel_agent.models import DayPlan, TripRequest
from travel_agent.reservations import Reservation


def trip():
    """只有一天，没有规划日历、报价或预订，模拟可继续导出的早期归档。"""
    day = DayPlan(day=1, title="一日游", morning="出门", afternoon="休息", evening="返程")
    snapshot = AgentSnapshot(stage="completed", summary="一日游", itinerary=[day])
    return AgentSession(stage="completed", snapshots=[snapshot])


def test_old_archive_has_no_invented_dates_or_party():
    """没有日期、人数、选站时，离线文件只展示有依据的字段。"""
    html = render_itinerary(trip())
    for absent in ('<time ', '人同行', '按天跳转', '备好预订凭证', '核对出发电量'):
        assert absent not in html
    assert '待补价 7 项' in html


def test_schedule_summary_counts_distinct_days_for_both_exports():
    """相同条数也可能有缺漏。只提示，不修订旧归档的编号和标题。"""
    session = trip()
    session.trip_request = TripRequest(origin="杭州", destination="余村", days=1)
    assert "日程完整性核对" not in render_itinerary(session)
    session.trip_request.days = 3
    days = session.snapshots[-1].itinerary
    days.extend([days[0].model_copy(), days[0].model_copy(update={"day":4})])
    for include_budget in (True, False):
        html = render_itinerary(session, include_budget=include_budget)
        for message in ("已安排 2 天", "缺少安排：第 2 天、第 3 天", "超出原计划：第 4 天", "重复安排：第 1 天"):
            assert message in html
    assert [day.day for day in days] == [1, 1, 4]


def test_place_directory_keeps_coordinate_systems_separate():
    """坐标数值相同但坐标系不同的地点不得合并，缺失经度的旧地点不进入地点簿。"""
    from travel_agent.offline_places import offline_places
    session = trip()
    periods = {"morning":"上午", "afternoon":"下午", "evening":"晚上"}
    assert not offline_places(session, periods)
    point = {"name":"站点<一>", "lon":120, "lat":30}
    session.slot_places = {"1/morning":point, "1/afternoon":{**point, "crs":"GCJ02"},
                           "1/evening":{"name":"无坐标"}}
    html = offline_places(session, periods)
    assert html.count("<li>") == 2
    assert "WGS84" in html and "GCJ02" in html and "无坐标" not in html
    assert "站点&lt;一&gt;" in html


def test_kml_preserves_names_and_excludes_unconverted_points():
    """纯高德地点不生成空附件，重复地点合并，特殊字符可被 XML 客户端解析。"""
    from base64 import b64decode
    from xml.etree import ElementTree
    session = trip()
    point = {"name":"站点<一>&二", "lon":120, "lat":30}
    session.slot_places = {"1/morning":{**point, "crs":"GCJ02"}}
    assert "places.kml" not in render_itinerary(session)
    session.slot_places.update({"1/afternoon":point, "1/evening":point})
    data = re.search(r'base64,([^"]+)" download="places.kml"', render_itinerary(session))
    root = ElementTree.fromstring(b64decode(data.group(1)))
    assert [node.text for node in root.findall(".//{*}name")] == [point["name"]]


def test_shared_export_omits_budget_and_embedded_spreadsheet():
    """只裁掉指定分区，保留活动原文，下载完整行程时预算仍在。"""
    session = trip()
    session.snapshots[-1].itinerary[0].morning = "出门乘车 5 元"
    shared = render_itinerary(session, include_budget=False)
    assert "出门乘车 5 元" in shared
    assert "分项预算" not in shared and "text/csv" not in shared
    assert "分项预算" in render_itinerary(session)


def test_meal_download_preserves_prices_and_protects_text():
    """旧归档隐藏入口，外部名称中的逗号、换行和公式前缀不会改变表格结构。"""
    import base64
    import csv
    from io import StringIO
    from travel_agent.meal_budget import MealBudgetLine

    session = trip()
    assert "meals.csv" not in render_itinerary(session)
    session.meal_budget_lines = [
        MealBudgetLine(poi_id="demo", name=" =1+1", address="东门,二楼\n临街", per_person=12.35, diners=3)
    ]
    data = re.search(r'base64,([^"]+)" download="meals.csv"', render_itinerary(session))
    assert data
    stream = StringIO(base64.b64decode(data[1]).decode("utf-8-sig"))
    assert list(csv.reader(stream))[1:] == [["1", "' =1+1", "东门,二楼\n临街", "12.35", "3", "37.05"]]


def test_over_budget_with_unknown_costs():
    """超额和待补价可同时成立；人均金额只以已知支出为分子。"""
    session = trip()
    session.trip_request = TripRequest(origin="杭州", destination="余村", days=1, travelers=2, budget_cny=50)
    session.cost_overrides = {"parking": 55.5}
    html = render_itinerary(session)
    for expected in ("已知支出超预算 5.50 元", "已知金额人均 27.75 元", "待补价 6 项"):
        assert expected in html


def test_midnight_arrival_and_stable_booking_links():
    """按发车时刻排序后，行程内的索引仍指向相同预订。"""
    session = trip()
    station = Place(name="车站", lon=120, lat=30)
    early = Reservation(kind="train", date=date(2027, 1, 1), day=1, name="早班车",
                        deadline=time(0, 5), place=station, buffer_minutes=15)
    session.reservations = [early.model_copy(update={"deadline": time(14), "name": "下午车"}), early]
    html = render_itinerary(session)
    assert html.index('id="booking-1"') < html.index('id="booking-0"')
    # 链接允许携带 rel 等属性，断言只关心目标和可见名称。
    assert re.search(r'<a href="#booking-1"[^>]*>当天已订 · 早班车</a>', html)
    assert '最迟抵达 2026-12-31 23:50' in html
    assert 'coordinate=wgs84' in html


def test_known_zero_toll_is_distinct_from_missing_leg():
    """两段明确免收费时给出零元，一段缺失时不能承诺免费。"""
    session = trip()
    point = Place(name="站点", lon=120, lat=30, crs="GCJ02")
    leg = DriveLeg(start=point, end=point, minutes=10, km=5, tolls_cny=0)
    stop = ChargingStop(direct=leg, arrival=leg, onward=leg.model_copy())
    session.charging_stops = [stop]
    assert '经停路桥费估算 · 0.00 元' in render_itinerary(session)
    stop.onward.tolls_cny = None
    assert '经停路桥费估算 · 待核对' in render_itinerary(session)


def test_no_prices_cannot_imply_available_balance():
    """实测归档有预算但七项缺价，不能让同行人误读为仍可花完预算。"""
    session = trip()
    session.trip_request = TripRequest(origin="杭州", destination="余村", days=1, budget_cny=800)
    html = render_itinerary(session)
    assert '全部费用待补价' in html and '按已知金额剩余' not in html
    session.cost_overrides = {"parking": 0}
    assert '按已知金额剩余 800.00 元' in render_itinerary(session)
