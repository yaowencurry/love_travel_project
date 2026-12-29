"""往返日期、总天数与城市停留时间的边界，覆盖模型输出及旧卡片重放。"""
import pytest

from travel_agent.agent_models import AgentEvent, AgentSession, ChatMessage, DecisionCard, DecisionItem, ModelDecision
from travel_agent.decision_policy import DecisionPolicy
from travel_agent.travel_context import TemporalContext
from travel_agent.models import TripRequest


def proposal(*items):
    return ModelDecision(stage="requirements_review", message="请补充信息", summary="行程安排",
                         decision_items=list(items))


def duration(title="一共玩几天？"):
    # 说明中的“景点”过去会把此题误判成路线多选，并与真正的路线题互相覆盖。
    return DecisionItem(title=title, summary="三天以上才值得安排远一些的景点。",
                        options=["2天", "3天", "4天"], selection_mode="multiple")


@pytest.mark.parametrize("title", ["一共玩几天？", "计划玩几天", "行程天数", "旅行时长", "出行几天", "共几天几晚"])
def test_calendar_covers_total_length_without_losing_route(title):
    route = DecisionItem(title="景点组合", options=["城墙", "碑林"])
    party = DecisionItem(title="几个人出行？")
    items = DecisionPolicy().decision_items_from_decision(proposal(duration(title), route, party))
    assert [i.title for i in items] == ["出行时间", "景点组合", "几个人出行？"]
    assert items[0].input_type == "date_range"
    assert items[1].selection_mode == "multiple"


def test_flexible_length_is_single_and_not_a_date():
    session = AgentSession(messages=[ChatMessage(role="user", content="日期还没定，先比较")])
    item, = DecisionPolicy().decision_items_from_decision(proposal(duration()), session)
    assert item.selection_mode == "single" and item.options == ["2天", "3天", "4天"]
    DecisionPolicy().record_user_decision(session, "本轮只确认「一共玩几天？」：3天")
    assert session.answered_decisions == {"trip_duration": "3天"}


def test_legacy_card_and_replay_keep_only_independent_questions():
    calendar = DecisionItem(title="出行时间", input_type="date_range")
    stay = DecisionItem(title="西安玩几天？")
    raw = dict(id="d1", stage="requirements_review", title="行程", summary="", recommended_action="",
               decision_items=[i.model_dump() for i in (duration(), calendar, stay)])
    card = DecisionCard.model_validate(raw)
    replay = AgentEvent(event="agent.decision_required", session_id="s", data=raw)
    assert [i.id for i in card.decision_items] == [calendar.id, stay.id]
    assert replay.data == card.model_dump(include=set(raw))
    assert len(raw["decision_items"]) == 3


def test_known_range_beats_model_default_but_forecast_does_not():
    policy = DecisionPolicy()
    decision = proposal(duration(), DecisionItem(title="请假几天？"))
    dates = {"start": "2026-12-28", "end": "2027-01-06"}
    context = TemporalContext(current_time="2026-12-24T10:00:00+08:00", timezone="Asia/Shanghai",
                              explanation="已选日期", date_range=dates)
    decision.extracted_request = TripRequest(origin="杭州", destination="西安", days=3)
    forecast = context.model_copy(update={"forecast_range": context.date_range, "date_range": None})
    policy.attach_payload_context(decision, {"temporal_context": forecast.model_dump(mode="json")})
    assert decision.extracted_request.days == 3
    assert policy.decision_items_from_decision(decision)[0].input_type == "date_range"
    decision.temporal_context = None
    policy.attach_payload_context(decision, {"temporal_context": context.model_dump(mode="json")})
    assert decision.extracted_request.days == 10
    assert [i.title for i in policy.decision_items_from_decision(decision)] == ["请假几天？"]
    decision.temporal_context = None
    session = AgentSession(answered_decisions={"travel_date": "2026-12-28 上午 - 2027-01-06 下午"})
    assert [i.title for i in policy.decision_items_from_decision(decision, session)] == ["请假几天？"]

def test_older_decision_event_does_not_block_archive_loading():
    """缺少题名的旧格式不做猜测性迁移。"""
    data = {"decision_items": [{"legacy": "unknown"}]}
    assert AgentEvent(event="agent.decision_required", session_id="s", data=data).data == data
