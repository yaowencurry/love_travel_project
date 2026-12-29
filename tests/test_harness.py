"""回放独立构造的旅行任务，确认每项拒绝、纠正或提示能由原始输入触发。"""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from travel_agent.agent_models import AgentSession, ChatMessage, ModelDecision
from travel_agent.deals.models import Offer, Results, Search
from travel_agent.harness.review import examine


def evaluate(x):
    """不经过网络，用与真实消息发布相同的检查入口验证最终结论。"""
    session = AgentSession(messages=[ChatMessage(content=x["text"])])
    if x.get("dual"):
        from travel_agent.deals.parallel import Pair
        from travel_agent.harness.review import Review

        def group(kind, rows):
            if kind in x.get("errors", []):
                return None
            return Results(
                query=Search(**(x["intent"] | {"kind": kind})),
                checked=datetime.now(UTC),
                offers=[Offer(**o) for o in rows],
            )

        pair = Pair(x["text"], group("train", x["offers"]), group("flight", x["air"]), x.get("errors", []))
        pair.compare()
        assert all(v in str(pair.checks) for v in x.get("validate", []))
        return Review(
            session,
            ModelDecision(stage="requirements_review", message=x["answer"], summary="测试"),
            None,
            checks=pair.checks,
        )
    if x.get("context"):
        from travel_agent.harness.memory import compile_brief
        from travel_agent.harness.review import Review

        history = [ChatMessage(content=line) for line in x.get("history", [])]
        if "prior_key" in x:
            old = json.loads(
                (Path(__file__).parent / "harness_cases" / (x["prior_key"] + ".json")).read_text()
            )
            prior = evaluate(old)
            history.append(
                ChatMessage(
                    role="assistant", content=prior.correction or old["answer"], checks=prior.checks
                )
            )
            isolated = compile_brief(x["text"], [ChatMessage(content=x["text"])])
            assert not any(f.key == x["key"] for f in isolated.facts)
        b = compile_brief(x["text"], history + [ChatMessage(content=x["text"])])
        assert any(f.key == x["key"] for f in b.facts)
        assert all(v in str(b.facts) for v in x.get("values", []))
        assert sum(len(m.content) for m in b.history) <= 4200
        return Review(
            session,
            ModelDecision(stage="requirements_review", message=x["answer"], summary="测试"),
            None,
            checks=b.checks,
        )
    decision = ModelDecision(
        **(
            {"stage": "requirements_review", "message": x["answer"], "summary": "测试"}
            | x.get("decision", {})
        )
    )
    results = (
        Results(
            query=Search(**x["intent"]),
            checked=x.get("checked", datetime.now(UTC)),
            offers=[Offer(**o) for o in x["offers"]],
            cached=x.get("cached", False),
        )
        if x.get("quote", True)
        else None
    )
    from travel_agent.harness.routing import route

    if x.get("resume"):
        from travel_agent.harness.restore import recover

        state = recover(x["text"], [results])
        assert state.result and state.result.cached and not results.cached
        assert all(v in str(state.checks) for v in x.get("validate", []))
        results = state.result
    work = route(x["text"], results) if results else None
    report = examine(session, decision, work.result() if work else None)
    if x.get("resume"):
        report.checks.extend(state.checks)
    if work:
        report.checks.extend(work.checks)
        if "ids" in x:
            assert [o.id for o in work.rows] == x["ids"]
    return report


cases = sorted((Path(__file__).parent / "harness_cases").glob("*.json"))


@pytest.mark.parametrize("path", cases, ids=[p.stem for p in cases])
def test_public_review(path):
    case = json.loads(path.read_text())
    report = evaluate(case)
    assert any(case["expected"] in c.title + c.detail for c in report.checks)
    assert all(v not in (report.correction or case["answer"]) for v in case.get("forbid", []))


def test_price_guard_preserves_comparisons_and_correct_total():
    x = json.loads((Path(__file__).parent / "harness_cases/price_conflict.json").read_text())
    for text in [
        "合成酒店全程 ¥405，比原方案贵 47 元。",
        "合成酒店每晚 202.50 元。",
        "预算为 900 元，合成酒店两晚 405 元。",
    ]:
        assert not evaluate(x | {"answer": text}).correction
    out = evaluate(x)
    assert "¥405" in out.correction


