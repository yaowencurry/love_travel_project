"""多城预报和出发前自动版本。固定时间与预报可控，所有写入都在临时目录。"""
import asyncio
from datetime import timedelta

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.test_weather import NOW, calendar, provider_for
from travel_agent.agent_models import AgentSession, AgentSnapshot, ChatMessage
from travel_agent.departure_api import departure_router
from travel_agent.departure_policy import next_check, replan
from travel_agent.departure_service import DepartureService
from travel_agent.models import DayPlan
from travel_agent.plan_store import JsonPlanStore
from travel_agent.weather import resolve_weather
from travel_agent.weather_route import daily_route

ROUTE = "明天从上海出发，第一天杭州，第二天苏州"
START = NOW.date() + timedelta(days=1)


def archived(tmp_path):
    """两天分别测试晴雨对调和全部时段低温时的室内备选。"""
    env = calendar.build(request=None, user_message=ROUTE)
    env.weather_context.route = ["杭州", "苏州"]
    snapshot = AgentSnapshot(stage="plan_draft", summary="两城",
        temporal_context=env.temporal_context, weather_context=env.weather_context,
        itinerary=[DayPlan(day=1, title="杭州", morning="室内看展", afternoon="西湖骑行", evening="晚餐"),
                   DayPlan(day=2, title="苏州", morning="户外漫步", afternoon="休息", evening="回家")])
    session = AgentSession(stage="plan_draft", messages=[ChatMessage(content=ROUTE)], snapshots=[snapshot])
    store = JsonPlanStore(tmp_path/"plans.json")
    store.save(session)
    return session, store


@pytest.mark.parametrize("text", [
    ROUTE, "明天杭州，后天苏州", "12月24日杭州，12月25日苏州",
    "2026-12-24杭州，2026-12-25苏州", "明天出发 D1杭州 D2苏州",
    "明天从上海出发，杭州→苏州共2天", "明天去杭州，再去苏州，两天",
])
@pytest.mark.asyncio
async def test_correct_city_per_day(text):
    env = calendar.build(request=None, user_message=text)
    calls = []
    weather = await resolve_weather(env, [text], provider_for(calls))
    assert [(d.day, d.city) for d in weather.days] == [(START, "杭州"), (START+timedelta(days=1), "苏州")]
    assert [req.url.params["latitude"] for req in calls] == ["30.25", "31.2989"]
    assert "上海" not in weather.destination


def test_day_changes_sparse_and_ambiguous():
    assert daily_route([ROUTE, "第二天改去南京", "继续"], START, 2, "") == ["杭州", "南京"]
    assert daily_route([ROUTE, "改去北京"], START, 2, "") == ["北京"] * 2
    assert daily_route(["第一天杭州，第三天苏州"], START, 3, "杭州") == ["杭州", "", "苏州"]
    assert daily_route(["杭州→苏州"], START, 3, "杭州") == ["", "", ""]
    assert daily_route(["按草案"], START, 2, "杭州", {1:"杭州漫步",2:"苏州园林"}) == ["杭州","苏州"]


@pytest.mark.asyncio
async def test_partial_forecast_and_repeated_cities():
    class Outage:
        def __init__(self):
            self.calls = []
        async def query(self, city):
            self.calls.append(city)
            if city == "杭州":
                raise httpx.ReadTimeout("仅杭州超时")
            return await provider_for([]).query(city)
    provider = Outage()
    msg = ROUTE+"，第三天杭州"
    weather = await resolve_weather(calendar.build(request=None, user_message=msg), [msg], provider)
    assert provider.calls == ["杭州", "苏州"]
    assert [(d.day,d.city) for d in weather.days] == [(START+timedelta(days=1),"苏州")]
    assert weather.missing_dates == [START,START+timedelta(days=2)]


@pytest.mark.asyncio
async def test_background_due_once_restart_pause_restore_and_end(tmp_path):
    session, store = archived(tmp_path)
    original = store.path.read_bytes()
    now = [NOW]
    calls = []
    service = DepartureService(store, provider_for(calls), lambda: now[0])
    assert (await service.check(session.id)).status == "scheduled" and not calls
    await asyncio.gather(service.scan(), service.scan())
    first = await service.check(session.id)
    assert first.status == "ready" and len(calls) == 2
    assert first.revision.itinerary[0].morning == "西湖骑行"
    assert first.revision.itinerary[0].afternoon == "室内看展"
    assert "苏州博物馆" in first.revision.itinerary[1].morning
    assert len(first.revision.changes) == 3 and first.next_check == NOW + timedelta(hours=6)
    # 重启后不重查，也不会把交换过的顺序当成下一轮原稿。
    job = DepartureService(store, provider_for(calls), lambda: now[0])
    await job.scan()
    assert await job.check(session.id) == first and len(calls) == 2
    now[0] += timedelta(hours=6)
    await job.scan()
    assert len(calls) == 4 and (await job.check(session.id)).revision == first.revision
    paused = await job.check(session.id, "pause")
    assert not paused.enabled and not paused.revision.changes
    await job.scan()
    assert (await job.check(session.id, "run")).status == "paused"
    assert (await job.check(session.id, "resume")).status == "ready"
    now[0] = first.departure
    assert (await job.check(session.id, "run")).status == "ended"
    assert original == store.path.read_bytes()


