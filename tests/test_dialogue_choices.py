"""真实人数题提及景点时仍应和可组合的路线题分别呈现。"""
from travel_agent.agent_models import DecisionItem
from travel_agent.decision_policy import DecisionPolicy


def test_party_size_and_places_are_independent():
    party = DecisionItem(title="同行人数", summary="人数会影响景点儿童票与酒店房型",
                         recommended_option="2大1小", options=["1大1小", "2大1小"], selection_mode="multiple")
    route = DecisionItem(title="景点组合", recommended_option="西湖", options=["西湖", "运河"])
    policy = DecisionPolicy()
    result = policy._mark_multiple_choice_items(policy._deduplicate_decision_items([party, route]))
    assert [(item.title, item.selection_mode) for item in result] == [("同行人数", "single"), ("景点组合", "multiple")]


def test_old_party_size_is_corrected_on_read():
    raw = {"title":"出行人数", "selection_mode":"multiple", "recommended_option":"两人"}
    assert DecisionItem.model_validate(raw).selection_mode == "single"
    assert raw["selection_mode"] == "multiple"


def test_extra_preference_is_not_a_final_confirmation():
    """选择草案版本属于规划意见，不能据此完成行程。"""
    message = "确认当前卡片全部问题：\n- 最终确认：确认\n- 方案偏好：轻松版"
    assert not DecisionPolicy.looks_like_final_confirmation(message)
    assert DecisionPolicy.parse_decision_message(message)[-1] == ("方案偏好", "轻松版")
