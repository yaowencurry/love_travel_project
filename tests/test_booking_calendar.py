"""从用户可见的下载链接解码日历，核对中文、票面时间和预留提醒。"""
import base64
from datetime import date, time
from html.parser import HTMLParser

from tests.test_offline_itinerary import trip
from travel_agent.itinerary_export import render_itinerary
from travel_agent.map_models import Place
from travel_agent.reservations import Reservation, add_reservation, calendar_numbers, remove_reservation


def test_calendar_numbers_survive_removal_reload_and_rebooking():
    """重启后重订同一车票应产生新事件，之前删除的编号不能被重新分配。"""
    session = trip()
    booking = Reservation(kind="train", name="G1", day=1, date=date(2027,1,1),
                          deadline=time(5), buffer_minutes=0, place=Place(name="车站", lon=120, lat=30))
    add_reservation(session, booking)
    add_reservation(session, booking.model_copy(update={"name":"G2"}))
    assert calendar_numbers(session) == [0, 1]
    remove_reservation(session, 0)
    session = type(session).model_validate_json(session.model_dump_json())
    assert calendar_numbers(session) == [1]
    remove_reservation(session, 0)
    add_reservation(session, booking)
    assert calendar_numbers(session) == [2]


class CalendarLink(HTMLParser):
    """读取 HTML 属性，不依赖属性顺序或链接的 CSS 类名。"""

    filename = "reservations.ics"

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "a" and fields.get("download") == self.filename:
            self.url = fields["href"]


def test_booking_calendar_from_offline_html():
    """从两条不同预订携带的下载文件，复核内容和跨午夜提醒。"""
    session = trip()
    assert 'reservations.ics' not in render_itinerary(session)
    station = Place(name="杭州,东站", lon=120, lat=30)
    ticket = Reservation(kind="train", name="车票" * 30, day=1, date=date(2027,1,1),
                         deadline=time(0,5), buffer_minutes=20, place=station)
    # 两个同名地点使用不同坐标系，确保只有标准经纬度写入日历。
    hotel = ticket.model_copy(update={"kind": "hotel", "buffer_minutes": 0,
                                      "place": station.model_copy(update={"crs": "GCJ02"})})
    session.reservations = [ticket, hotel]
    parser = CalendarLink()
    parser.feed(render_itinerary(session))
    raw = base64.b64decode(parser.url.split(",",1)[1])
    assert max(map(len,raw.split(b"\r\n"))) <= 75
    calendar = raw.replace(b"\r\n ",b"").decode()
    assert calendar.count("BEGIN:VEVENT\r\n") == 2
    assert calendar.count("BEGIN:VALARM\r\n") == 1
    assert "TRIGGER:-PT20M\r\n" in calendar
    assert "DTSTART:20261231T160500Z\r\n" in calendar
    assert "LOCATION:杭州\\,东站\r\n" in calendar
    assert calendar.count("GEO:") == 1
    assert "GEO:30.000000;120.000000\r\n" in calendar.split("END:VEVENT")[0]
    assert calendar.count("LOCATION:杭州\\,东站\r\n") == 2
    assert "SUMMARY:最晚到店 · " + ticket.name in calendar


def test_timed_admission_uses_entry_label_and_previous_day():
    """凌晨入场的提前到达时间可跨日，不应套用酒店的截止文案。"""
    session = trip()
    session.reservations = [Reservation(kind="admission", name="夜游", day=1, date=date(2027,1,1),
        deadline=time(0,10), place=Place(name="入口",lon=120,lat=30), buffer_minutes=20)]
    html = render_itinerary(session)
    assert "00:10 入场" in html and "2026-12-31 23:50" in html
    parser = CalendarLink()
    parser.feed(html)
    content = base64.b64decode(parser.url.split(",",1)[1]).decode()
    assert "SUMMARY:入场 · 夜游" in content and "TRIGGER:-PT20M" in content


def test_daily_calendar_requires_a_date_for_each_activity_day():
    """跨出日期范围或重复日号时，保留普通行程单，避免输出错误的日历。"""
    from datetime import datetime, timezone
    from travel_agent.travel_context import TemporalContext, DateRange

    session = trip()
    snap = session.snapshots[-1]
    assert "itinerary-days.ics" not in render_itinerary(session)
    snap.temporal_context = TemporalContext(current_time=datetime.now(timezone.utc), timezone="Asia/Shanghai",
        date_range=DateRange(start=date(2027, 1, 1), end=date(2027, 1, 1)), explanation="日期已确认")
    # 在日历说明中保留手动确认的信息，同时验证地名的特殊符号会被转义。
    session.slot_places["1/morning"] = {"name": "河畔,东门", "lat": 30, "lon": 120}
    session.slot_departures["1/morning"] = "10:45"
    parser = CalendarLink()
    parser.filename = "itinerary-days.ics"
    parser.feed(render_itinerary(session))
    calendar = base64.b64decode(parser.url.split(",", 1)[1]).replace(b"\r\n ", b"").decode()
    assert r"活动地点 · 河畔\,东门\n  离开活动时间 · 10:45\n下午" in calendar
    assert "BEGIN:VALARM" not in calendar
    # 定时提醒独立下载。北京时间元旦凌晨应正确换算至上一年的 UTC 时间。
    session.slot_departures["1/morning"] = "00:10"
    reminders = CalendarLink()
    reminders.filename = "departures.ics"
    reminders.feed(render_itinerary(session))
    alarm = base64.b64decode(reminders.url.split(",", 1)[1]).replace(b"\r\n ", b"").decode()
    assert "DTSTART:20261231T161000Z" in alarm and "TRIGGER:PT0S" in alarm
    assert r"LOCATION:河畔\,东门" in alarm
    other = snap.itinerary[0].model_copy()
    snap.itinerary.append(other)
    assert "departures.ics" not in render_itinerary(session)
    assert "itinerary-days.ics" not in render_itinerary(session)
    other.day = 2
    assert "itinerary-days.ics" not in render_itinerary(session)
