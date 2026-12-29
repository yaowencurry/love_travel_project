"""用合成的三人两日自驾场景验证需求解析、纠错、隐私和原子提交。"""
import json
import logging
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from travel_agent.agent_models import AgentSession, ChatMessage, DecisionCard, DecisionItem
from travel_agent.budget_intent import BudgetLimit, BudgetState, TurnReading
from travel_agent.llm import LLMConfig, OpenAIChatClient
from travel_agent.semantic_context import prepare_turn
from travel_agent.turn_intent import Access, Facts, TurnIntent
from travel_agent.turn_repair import validation_issues


def test_same_day_consultation_repairs_place_without_echoing_private_data():
    """同日跨城咨询不能把两地拼成目的地，也不能用两天路线修复一个地点格式错误。"""
    raw = corrected().model_dump()
    raw["intent"]["mode"] = "advice"
    facts = raw["intent"]["facts"]
    facts.update(days=1, destination="甲地会场→乙地车站")
    with pytest.raises(ValidationError) as invalid:
        TurnReading.model_validate(raw)
    issue = validation_issues(invalid.value, TurnReading)[0]
    assert issue.field == "intent.facts.destination"
    assert "省略 route" in issue.hint and "甲地" not in issue.hint
    facts.pop("destination")
    facts.update(route=["甲地", "乙地"])
    with pytest.raises(ValidationError) as inconsistent:
        TurnReading.model_validate(raw)
    assert "同日" in validation_issues(inconsistent.value, TurnReading)[0].hint
    facts.pop("route")
    facts["preferences"] = ["14点甲地开会两小时", "14点半乙地接人"]
    assert TurnReading.model_validate(raw).intent.facts.days == 1


def driving_case():
    """恢复到交通题提交后、模型尚未处理第二条用户消息的时点。"""
    first = ChatMessage(role="user", content="三人去湖州玩两天，不联网")
    title = "打算从哪里到湖州，怎么去？"
    prior = TurnIntent(mode="plan", facts=Facts(destination="湖州", travelers=3, days=2),
                       access=Access(weather=False, web=False, notes=False, dining=False, prices=False))
    card = DecisionCard(stage="requirements_review", title=title, summary="", recommended_action="",
                        decision_items=[DecisionItem(topic="transport", title=title)])
    reply = ChatMessage(role="user", content=f"我的选择：\n- {title}：我从杭州出发，自驾过去")
    session = AgentSession(messages=[first, ChatMessage(role="assistant", content=title), reply],
                           budget_state=BudgetState(intent=prior, through=first.id))
    return session, card


def corrected():
    """模拟纠错后的完整响应。即使模型错误放开联网，旧限制仍必须生效。"""
    return TurnReading(action="keep", intent=TurnIntent(
        mode="plan", facts=Facts(origin="杭州", destination="湖州", travelers=3, days=2, preferences=["自驾"]),
        access=Access(weather=True, web=True, notes=True, dining=True, prices=True)))


@pytest.mark.asyncio
async def test_driver_reply_repaired_through_model_adapter(caplog):
    """首轮故意漏掉权限，检查第二次真实请求结构、读数提交和历史消息隔离。"""
    session, card = driving_case()
    client = OpenAIChatClient(LLMConfig(api_key="offline"))
    bad = corrected().model_dump()
    del bad["intent"]["access"]["notes"]
    bad["intent"]["facts"]["travelers"] = "隐私测试值"
    client._complete = AsyncMock(side_effect=[json.dumps(bad, ensure_ascii=False), corrected().model_dump_json()])
    with caplog.at_level(logging.INFO, logger="travel_agent.turn_repair"):
        await prepare_turn(session, card, client.read_budget)
    first, retry = [json.loads(call.args[0]["messages"][1]["content"]) for call in client._complete.call_args_list]
    assert retry.pop("response_schema")["title"] == "TurnReading"
    issues = retry.pop("correction")["issues"]
    assert {(i["field"], i["code"]) for i in issues} == {
        ("intent.access.notes", "missing"), ("intent.facts.travelers", "int_type")}
    assert retry == first and first["questions"] == [card.title]
    assert session.budget_state.through == session.messages[-1].id and session.budget_state.limit is None
    assert session.answered_decisions == {"origin": "杭州", "destination": "湖州", "travelers": "3", "duration": "2"}
    assert session.intent.facts.preferences == ["自驾"] and not any(session.intent.access.model_dump().values())
    assert session.id in caplog.text and session.messages[-1].id in caplog.text
    assert "attempt=1 outcome=retry" in caplog.text and "attempt=2 outcome=recovered" in caplog.text
    assert "intent.access.notes:missing" in caplog.text and "杭州" not in caplog.text
    assert "隐私测试值" not in caplog.text + str(issues)


@pytest.mark.asyncio
@pytest.mark.parametrize("turn,evidence,code", [(2, "自驾", "unknown_turn"), (1, "3000元", "unverified_quote"),
                                                (1, "自驾", "unsupported_amount")])
async def test_failed_reset_does_not_leak_into_correction(turn, evidence, code, caplog):
    """无效预算与重开意图必须整体丢弃，不能先清空旧上限再纠错。"""
    session, card = driving_case()
    session.budget_state.limit = BudgetLimit(scope="total", amount=6000)
    bad = corrected()
    bad.intent.reset = True
    bad.action, bad.turn, bad.evidence, bad.limit = "set", turn, evidence, BudgetLimit(scope="total", amount=3000)
    reader = AsyncMock(side_effect=[bad, corrected()])
    await prepare_turn(session, card, reader)
    assert json.loads(reader.call_args.args[0])["correction"]["issues"][0]["code"] == code
    assert code in caplog.text and session.budget_state.limit.amount == 6000


@pytest.mark.asyncio
async def test_invalid_json_twice_preserves_input_and_redacts_output(caplog):
    """两次失败时不放宽校验、不再调用，不把响应写进错误或下一次上下文。"""
    session, card = driving_case()
    before = session.model_dump()
    client = OpenAIChatClient(LLMConfig(api_key="offline"))
    client._complete = AsyncMock(return_value="非法响应中的私密信息")
    with pytest.raises(RuntimeError, match="未能核对") as failure:
        await prepare_turn(session, card, client.read_budget)
    assert client._complete.await_count == 2 and session.model_dump() == before
    assert "attempt=2 outcome=failed" in caplog.text and "root:json_invalid" in caplog.text
    assert "私密信息" not in caplog.text + str(failure.value) + str(client._complete.call_args)


@pytest.mark.asyncio
async def test_timeout_is_not_a_validation_retry(caplog):
    session, card = driving_case()
    reader = AsyncMock(side_effect=TimeoutError)
    with pytest.raises(RuntimeError, match="超时"):
        await prepare_turn(session, card, reader)
    assert reader.await_count == 1 and "outcome=timeout" in caplog.text


def test_turn_example_is_a_complete_answer():
    """模型按示例原样输出时也必须能一次读入，选活动不能默认改预算。"""
    from travel_agent.turn_intent import INSTRUCTIONS

    example = next(line for line in INSTRUCTIONS.splitlines() if line.startswith("{"))
    reading = TurnReading.model_validate_json(example)
    assert reading.action == "keep" and reading.intent.mode == "plan"
