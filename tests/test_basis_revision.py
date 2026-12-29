"""按修改顺序验证全团限额、人数变更和模型工具输入。"""

from travel_agent.briefing.limits_update import revise
from travel_agent.models import TripRequest


def test_revised_limits():
    req = TripRequest(origin="上海", destination="杭州", days=2, travelers=3)
    history = ["总预算6000元", "改成4人出行，每人预算改为1100元"]
    updated = revise(req, history)
    assert updated.travelers == 4 and updated.budget_cny == 4400
    assert revise(req, history + ["人数改为3人"]).budget_cny == 3300
    assert revise(req, history + ["总预算改为3500元"]).budget_cny == 3500
    assert revise(req, ["酒店每晚900元"]).budget_cny == req.budget_cny


def test_same_sentence_previous_amount():
    from travel_agent.briefing import build_basis

    req = TripRequest(origin="上海", destination="杭州", days=2)
    message = "原总预算6000元，改成4人出行，每人预算改为1100元"
    assert revise(req, [message]).budget_cny == 4400
    basis = build_basis([message])
    assert not any("1500 元" in signal.detail for signal in basis.signals)
    assert revise(req, [message, "现在3人出行"]).budget_cny == 3300
