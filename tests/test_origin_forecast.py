"""首轮位置提示、事实题与历史预报的回归。测试不需要联网或系统定位权限。"""
import pytest
from pydantic import ValidationError

from travel_agent.agent_models import AgentEvent, AgentSession, ChatMessage, CreateSessionRequest, DecisionItem, ModelDecision
from travel_agent.decision_policy import DecisionPolicy
from travel_agent.prompts import SYSTEM_PROMPT
from travel_agent.travel_context import WeatherContext


def test_forecast_copy_does_not_rewrite_user_or_lose_source():
    old = "根据 Open-Meteo 的预报，西安上午 -6℃，建议参观展馆（来源：Open-Meteo）。"
    assert ChatMessage(content=old).content == old
    expected = "根据天气预报，西安上午 -6℃，建议参观展馆。"
    assert ChatMessage(role="assistant", content=old).content == expected
    decision = ModelDecision(stage="requirements_review", message=old, summary=old)
    assert decision.message == decision.summary == expected
    weather = WeatherContext(destination="西安", source="open_meteo", summary="西安 · Open-Meteo 预报覆盖 7 天",
                             rain_risk="low", comfort_level="cold", family_advice="注意保暖")
    assert weather.summary == "西安 · 天气预报覆盖 7 天"
    assert weather.source == "open_meteo"
    assert "Open-Meteo" not in SYSTEM_PROMPT


@pytest.mark.parametrize("title", ["从哪座城市出发", "从哪里出发", "出发地", "出发城市"])
def test_city_is_a_fact_and_does_not_cancel_date_question(title):
    item = DecisionItem(title=title, recommended_option="北京", options=["北京", "上海", "成都"])
    assert not item.options and not item.recommended_option
    date = DecisionItem(title="出发时间", input_type="date_range")
    policy = DecisionPolicy()
    assert policy.decision_key(title) == "origin"
    session = AgentSession(origin_hint="杭州")
    assert policy._filter_answered_decision_items([item, date], session) == [date]
    assert policy._filter_answered_decision_items([item], AgentSession()) == [item]
    assert not DecisionItem(title="孩子年龄", recommended_option="6 岁").recommended_option


def test_city_only_and_later_correction():
    with pytest.raises(ValidationError):
        CreateSessionRequest(message="去西安", origin_hint="30.25,120.15")
    session = AgentSession(origin_hint="杭州")
    decision = ModelDecision(stage="requirements_review", message="去西安", summary="西安七日",
        extracted_request=dict(origin="待确认", destination="西安", days=7, travelers=3, budget_cny=100000))
    policy = DecisionPolicy()
    assert policy.normalize_decision_request(session, decision).origin == "杭州"
    decision.extracted_request.origin = "宁波"
    assert policy.normalize_decision_request(session, decision).origin == "宁波"

def test_old_weather_event_keeps_data_but_does_not_repeat_the_supplier():
    raw = {"tool": "weather_check", "output_summary": "西安 · Open-Meteo 预报覆盖 7 天",
           "weather_context": {"source": "open_meteo", "summary": "Open-Meteo 预报覆盖 7 天"}}
    event = AgentEvent(event="agent.tool", session_id="synthetic", data=raw)
    assert event.data["weather_context"]["source"] == "open_meteo"
    assert event.data["weather_context"]["summary"] == "天气预报覆盖 7 天"
    assert event.data["output_summary"] == "西安 · 天气预报覆盖 7 天"
    assert "Open-Meteo" in raw["weather_context"]["summary"]
