"""用户明确暂缓具体日期时，比较建议不需要填写完整行程。"""
import pytest

from travel_agent.agent_models import AgentSession, ChatMessage, DecisionItem, ModelDecision
from travel_agent.date_preferences import defers_dates
from travel_agent.decision_policy import DecisionPolicy


@pytest.mark.parametrize("text", ["我日期还没确定，先比较高铁和自驾", "先不选具体日期", "出行时间待定", "哪天还没想好"])
def test_advice_avoids_synthetic_questions(text):
    """直接回复里修改金额不应引入预算偏好、餐饮和日期三个额外问题。"""
    session = AgentSession(messages=[ChatMessage(role="user", content=text)])
    decision = ModelDecision(stage="requirements_review", message="我建议高铁", summary="两人预算含餐饮",
                             recommended_action="选高铁往返，并按工作日先做预算",
                             decision_items=[DecisionItem(title="交通方式", recommended_option="高铁", options=["高铁", "自驾"])])
    assert [i.title for i in DecisionPolicy().decision_items_from_decision(decision, session)] == ["交通方式"]


def test_flexible_answer_does_not_confirm_dates():
    session = AgentSession(messages=[ChatMessage(role="user", content="日期暂时不确定")])
    decision = ModelDecision(stage="requirements_review", message="以后可以再定", summary="时间待定",
                             decision_items=[DecisionItem(title="出行时间", input_type="date_range", recommended_option="选日期")])
    policy = DecisionPolicy()
    item, = policy.decision_items_from_decision(decision, session)
    assert item.input_type == "text" and "暂不确定" in item.options
    policy.record_user_decision(session, "确认当前卡片全部问题：\n- 出行时段偏好：暂不确定")
    assert "travel_date" not in session.answered_decisions
    session.messages.append(ChatMessage(role="user", content="下周六两天"))
    assert not defers_dates(session)