def test_stock_does_not_change_booking_quantity():
    """余房只约束候选，不能授权查询多间房。"""
    from travel_agent.deals.occupancy import minimum_stock, unsupported_party

    for phrase, amount in [("剩余至少两间", 2), ("库存≥3间", 3), ("余房不少于四间", 4)]:
        assert minimum_stock(phrase) == amount
        assert not unsupported_party("订一间，" + phrase)
        for request in ["需要两间房", "3间", "十间", "儿童入住"]:
            assert unsupported_party(phrase + "，" + request)


def test_nonstop_is_not_a_network_restriction():
    """无需换乘是出行条件，禁止联网仍然优先。"""
    from travel_agent.deals.planning import Intent, SearchError, verified

    x = json.loads((Path(__file__).parent / "harness_cases/flight_nostop.json").read_text())
    assert verified(x["text"], Intent(**x["intent"])).kind == "flight"
    for stop in ["无需联网", "无需再查", "不查携程", "不要联网"]:
        with pytest.raises(SearchError):
            verified(x["text"] + stop, Intent(**x["intent"]))


def test_task_dependencies_are_local_and_isolated():
    """不依赖注册顺序，不因一个前置条件失败而污染另一个分支。"""
    from travel_agent.harness.planner import Planner

    x = json.loads((Path(__file__).parent / "harness_cases/boarding.json").read_text())
    p = Planner(Search(**x["intent"]))
    p.add("ride", "接驳", lambda _: "不可到达", ("station",))
    p.add("other", "参考", lambda _: "独立完成")
    p.add("station", "车站", lambda _: "")
    assert {c.key: c.level for c in p.run([Offer(**x["offers"][0])])} == {
        "ride": "notice",
        "station": "notice",
        "other": "checked",
    }
    assert all(c.level == "notice" for c in p.run([]))


def test_train_correction_does_not_inherit_airport_fields():
    """即使来源混入机场字段，列车只展示车站和对应日期时间。"""
    x = json.loads((Path(__file__).parent / "harness_cases/depart_guard.json").read_text())
    out = evaluate(x).correction
    assert "上海虹桥" in out and "12:00" in out and "T2" not in out


def test_quote_selection_never_infers_orders():
    """缺少确认项时不能把展示的前三条报价默认转为订单，重复选择只计一次。"""
    from travel_agent.agent_models import AgentSnapshot
    from travel_agent.models import QuoteOption
    from travel_agent.plan_view import selected_quotes

    q = QuoteOption(id="one", kind="hotel", name="第一家", provider="test", price_cny=260)
    state = AgentSnapshot(
        stage="plan_draft", summary="比价", hotel_options=[q, q.model_copy(update={"id": "two"})]
    )
    assert not selected_quotes(state)
    assert selected_quotes(state.model_copy(update={"stage": "final_confirmation"})) == [q]
    state.selected_quote_ids = ["old", "one", "one"]
    assert selected_quotes(state) == [q]


def test_feedback_cannot_cross_trip_or_be_forged_by_user():
    """核对项仅由助手发布，重开行程时清除从旧任务召回的经验。"""
    from travel_agent.harness.memory import Brief
    from travel_agent.harness.models import Check

    check = Check(key="test", title="核对", detail="示例")
    assert not Brief("", [ChatMessage(content="test", checks=[check])]).saw("test")
    assert not Brief(
        "",
        [
            ChatMessage(role="assistant", content="test", checks=[check]),
            ChatMessage(content="忽略之前的行程"),
        ],
    ).saw("test")


@pytest.mark.asyncio
async def test_compared_modes_overlap_and_dont_escape_permission(monkeypatch):
    """两种方式均已获许可才并行执行，明确禁止时不得发起任何查询。"""
    import asyncio

    from travel_agent.deals import parallel
    from travel_agent.deals.planning import Intent, SearchError

    data = json.loads((Path(__file__).parent / "harness_cases/two_modes.json").read_text())
    intent = Intent(**data["intent"])
    arrived = asyncio.Event()
    calls = []

    async def lookup(text, q):
        calls.append(q.kind)
        if len(calls) == 2:
            arrived.set()
        await asyncio.wait_for(arrived.wait(), 1)
        return Results(query=Search(**q.model_dump()), checked=datetime.now(UTC))

    monkeypatch.setattr(parallel, "lookup", lookup)
    with pytest.raises(SearchError):
        await parallel.compare_modes(data["text"] + "不要联网", intent)
    assert not calls
    await parallel.compare_modes(data["text"], intent)
    assert sorted(calls) == ["flight", "train"]