@pytest.mark.asyncio
async def test_retry_and_permission_revocation(tmp_path):
    session, store = archived(tmp_path)
    calls = []
    job = DepartureService(store, provider_for(calls, fail=True), lambda: NOW)
    await job.scan()
    result = await job.check(session.id)
    assert result.status == "unavailable" and not result.revision.changes
    assert result.next_check == NOW + timedelta(hours=1)
    session.messages.append(ChatMessage(content="不要联网"))
    store.save(session)
    assert (await job.check(session.id, "resume")).status == "blocked"
    await job.scan()
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_fixed_and_manual_slots_cannot_move(tmp_path):
    session, store = archived(tmp_path)
    job = DepartureService(store, provider_for([]), lambda: NOW)
    session.slot_departures = {"1/afternoon":"14:00"}
    session.snapshots[-1].itinerary[1].morning = "已预约户外漫步"
    store.save(session)
    result = await job.check(session.id, "run")
    assert not result.revision.changes and len(result.revision.notices) == 2
    assert result.revision.itinerary == session.snapshots[-1].itinerary


@pytest.mark.asyncio
async def test_weather_improves_and_old_version_cannot_overwrite(tmp_path):
    session, store = archived(tmp_path)
    job = DepartureService(store, provider_for([]), lambda: NOW)
    first = await job.check(session.id, "run")
    assert first.revision.changes
    for day in first.weather.days:
        for slot in day.windows:
            slot.risks = []
    restored = replan(session, first.weather, [])
    assert not restored.changes and restored.itinerary == session.snapshots[-1].itinerary
    class Modified:
        async def query(self, city):
            session.updated_at += timedelta(seconds=1)
            store.save(session)
            return await provider_for([]).query(city)
    later = DepartureService(store, Modified(), lambda: NOW + timedelta(hours=6))
    assert await later.check(session.id, "run") is None
    assert (await later.check(session.id)).status == "scheduled"


def test_schedule_boundaries():
    assert next_check(NOW, NOW + timedelta(days=5)) == NOW + timedelta(days=2)
    assert next_check(NOW, NOW + timedelta(hours=4)) == NOW + timedelta(hours=2)
    assert next_check(NOW, NOW + timedelta(hours=2)) is None


def test_read_only_api_and_commands(tmp_path):
    session, store = archived(tmp_path)
    calls = []
    app = FastAPI()
    app.include_router(departure_router(DepartureService(store, provider_for(calls), lambda: NOW)))
    url = f"/api/plans/{session.id}/departure"
    with TestClient(app) as c:
        assert c.get(url).json()["status"] == "scheduled" and not calls
        assert c.get("/api/plans/not-found/departure").status_code == 404
        assert c.post(url, json={"action":"invalid"}).status_code == 422
        assert c.post(url, json={"action":"run"}).json()["revision"]["changes"]
        assert c.post(url, json={"action":"pause"}).json()["status"] == "paused"
        assert c.get(url).json()["status"] == "paused"


@pytest.mark.parametrize(("text","expected"),[
    ("明天出发，杭州两天、苏州一天", ["杭州","杭州","苏州"]),
    ("明天去杭州和苏州各一天", ["杭州","苏州"]),
    ("明天从上海去杭州，第二天去苏州，第三天南京", ["杭州","苏州","南京"]),
    ("明天出发，第一天杭州，第二天苏州，杭州看展、苏州逛园林", ["杭州","苏州"]),
])
def test_additional_preferences_and_city_stays(text,expected):
    dates=calendar.build(request=None,user_message=text).temporal_context.date_range
    count=(dates.end-dates.start).days+1
    assert daily_route([text],dates.start,count,"") == expected


@pytest.mark.asyncio
async def test_legacy_opt_in_and_manual_edits(tmp_path):
    # 旧版无天气的行程须显式启用。标记为已改过的时段不再被自动换走。
    session, store = archived(tmp_path)
    session.snapshots[-1].weather_context=None
    session.snapshots[-1].itinerary[0].revised_periods=["afternoon"]
    store.save(session)
    calls=[]
    job=DepartureService(store,provider_for(calls),lambda: NOW)
    await job.scan()
    assert not calls and (await job.check(session.id)).status=="paused"
    report=await job.check(session.id,"resume")
    assert report.status=="ready" and len(calls)==2
    assert report.revision.itinerary[0]==session.snapshots[-1].itinerary[0]


@pytest.mark.asyncio
async def test_far_future_does_not_fetch_or_persist(tmp_path):
    session,store=archived(tmp_path)
    calls=[]
    job=DepartureService(store,provider_for(calls),lambda: NOW-timedelta(days=5))
    await job.scan()
    result=await job.check(session.id)
    assert not calls and not job.files.directory.exists()
    assert result.next_check==result.departure-timedelta(hours=72)
