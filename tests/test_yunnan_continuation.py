"""云南春节真实输入的离线扩展集。保留 5 天改 7 天的顺序，被拒原稿未归档，使用合成内容。"""
from unittest.mock import AsyncMock

import pytest

from travel_agent.agent import AgentService
from travel_agent.agent_models import AgentSession, ChatMessage, ModelDecision
from travel_agent.budget_intent import BudgetState
from travel_agent.llm import LLMConfig, OpenAIChatClient
from travel_agent.models import DayPlan
from travel_agent.plan_store import JsonPlanStore
from travel_agent.recommendation_policy import Sources, reviewed
from travel_agent.turn_intent import Access, Facts, TurnIntent

REQUEST = "我一个人想过年的时候，去云南玩 5 天。"
DATES = "确认当前卡片全部问题：\n- 你打算哪几天出发和返程？：2027-02-05 上午 - 2027-02-11 下午"
CONTINUE = "确认当前卡片全部问题：\n- 接下来怎么安排？：继续规划"
REFUSAL = '{"verdict":"证据不足","mentions":[],"route_verdict":"不可单独发布"}'


def yunnan():
    """恢复用户已确认的日期区间和浏览器提供的出发城市，不带设备、原始 ID 或个人凭据。"""
    facts = Facts(destination="云南", travelers=1, days=7, start="2027-02-05", end="2027-02-11",
                  start_period="morning", end_period="afternoon", profile="solo")
    intent = TurnIntent(mode="plan", facts=facts, access=Access(**dict.fromkeys(Access.model_fields, True)))
    messages = [ChatMessage(role="user", content=text) for text in (REQUEST, DATES)]
    state = AgentSession(origin_hint="杭州", stage="requirements_review", messages=messages,
                         budget_state=BudgetState(through=messages[-1].id, intent=intent))
    state.trip_request = intent.request(state)
    return state


def rejected():
    """模拟只有吃住建议、没有可提取路线的候选答复。"""
    return ModelDecision(stage="requirements_review", decision_required=False,
                         message="推荐虚构甲酒店", summary="未验证的示例")


@pytest.mark.parametrize("reply", [CONTINUE, "继续规划", "先问一下交通"])
def test_yn01_refusal_after_reload(tmp_path, reply):
    """YN01 选择继续后不能原地重问。用户改为主动咨询时仍可保留入口。"""
    store = JsonPlanStore(tmp_path / "case.json")
    state = yunnan()
    service = AgentService(plan_store=store)
    service.sessions[state.id] = state
    service._apply_decision(state, reviewed(rejected(), Sources(), REFUSAL), consultation=True)
    assert state.pending_decision.options == ["继续规划"]
    assert state.messages[-1].checks[0].key == "merchant_evidence_refused"
    # 重启后从持久事件找上次确认卡，不能依赖内存中仍有旧的 pending_decision。
    service = AgentService(plan_store=store)
    state = service._require_session(state.id)
    state.pending_decision = None
    state.messages.append(ChatMessage(role="user", content=reply))
    state.budget_state.through = state.messages[-1].id
    if reply == "先问一下交通":
        state.intent.mode = "advice"
    service._apply_decision(state, reviewed(rejected(), Sources(), REFUSAL), consultation=True)
    saved = store.get(state.id).session
    assert not saved.result and not saved.snapshots and saved.trip_request.days == 7
    if reply == "先问一下交通":
        assert saved.pending_decision and saved.stage == "requirements_review"
    else:
        assert saved.pending_decision is None and saved.stage == "error"
        assert saved.events[-1].event == "agent.error" and "吃住" in saved.messages[-1].content
        assert sum(e.event == "agent.decision_required" for e in saved.events) == 1


@pytest.mark.parametrize("outcome", ["route", "refused", "advice", "missing_dates"])
async def test_yn02_retry_only_when_ready(outcome):
    """YN02 已具备排程条件时仅补排一次，不能把咨询或日期未定的需求升级成排程。"""
    state = yunnan()
    if outcome == "advice":
        state.intent.mode = "advice"
    payload = {"turn_intent": state.intent.model_dump(mode="json"),
               "resolved_request": state.trip_request.model_dump(mode="json")}
    if outcome == "missing_dates":
        state.intent.facts.start = state.intent.facts.end = None
        payload["turn_intent"] = state.intent.model_dump(mode="json")
    days = [DayPlan(day=n, title=title, morning="散步", afternoon="参观", evening="休息")
            for n, title in enumerate(["抵达昆明", "昆明市区", "到大理", "环洱海", "到丽江", "玉龙雪山", "返程"], 1)]
    route = ModelDecision(stage="final_confirmation", decision_required=False, message="云南七天",
                          summary="昆明、大理、丽江", itinerary=days)
    client = OpenAIChatClient(LLMConfig(api_key="fixture"))
    audit = REFUSAL if outcome == "refused" else '{"verdict":"无推荐","mentions":[]}'
    client._complete = AsyncMock(side_effect=[rejected().model_dump_json(), REFUSAL, route.model_dump_json(), audit])
    result = await client.decide(stage=state.stage, payload=payload)
    assert client._complete.await_count == (2 if outcome in {"advice", "missing_dates"} else 4)
    assert "虚构" not in result.model_dump_json()
    if outcome == "route":
        assert result.itinerary == days and not result.advice_only
    else:
        assert result._evidence_refused and not result.itinerary
