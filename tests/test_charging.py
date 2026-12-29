"""覆盖弯曲道路、重复站点、分段失效及换站后的局部保存。"""
import pytest
from travel_agent import charging
from travel_agent.plan_adjustments import DriveRequest, Place, DriveLeg, Adjustment, apply_adjustment
from travel_agent.agent_models import AgentSession, AgentSnapshot


def point(name, x, y):
    return Place(name=name, poi_id=name, lon=x, lat=y, crs="GCJ02")


@pytest.mark.asyncio
async def test_winding_route_and_isolated_replacement(monkeypatch):
    start, end = point("起点",10,10), point("终点",12,10)
    called = []
    async def path(a,b,geometry):
        assert geometry
        return {"distance":10000,"cost":{"duration":600},"steps":[{"polyline":"10,10;10,12;12,12;12,10"}]}
    stations = [point(n,11,12) for n in ("失效","近站","远站")]
    async def nearby(center, category):
        assert category == "充电站" and center.lat > 11.8
        return stations
    async def route(a,b):
        called.append((a.name,b.name))
        if b.name == "失效":
            raise ValueError("无法到达")
        length = 7 if "远站" in (a.name,b.name) else 6
        return DriveLeg(provider="amap",start=a,end=b,km=length,minutes=length)
    monkeypatch.setattr(charging.amap,"driving_path",path)
    monkeypatch.setattr(charging.amap,"nearby",nearby)
    monkeypatch.setattr(charging.amap,"route",route)
    choices = await charging.compare(DriveRequest(start=start,end=end))
    assert [x.extra_minutes for x in choices] == [2,4]
    assert choices[0].extra_km == 2 and len(called)==5
    session = AgentSession(snapshots=[AgentSnapshot(stage="completed",summary="归档")])
    prior = session.snapshots[-1].model_copy(deep=True)
    for choice in choices:
        apply_adjustment(session,Adjustment(version=session.updated_at,charging_stop=choice))
    assert session.snapshots[-1] == prior
    assert session.charging_stops == [choices[1]]
    assert len(called)==5  # 确认直接复用核算结果。


def test_remove_stop_keeps_other_route_and_manual_cost():
    """取消某段经停只更新对应记录，费用是独立的手填预算。"""
    from travel_agent.map_models import ChargingStop

    def stop(name):
        start, station, end = point("起点", 10, 10), point(name, 11, 10), point("终点"+name, 12, 10)
        def leg(a, b):
            return DriveLeg(start=a, end=b, km=5, minutes=6)
        return ChargingStop(direct=leg(start, end), arrival=leg(start, station), onward=leg(station, end))

    first, second = stop("甲"), stop("乙")
    session = AgentSession(snapshots=[AgentSnapshot(stage="completed", summary="两段路线")],
                           charging_stops=[first, second], cost_overrides={"charging": 40})
    for fields in ({"remove_charging_index": 2}, {"remove_charging_index": 0, "costs": {"charging": 0}}):
        with pytest.raises(ValueError):
            apply_adjustment(session, Adjustment(version=session.updated_at, **fields))
        assert session.charging_stops == [first, second]
    apply_adjustment(session, Adjustment(version=session.updated_at, remove_charging_index=0))
    assert session.charging_stops == [second]
    assert session.cost_overrides["charging"] == 40
