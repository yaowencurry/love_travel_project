"""跨日顺移覆盖引用、地点、原始日级依据和旧行程缺字段的情况。"""
import pytest
from travel_agent.activity_order import Move,apply_move,preview
from travel_agent.agent_models import AgentSession,AgentSnapshot
from travel_agent.models import DayPlan,NoteCitation


def test_explicit_clear_and_later_edit_survive_move_undo():
    """清空与填写互斥，撤销时保留用户在调序后新填的时间。"""
    from travel_agent.activity_order import remember_move, undo_last_move
    day = DayPlan(day=1, title="西湖", morning="骑车", afternoon="散步", evening="用餐")
    session = AgentSession(snapshots=[AgentSnapshot(stage="completed", summary="测试", itinerary=[day])],
                           slot_departures={"1/morning":"10:00"})
    fields = {"source":"1/morning", "target":"1/afternoon", "clear_departure":True}
    with pytest.raises(ValueError):
        Move(**fields, departure="11:00")
    remember_move(session, Move(**fields, mode="swap"))
    assert session.slot_departures == {}
    session.slot_departures["1/afternoon"] = "16:00"
    undo_last_move(session)
    assert session.slot_departures == {"1/morning":"16:00"}


@pytest.mark.parametrize("source,target", [("1/morning","2/evening"),("2/evening","1/morning")])
def test_round_trip(source,target):
    days=[DayPlan(day=n,title=str(n),morning=f"{n}早",afternoon=f"{n}午",evening=f"{n}晚") for n in (1,2)]
    days[0].citations=[NoteCitation(note_id="day",quote="当天适用"),NoteCitation(note_id="slot",quote="仅限下午",period="afternoon")]
    days[0].revised_periods.append("afternoon")
    s=AgentSession(snapshots=[AgentSnapshot(stage="completed",summary="测试",itinerary=days)],
        slot_places={"1/afternoon":{"name":"地点","lat":30,"lon":120}},slot_departures={"2/evening":"17:00"})
    original=s.model_dump()
    move=Move(source=source,target=target)
    rows=preview(s,move)
    assert s.model_dump()==original and next(r for r in rows if r.key==target).original==source
    apply_move(s,move)
    assert days[0].citations[0].period is None
    apply_move(s,Move(source=target,target=source))
    assert s.model_dump()==original
    with pytest.raises(ValueError):
        apply_move(s,Move(source=source,target="3/morning"))


def test_swap_only_moves_endpoints_and_persists_undo_mode():
    """间隔四个时段互换，验证中间安排不动，重载后的逆操作仍为互换。"""
    from travel_agent.activity_order import remember_move, undo_last_move
    days = [DayPlan(day=number, title=str(number), morning=f"{number}早", afternoon=f"{number}午",
                    evening=f"{number}晚") for number in (1, 2)]
    session = AgentSession(snapshots=[AgentSnapshot(stage="completed",summary="互换",itinerary=days)])
    original = session.model_dump()
    move = Move(source="2/evening", target="1/morning", mode="swap")
    rows = preview(session, move)
    assert [row.text for row in rows] == ["2晚", "1午", "1晚", "2早", "2午", "1早"]
    remember_move(session, move)
    restored = AgentSession.model_validate_json(session.model_dump_json())
    undo_last_move(restored)
    assert restored.model_dump() == original


def test_undo_persists_latest_move_and_preserves_later_edits():
    """撤销记录能从归档读回，只回退最近一次调序和随调序覆盖的时间。"""
    from travel_agent.activity_order import remember_move, undo_last_move
    day=DayPlan(day=1,title="出行",morning="车站",afternoon="余村",evening="返程",
                citations=[NoteCitation(note_id="a",quote="停车",period="afternoon"),
                           NoteCitation(note_id="b",quote="出行")])
    s=AgentSession(snapshots=[AgentSnapshot(stage="completed",summary="测试",itinerary=[day])])
    remember_move(s,Move(source="1/afternoon",target="1/morning",departure="10:00"))
    once=s.snapshots[-1].itinerary[0].model_dump()
    remember_move(s,Move(source="1/morning",target="1/evening",departure="17:00"))
    restored=AgentSession.model_validate_json(s.model_dump_json())
    undo_last_move(restored)
    assert restored.snapshots[-1].itinerary[0].model_dump()==once
    assert restored.slot_departures=={"1/morning":"10:00"}
    with pytest.raises(ValueError):
        undo_last_move(restored)
    s.slot_departures["1/evening"]="18:00"
    s.snapshots[-1].itinerary[0].evening="后来修改的活动"
    undo_last_move(s)
    assert s.slot_departures["1/morning"]=="18:00"
    assert s.snapshots[-1].itinerary[0].morning=="后来修改的活动"
