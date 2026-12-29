"""确认单、时间约束、旧归档及费用编辑相互独立。"""
from datetime import date
import pytest
from travel_agent.plan_adjustments import Adjustment, apply_adjustment
from travel_agent.reservations import Reservation
from travel_agent.agent_models import AgentSession, AgentSnapshot
from travel_agent.models import DayPlan
from travel_agent.itinerary_export import render_itinerary
from travel_agent.travel_context import TemporalContext, DateRange
from datetime import datetime, timezone


def test_booking_dates_and_immutable_modifications():
    day=DayPlan(day=1,title="安吉",morning="出发",afternoon="散步",evening="回家")
    snap=AgentSnapshot(stage="completed",summary="行程",itinerary=[day],
        temporal_context=TemporalContext(current_time=datetime.now(timezone.utc),timezone="Asia/Shanghai",
        date_range=DateRange(start=date(2026,12,13),end=date(2026,12,13)),explanation="旅行日期"))
    s=AgentSession(stage="completed",snapshots=[snap])
    r=Reservation(kind="train",name="G1234",day=1,date="2026-12-13",deadline="16:20",
        place={"name":"杭州西站","lon":120,"lat":30},buffer_minutes=30)
    def save(**fields):
        apply_adjustment(s,Adjustment(version=s.updated_at,**fields))
    for invalid in [r.model_copy(update={"day":2}),r.model_copy(update={"date":date(2026,12,14)})]:
        with pytest.raises(ValueError):
            save(reservation=invalid)
    save(reservation=r)
    with pytest.raises(ValueError):
        save(reservation=r)
    save(slot={"day":1,"period":"afternoon","text":"离开余村","departure":"15:30"})
    assert "离开活动时间 15:30" in render_itinerary(s)
    assert s.reservations == [r] and "16:20 发车" in render_itinerary(s)
    assert AgentSession.model_validate(s.model_dump(exclude={"reservations"})).reservations == []


def test_edit_booking_rejects_duplicate_or_wrong_day():
    """替换前复用新增校验，非法改签不能先删掉原记录。"""
    from tests.test_offline_itinerary import trip
    from travel_agent.reservations import calendar_numbers
    session = trip()
    booking = Reservation(kind="train", name="G1", day=1, date="2027-01-01", deadline="01:20",
                          place={"name":"验收站", "lon":120, "lat":30}, buffer_minutes=10)
    other = booking.model_copy(update={"name":"G2"})
    session.reservations = [booking, other]
    for index, item in [(0,other), (1,other.model_copy(update={"day":2})), (2,booking)]:
        with pytest.raises(ValueError):
            apply_adjustment(session, Adjustment(version=session.updated_at,
                reservation_edit={"index":index,"booking":item}))
        assert session.reservations == [booking, other]
    changed = booking.model_copy(update={"name":"G3"})
    apply_adjustment(session, Adjustment(version=session.updated_at,
        reservation_edit={"index":0,"booking":changed}))
    assert session.reservations == [changed, other]
    assert calendar_numbers(session) == [0, 1]


def test_remove_booking_checks_original_index_and_rejects_combined_changes():
    """同名车次按原序号删除，组合请求失败后连标题也不能发生变化。"""
    session = AgentSession(stage="completed", snapshots=[AgentSnapshot(stage="completed", summary="已完成")])
    item = Reservation(kind="train", name="G1", day=1, date="2027-01-01", deadline="01:20",
                       place={"name":"验收站", "lon":120, "lat":30}, buffer_minutes=10)
    other = item.model_copy(update={"buffer_minutes": 15})
    session.reservations = [item, other]
    original = session.model_dump()
    for fields in ({"remove_reservation_index": 2}, {"remove_reservation_index": False},
                   {"remove_reservation_index": 0, "display_name": "不应写入"}):
        with pytest.raises(ValueError):
            apply_adjustment(session, Adjustment(version=session.updated_at, **fields))
        assert session.model_dump() == original
    apply_adjustment(session, Adjustment(version=session.updated_at, remove_reservation_index=0))
    assert session.reservations == [other]


def test_buffer_edit_preserves_original_on_invalid_index_or_duplicate():
    """原归档允许同一车次有不同提前量，修改时不能让两条预订完全相同。"""
    s = AgentSession(stage="completed", snapshots=[AgentSnapshot(stage="completed", summary="已完成")])
    item = Reservation(kind="train", name="G1", day=1, date="2027-01-01", deadline="01:20",
                       place={"name":"验收站", "lon":120, "lat":30}, buffer_minutes=10)
    s.reservations = [item, item.model_copy(update={"buffer_minutes": 15})]
    for index, minutes in [(2, 0), (0, 15)]:
        with pytest.raises(ValueError):
            apply_adjustment(s, Adjustment(version=s.updated_at, reservation_buffer={"index":index, "minutes":minutes}))
        assert [r.buffer_minutes for r in s.reservations] == [10, 15]
    apply_adjustment(s, Adjustment(version=s.updated_at, reservation_buffer={"index":0, "minutes":0}))
    assert [r.buffer_minutes for r in s.reservations] == [0, 15]
