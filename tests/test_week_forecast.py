"""整周查询用固定的本地时钟和合成预报，不依赖网络或模型。"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest

from travel_agent.agent_models import AgentSession, ChatMessage
from travel_agent.briefing import api
from travel_agent.context_builder import AgentContextBuilder
from travel_agent.models import TripRequest
from travel_agent.replan_constraints import resolve_constraints
from travel_agent.travel_context import TravelContextProvider
from travel_agent.weather_provider import OpenMeteo


THURSDAY = datetime(2026, 12, 24, 17, 46, tzinfo=ZoneInfo("Asia/Shanghai"))
QUESTION = "下周准备去西安玩，天气怎么样呀"
CALENDAR = TravelContextProvider(now_provider=lambda: THURSDAY)


@pytest.mark.parametrize("text", [QUESTION, "西安下周天气", "下星期天气如何", "下个礼拜去西安三天", "下周一整周"])
@pytest.mark.parametrize("weekday", [0, 3, 6])
def test_week_is_a_forecast_window_not_seven_trip_days(text, weekday):
    # 周日提问也只前进到次日，跨年按自然周计算。
    now = THURSDAY + timedelta(days=weekday - THURSDAY.weekday())
    ctx = CALENDAR.resolve_temporal_context(user_message=text, now=now, default_days=3)
    assert ctx.date_range is None
    assert str(ctx.forecast_range.start) == "2026-12-28"
    assert str(ctx.forecast_range.end) == "2027-01-03"


@pytest.mark.parametrize(("text", "start", "end"), [
    ("下周一去西安玩三天", "2026-12-28", "2026-12-30"),
    ("下个星期五", "2027-01-01", "2027-01-01"),
    ("下周天去西安", "2027-01-03", "2027-01-03"),
    ("下周末天气", "2027-01-02", "2027-01-03"),
    ("下周六到周日", "2027-01-02", "2027-01-03"),
    ("下周，12月30日去西安", "2026-12-30", "2026-12-30"),
])
def test_specific_dates_win(text, start, end):
    ctx = CALENDAR.resolve_temporal_context(user_message=text)
    assert ctx.forecast_range is None
    assert (str(ctx.date_range.start), str(ctx.date_range.end)) == (start, end)


def test_new_window_replaces_older_date_but_never_changes_duration():
    request = TripRequest(origin="上海", destination="西安", days=3)
    older = ChatMessage(role="user", content="明天去西安", created_at=THURSDAY)
    session = AgentSession(messages=[older, ChatMessage(role="assistant", content="已查明天")])
    request, env = resolve_constraints(CALENDAR, session, request, [older.content, QUESTION], QUESTION)
    assert request.days == 3 and env.temporal_context.date_range is None
    # 跨周追问仍按第一次说“下周”的时间查。之后指定具体日期时改查该日。
    session.messages.extend([ChatMessage(role="user", content=QUESTION, created_at=THURSDAY),
                             ChatMessage(role="assistant", content="已查下周")])
    later = TravelContextProvider(now_provider=lambda: THURSDAY + timedelta(days=5))
    for text, start, end in [("要带伞吗", "2026-12-28", "2027-01-03"),
                             ("改成12月31日去三天", "2026-12-31", "2027-01-02")]:
        updated, env = resolve_constraints(later, session, request, [older.content, QUESTION, text], text)
        assert updated.days == 3
        assert str(env.weather_context.date_range.start) == start
        assert str(env.weather_context.date_range.end) == end


@pytest.mark.asyncio
async def test_weather_in_preview_model_and_event(monkeypatch):
    """同一个西安查询只需要取一次小时数据，模型与页面均能看到七个逐日结果。"""
    calls = []

    def respond(request):
        calls.append(request)
        times = [(THURSDAY + timedelta(days=i)).strftime("%Y-%m-%dT10:00") for i in range(4, 11)]
        return httpx.Response(200, json={"timezone": "Asia/Shanghai", "hourly": {
            "time": times, "temperature_2m": list(range(7)), "precipitation_probability": [10]*7,
            "precipitation": [0]*7, "weather_code": [1]*7, "wind_speed_10m": [8]*7,
        }})

    provider = OpenMeteo(httpx.MockTransport(respond))
    monkeypatch.setattr(api, "TravelContextProvider", lambda: CALENDAR)
    monkeypatch.setattr(api, "weather_tool", provider)
    blocked = await api.preview(api.DraftInput(text=QUESTION + "，不要联网", include_weather=True))
    assert not calls and not blocked.weather.days
    preview = await api.preview(api.DraftInput(text=QUESTION, include_weather=True))
    builder = AgentContextBuilder(travel_context_provider=CALENDAR)
    builder.weather_provider = provider
    ctx = await builder.build(session=AgentSession(), stage="requirements_review", user_message=QUESTION,
                              pending_decision=None, next_stage=None)
    event = next(e for e in ctx.events if e.data.get("tool") == "weather_check")
    weather = ctx.payload["weather_context"]
    assert len(calls) == 1 and event.data["status"] == "completed"
    assert event.data["weather_context"] == weather == preview.weather.model_dump(mode="json")
    assert weather["destination"] == "西安" and len(weather["days"]) == 7
    assert ctx.payload["temporal_context"]["date_range"] is None
    assert ctx.payload["temporal_context"]["forecast_range"] == weather["date_range"]


def test_advice_does_not_require_trip_dates_after_a_verified_forecast():
    """原样保留事实与必要决策，单独的行程邀约才可删。"""
    from travel_agent.consultation import finish_week_advice
    body = "下周西安 7 天以晴天为主。\n\n上午较冷，下午适合户外。"
    invitation = body + "\n\n你们打算这两天中的哪几天去、玩几天？确定后我再安排。"
    assert finish_week_advice(QUESTION, invitation, True) == body
    assert finish_week_advice(QUESTION, invitation, False) == invitation
    assert finish_week_advice(QUESTION+"帮我规划", invitation, True) == invitation
    comparison = body+"\n\n哪天最暖？1 月 3 日约 10℃。"
    assert finish_week_advice(QUESTION, comparison, True) == comparison
