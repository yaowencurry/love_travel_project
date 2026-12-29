"""账本金额、归档恢复和分项预算隔离。"""
import pytest

from tests.test_offline_itinerary import trip
from travel_agent.agent_models import AgentSession
from travel_agent.plan_adjustments import Adjustment, apply_adjustment


def test_ledger_keeps_repeated_purchases_separate():
    """同用途可重复消费，清除一笔后另一笔以及原预算应保留。"""
    session = trip()
    session.cost_overrides["meal"] = 10
    for cents in (123, 125):
        expense = {"category":"meal","cents":cents,"label":" 午餐 "}
        apply_adjustment(session, Adjustment(version=session.updated_at, actual_expense=expense))
    restored = AgentSession.model_validate_json(session.model_dump_json())
    apply_adjustment(restored, Adjustment(version=restored.updated_at, remove_expense_index=0))
    assert [entry.model_dump() for entry in restored.actual_expenses] == [
        {"category":"meal","label":"午餐","cents":125,"spent_on":None}]
    assert restored.cost_overrides == {"meal":10}


def test_correct_expense_in_place():
    """更正沿用同一笔的位置，禁止用不存在的位置追加或在更正时删除另一笔。"""
    session = trip()
    item = {"category":"meal","label":"午饭","cents":200}
    apply_adjustment(session, Adjustment(version=session.updated_at, actual_expense=item))
    for fields in [{"replace_expense_index":0}, {"replace_expense_index":1,"actual_expense":item},
                   {"replace_expense_index":0,"remove_expense_index":0,"actual_expense":item}]:
        with pytest.raises(ValueError):
            apply_adjustment(session, Adjustment(version=session.updated_at, **fields))
        assert [entry.model_dump() for entry in session.actual_expenses] == [{**item,"spent_on":None}]
    apply_adjustment(session, Adjustment(version=session.updated_at, replace_expense_index=0,
                                         actual_expense={**item,"cents":321}))
    assert [entry.cents for entry in session.actual_expenses] == [321]


def test_expense_date_is_a_local_calendar_day():
    """闰日可回读，不接受不存在的日期或时间戳。"""
    from travel_agent.actual_expenses import ActualExpense
    fields = {"category":"meal","label":"晚饭","cents":2300}
    assert ActualExpense(**fields).spent_on is None
    assert ActualExpense(**fields, spent_on="2028-02-29").spent_on.isoformat() == "2028-02-29"
    for invalid in ("2027-02-29", "2026-00-01", 0, "0000000000"):
        with pytest.raises(ValueError):
            ActualExpense(**fields, spent_on=invalid)


def test_invalid_entries_do_not_change_session():
    """拒绝非法分值、用途为空、越界删除、组合改价及同请求先增后删。"""
    session = trip()
    original = session.model_dump()
    item = {"category":"meal","label":"午餐","cents":125}
    for fields in [
        {"actual_expense":{**item,"cents":True}}, {"actual_expense":{**item,"cents":1.1}},
        {"actual_expense":{**item,"label":"  "}}, {"actual_expense":{**item,"cents":0}},
        {"remove_expense_index":0}, {"actual_expense":item,"costs":{"meal":100}},
        {"actual_expense":item,"remove_expense_index":0},
    ]:
        with pytest.raises(ValueError):
            apply_adjustment(session, Adjustment(version=session.updated_at, **fields))
        assert session.model_dump() == original
