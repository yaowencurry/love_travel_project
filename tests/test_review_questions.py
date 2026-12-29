"""区分对模型的纠错指令和对旅行者的提问，覆盖归档、重连及有多个冲突的情况。"""
import pytest

from travel_agent import review_questions as review
from travel_agent.agent_loop import AgentLoopRefiner, PlanningPaused
from travel_agent.agent_models import AgentEvent, AgentSession, DecisionCard, ModelDecision
from travel_agent.models import DayPlan


@pytest.mark.asyncio
async def test_weather_question_explains_activity_without_leaking_instructions():
    """相同冲突连续出现三次。只把实际活动和预报交给用户，不发布未经通过的日程。"""
    date = "2027-01-01"
    weather = dict(destination="杭州", source="open_meteo", date_range=dict(start=date, end=date),
                   summary="低温", rain_risk="低", comfort_level="冷", family_advice="注意保暖",
                   days=[dict(day=date, advice="穿外套", windows=[
                       dict(period="下午", condition="晴", low=0, high=3, risks=["低温"])])])
    plan = DayPlan(day=1, title="杭州", morning="逛展", afternoon="西湖骑行", evening="返程")
    decision = ModelDecision(stage="plan_draft", message="杭州一日游", summary="杭州", itinerary=[plan])
    instructions, progress = [], []

    async def repeat(payload):
        instructions.append(payload["agent_loop"]["instruction"])
        return decision

    with pytest.raises(PlanningPaused) as paused:
        await AgentLoopRefiner().refine(
            session=AgentSession(), stage="plan_draft", payload={"weather_context": weather}, decision=decision,
            decide=repeat, emit_thinking=lambda _, **data: progress.extend(data["evidence"]),
            emit_block=lambda _, block: progress.append(block.summary))
    card = paused.value.card("plan_draft")
    item = card.decision_items[0]
    assert len(instructions) == 2 and all("请移开户外活动" in text for text in instructions)
    assert progress and all("请移开" not in text for text in progress)
    assert "请移开" not in card.model_dump_json() and item.title.endswith("？")
    assert all(word in item.summary for word in ("第1天下午", "气温偏低", "西湖骑行", "已有预约"))
    assert item.options == ["换成室内活动", "把户外活动改到天气合适的时段", "保留原安排，另备室内方案"]
    assert "博物馆" in item.placeholder and card.options == item.options


def test_legacy_weather_retry_is_identical_after_sse_replay():
    """旧记录没有实际活动名称，不能自行补写；恢复和重放必须指向同一道题。"""
    reason = "第1天下午预报有低温，请移开户外活动或在该时段写明室内备选，保留固定预约"
    retry = "按原要求重新规划"
    old = dict(id="card", stage="plan_draft", title="方案还需要核对", summary=reason,
               recommended_action=retry, options=[retry], decision_items=[
                   dict(id="q", title="重新规划", summary=reason, recommended_option=retry, options=[retry])])
    card = DecisionCard.model_validate(old)
    replay = AgentEvent(event="agent.decision_required", session_id="s", data=old)
    assert replay.data == card.model_dump(mode="json")
    assert card.id == "card" and card.decision_items[0].id == "q"
    assert "气温偏低" in card.summary and "骑行" not in card.summary
    assert DecisionCard.model_validate_json(card.model_dump_json()) == card
    assert old["summary"] == reason


@pytest.mark.parametrize("issue", [review.MEAL, review.COST, review.QUOTE, review.TOOLS, review.EMPTY_DAY,
                                    review.PHOTO, review.DUPLICATE, review.RESUME, review.INCOMPLETE])
def test_repair_has_specific_action_and_no_internal_language(issue):
    """单项问题要给出对应的可执行选择，重放之前的同一问题也得到相同文案。"""
    card = PlanningPaused([issue]).card("plan_draft")
    assert card.title.endswith("？") and issue.explanation in card.summary
    assert card.options[0] == issue.action and issue.instruction != card.summary
    assert PlanningPaused(issue.instruction).card("plan_draft").summary == card.summary


def test_date_and_budget_conflicts_still_use_editable_fields():
    """原值是待核对的事实，不能标成推荐或强制覆盖用户的新答案。"""
    card = PlanningPaused([review.DAYS, review.BUDGET], expected_days=2, expected_budget=1800).card("plan_draft")
    assert [item.title for item in card.decision_items] == ["行程天数", "总预算"]
    assert all(not item.recommended_option and item.options[0] in item.summary for item in card.decision_items)

def test_weather_choice_respects_all_periods():
    """同时出现低温和雷暴时，不建议保留户外活动。旧记录缺活动名也保留时段。"""
    card = PlanningPaused([review.outdoor_issue("第1天上午", ["低温"]),
                           review.outdoor_issue("第2天下午", ["雷暴"])]).card("plan_draft")
    assert all(label in card.summary for label in ("第1天上午", "第2天下午", "雷暴"))
    assert card.options == ["换成室内活动", "把户外活动改到天气合适的时段"]
