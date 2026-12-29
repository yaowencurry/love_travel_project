"""天气查询、缓存、隐私与日程复核。输入为合成预报，不依赖公网或真实模型。"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest

from travel_agent.agent_loop import AgentLoopRefiner
from travel_agent.agent_models import AgentSession, AgentSnapshot, ChatMessage, ModelDecision
from travel_agent.domain import DestinationContext
from travel_agent.context_builder import AgentContextBuilder
from travel_agent.decision_policy import DecisionPolicy
from travel_agent.models import DayPlan, TripRequest
from travel_agent.travel_context import TravelContextProvider
from travel_agent.weather import destination, permitted, resolve_weather
from travel_agent.weather_provider import OpenMeteo

NOW = datetime(2026, 12, 23, 19, tzinfo=ZoneInfo("Asia/Shanghai"))
calendar = TravelContextProvider(now_provider=lambda: NOW)


def provider_for(calls, *, fail=False, clipped=False):
    """第一天上午干燥，下午高温且有雨。第二天低温和大风。"""
    def respond(request):
        calls.append(request)
        if fail:
            raise httpx.ReadTimeout("模拟断流")
        if request.url.host.startswith("geocoding"):
            return httpx.Response(200, json={"results":[{"name":"绍兴","latitude":30,"longitude":120.6,"feature_code":"PPLA"}]})
        data = {
            "time":["2026-12-24T09:00","2026-12-24T13:00","2026-12-24T15:00","2026-12-25T09:00"],
            "temperature_2m":[19,35,30,-2], "precipitation_probability":[12,60,90,None],
            "precipitation":[0,0,2,0], "weather_code":[1,3,61,1], "wind_speed_10m":[9,18,8,41],
        }
        if clipped:
            data["time"].pop()
        return httpx.Response(200,json={"timezone":"Asia/Shanghai","hourly":data})
    return OpenMeteo(httpx.MockTransport(respond))


async def lookup(provider, msg):
    env = calendar.build(user_message=msg,request=None)
    return await resolve_weather(env,[msg],provider)


@pytest.mark.parametrize(("text","day","end"),[
    ("2026-12-24去杭州2天",24,25),("12月24日到25日去杭州",24,25),
    ("2026/12/24至2026/12/25",24,25),("明天去杭州",24,24),
    ("今天到杭州",23,23),("后天去杭州",25,25),
])
def test_dates(text,day,end):
    dates=calendar.build(user_message=text,request=None).temporal_context.date_range
    assert (dates.start.day,dates.end.day)==(day,end)


@pytest.mark.parametrize("text",["预算 120.50 元，2-3 人", "2026-02-30去杭州", "周末去杭州", "两人3天"])
def test_missing_dates(text):
    assert not calendar.build(user_message=text,request=None).temporal_context.date_range


@pytest.mark.asyncio
async def test_timed_advice_partial_and_no_invented_forecast():
    calls=[]
    w=await lookup(provider_for(calls),"明天去杭州玩三天")
    assert w.source=="open_meteo" and w.temperature_low_c==-2 and w.temperature_high_c==35
    assert "上午" in w.days[0].advice and "下午降雨" in w.days[0].advice
    assert w.days[0].windows[1].rain_percent==90 and "高温" in w.days[0].windows[1].risks
    assert w.days[1].windows[0].rain_percent is None
    assert set(w.days[1].windows[0].risks)=={"大风","低温"}
    assert w.missing_dates==[NOW.date()+timedelta(days=3)]


@pytest.mark.asyncio
async def test_cached_hours_not_cached_decisions():
    calls=[]
    provider=provider_for(calls)
    first=await lookup(provider,"明天从上海去杭州")
    strict=await lookup(provider,"明天去杭州，超过10%改室内")
    assert "可能降水" not in first.days[0].windows[0].risks
    assert "可能降水" in strict.days[0].windows[0].risks
    assert len(calls)==1 and "上海" not in str(calls[0].url)
    await lookup(provider,"明天改去三亚")
    assert len(calls)==2 and calls[-1].url.params["latitude"]=="18.25"


@pytest.mark.asyncio
async def test_geo_sends_only_place():
    calls=[]
    w=await lookup(provider_for(calls),"明天去绍兴玩，预算三千，联系人不提供")
    assert w.destination=="绍兴" and len(calls)==2
    assert calls[0].url.params["name"]=="绍兴"
    assert "name" not in calls[-1].url.params


@pytest.mark.asyncio
@pytest.mark.parametrize("text",["明天去杭州，不要联网","明天去哈尔滨，别查天气","去杭州","明天从上海出发","2027-06-20去杭州"])
async def test_no_call_if_forbidden_unknown_or_outside_window(text):
    calls=[]
    w=await lookup(provider_for(calls),text)
    assert not calls and not w.days and w.temperature_low_c is None


@pytest.mark.asyncio
@pytest.mark.parametrize("mode",["fail","clipped"])
async def test_no_seasonal_numbers_on_outage(mode):
    w=await lookup(provider_for([],**{mode:True}), "明天去哈尔滨")
    assert w.source=="unavailable" and w.temperature_high_c is None and "暂时查不到" in w.summary


def test_permissions_and_place():
    assert not permitted(["不联网","确认继续"])
    assert permitted(["不联网","请联网查天气"])
    assert not permitted(["请联网查天气","不要查天气"])
    # 用户限定来源时禁止查询，单独限制攻略和票价不应阻止天气工具。
    assert not permitted(["仅使用我提供的资料","确认继续"])
    assert not permitted(["不要查询当地天气"])
    assert permitted(["不要查攻略，不查票价"])
    assert destination(["从杭州去安吉"],"目的地")=="安吉"
    assert destination(["改成三亚"],"哈尔滨")=="三亚"
    assert destination(["出发城市：杭州"],"目的地")==""
    assert destination(["确认继续"],"安吉 Hello Kitty 乐园")=="安吉"


@pytest.mark.asyncio
async def test_automatic_tool_and_weather_review():
    # 日期来自上次发言，当前仅确认。模型收到的原始依据必须和工具事件一致。
    session=AgentSession(messages=[ChatMessage(content="明天去杭州，不查攻略",created_at=NOW)],
                         trip_request=TripRequest(origin="上海",destination="杭州",days=1))
    builder=AgentContextBuilder(travel_context_provider=calendar)
    builder.weather_provider=provider_for([])
    ctx=await builder.build(session=session,stage="plan_draft",user_message="确认继续",
                            pending_decision=None,next_stage=None)
    data=ctx.payload["weather_context"]
    event=next(e for e in ctx.events if e.data.get("tool")=="weather_check")
    assert data==event.data["weather_context"] and data["source"]=="open_meteo"
    plan=DayPlan(day=1,title="去杭州",morning="博物馆",afternoon="西湖骑行",evening="晚餐")
    decision=ModelDecision(stage="plan_draft",message="草案",summary="杭州",itinerary=[plan])
    loop=AgentLoopRefiner()
    assert any("下午" in issue.explanation for issue in loop.review_issues("plan_draft",ctx.payload,decision))
    plan.morning,plan.afternoon=plan.afternoon,plan.morning
    assert not loop.review_issues("plan_draft",ctx.payload,decision)
    DecisionPolicy().attach_payload_context(decision,ctx.payload)
    decision.weather_context.summary="模型编造"
    DecisionPolicy().attach_payload_context(decision,ctx.payload)
    assert decision.weather_context.summary==data["summary"]


@pytest.mark.asyncio
async def test_weather_uses_resolved_city_for_district(monkeypatch):
    """规划上下文已识别西湖所在城市时，天气工具应拿到杭州，不能退回片区名。"""
    session = AgentSession(messages=[ChatMessage(content="明天出发，不查攻略", created_at=NOW)],
                           trip_request=TripRequest(origin="上海", destination="杭州（西湖湖滨片区）", days=1))
    builder = AgentContextBuilder(travel_context_provider=calendar)
    builder.weather_provider = provider_for([])
    # 对应线上旧会话，城市来自上一轮快照，当前这轮只回复继续。
    context = DestinationContext(poi_name="西湖湖滨片区", city="杭州", origin="上海", trip_type="周末",
                                 transport_suggestion="高铁", confidence=0.9, constraint_completeness="完整")
    session.snapshots.append(AgentSnapshot(stage="plan_draft", summary="西湖", destination_context=context))
    seen = []

    async def observe(env, *args, **kwargs):
        seen.append(env.weather_context.destination)
        return await resolve_weather(env, *args, **kwargs)

    monkeypatch.setattr("travel_agent.context_builder.resolve_weather", observe)
    ctx = await builder.build(session=session, stage="plan_draft", user_message="确认继续",
                              pending_decision=None, next_stage=None)
    assert seen == ["杭州"]
    assert ctx.payload["weather_context"]["source"] == "open_meteo"
