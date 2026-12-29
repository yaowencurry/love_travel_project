"""12 月 29 日扩展回归。复用 v1 输入，模型与商户响应均为离线构造，不冒充原始被拒片段。"""
import json
from unittest.mock import AsyncMock

import httpx
import pytest
from openai import InternalServerError

from scripts.baseline.intent_delivery import outcome, transport_only
from scripts.baseline.report import CASES
from travel_agent.agent_models import AgentSession, ChatMessage, ModelDecision
from travel_agent.budget_intent import TurnReading, interpret_budget
from travel_agent.dianping import DiningQuery, DiningResult
from travel_agent.dining_policy import unavailable_dining
from travel_agent.llm import LLMConfig, OpenAIChatClient
from travel_agent.models import DayPlan
from travel_agent.recommendation_policy import Sources, accepted, independent_route
from travel_agent.revision import stale_route, waiting_for
from travel_agent.turn_intent import Access, Facts, TurnIntent

INPUTS = {case["id"]: case["messages"] for case in CASES}


def intent(**fields):
    """显式关掉外部渠道，仅对需要模拟的点评查询设置访问标记。"""
    access = Access(**dict.fromkeys(Access.model_fields, False))
    return TurnIntent(facts=Facts(), access=access, mode="plan", **fields)


def plan(*days):
    """给出完整的时间槽，防止标题命中掩盖逐日内容的缺失。"""
    return ModelDecision(stage="final_confirmation", decision_required=False, message="建议全程不换酒店",
                         summary="安排", itinerary=[
        DayPlan(day=n, title="出游", morning=day[0], afternoon=day[1], evening=day[2])
        for n, day in enumerate(days, 1)])


@pytest.mark.parametrize("case,category,amount,clause", [
    ("Q04", "lodging", 1500, "预算两晚合计1500以内"),
    ("Q09", "meals", 120, "总预算120"),
])
async def test_p0_10_correct_expense_without_promoting_limit(case, category, amount, clause):
    """首轮引用整句失败时，只向同轮纠错请求给出包含完整金额的单个分句。"""
    original = INPUTS[case][0]
    session = AgentSession(messages=[ChatMessage(role="user", content=original)])
    item = dict(scope="total", purpose="cap", category=category, amount=amount)
    reader = AsyncMock(side_effect=[
        TurnReading(action="keep", intent=intent(), turn=1, expense=item, expense_evidence=q)
        for q in (original, clause)])
    state = await interpret_budget(session, None, reader)
    assert json.loads(reader.await_args.args[0])["expense_evidence_candidates"] == [clause]
    assert state.limit is None and [e.model_dump() for e in state.expenses] == [item]


def test_p0_11_scoped_exclusion():
    """M15 同一地首日必去，第二日禁去。任何一边未满足都不能发布。"""
    change = intent(required_visits=[{"place":"栈桥", "day":1}], removed_places=["栈桥"],
                    excluded_visits=[{"place":"栈桥", "day":2}])
    change.restrict(None, INPUTS["M15"][1])
    payload = {"requires_revision": True, "turn_intent": change.model_dump()}
    route = plan(("抵达后去栈桥", "游八大关", "休息"), ("不再去栈桥", "游五四广场", "返程"))
    assert not stale_route(route, payload)
    route.itinerary[1].morning = "再次游栈桥"
    assert stale_route(route, payload)
    route.itinerary[0].morning = route.itinerary[1].morning = "休息"
    assert stale_route(route, payload)


@pytest.mark.parametrize("back,valid", [("高铁返回成都", True), ("打车去高铁站", False),
                                        ("不乘高铁返程", False), ("汽车返程", False)])
def test_p0_12_round_trip_needs_both_legs(back, valid):
    """M05 往返必须由两段实际活动证明，不要求一个时段逐字写出高铁往返。"""
    change = intent(required_visits=[{"place":"高铁往返"}])
    change.restrict(None, INPUTS["M05"][1])
    route = plan(("从成都乘高铁到乐山", "游大佛", "休息"), ("散步", back, "休息"))
    assert stale_route(route, {"turn_intent": change.model_dump()}) is not valid


@pytest.mark.parametrize("message,valid", [("建议两晚住同一家酒店", True), ("建议全程不换酒店", True),
    ("建议下午回酒店休息", True), ("建议住在湖边的酒店", False), ("建议全程不换酒店且推荐甲酒店", False)])
def test_p0_13_stay_logistics_not_a_recommendation(message, valid):
    """P08 允许无商户断言的搬行李安排，不能借同一句话塞入住宿推荐。"""
    proposal = plan(("坐动车", "游鼓浪屿", "返回"))
    proposal.message = message
    assert accepted(proposal, Sources(), '{"verdict":"无推荐","mentions":[]}') is valid


async def test_p0_14_only_publish_independently_checked_route():
    """正文不可信时，不透传标题以外的元数据，逐日内容还须明确通过独立审核。"""
    proposal = plan(("到景区", "游览", "返回"))
    proposal.message = proposal.summary = "推荐虚构甲酒店"
    payload = {"turn_intent":{"mode":"plan"}, "resolved_request":{"origin":"广州","destination":"佛山","days":1}}
    rejected = dict(verdict="证据不足", mentions=[{"kind":"住宿","name":"虚构甲酒店"}])
    assert not independent_route(proposal, payload, json.dumps(rejected))
    response = json.dumps(dict(**rejected, route_verdict="无推荐"))
    client = OpenAIChatClient(LLMConfig(api_key="fixture"))
    client._complete = AsyncMock(side_effect=[proposal.model_dump_json(), response])
    safe = await client.decide(stage="plan_draft", payload=payload)
    assert client._complete.await_count == 2 and safe.itinerary == proposal.itinerary
    assert "虚构" not in safe.model_dump_json()
    proposal.itinerary[0].evening = "入住虚构甲酒店"
    assert not independent_route(proposal, payload, response)


def test_p0_15_wait_or_degrade_without_new_planning():
    """A08 明确等待站名。Q08 区分未连接和找不到店，混合规划必须继续。"""
    question = waiting_for(intent(ask_first="arrival_station"))
    assert len(question.decision_items) == 1 and "车站" in question.message and not question.itinerary
    req = intent(dining_city="上海", lookup_only=True, dining_required=["highChair", "openingHours"], dining_time="19:00")
    req.mode = "advice"
    req.access.dining = True
    state = DiningResult(query=DiningQuery(city="上海", keyword="美食"), state="disconnected")
    message = unavailable_dining(req, state)
    assert all(word in message for word in ("未接入", "儿童椅", "19:00"))
    req.mode = "plan"
    assert not unavailable_dining(req, state)


async def test_p0_16_gateway_error_does_not_publish_html():
    """网关已收到请求时不自动补发，HTML 和内部响应标识不进入消息或事件。"""
    client = OpenAIChatClient(LLMConfig(api_key="fixture"))
    response = httpx.Response(502, request=httpx.Request("POST", "https://example.invalid"))
    create = AsyncMock(side_effect=InternalServerError("<html>502</html>", response=response, body=None))
    from types import SimpleNamespace
    client._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    with pytest.raises(RuntimeError, match="暂时不可用") as raised:
        await client._complete({})
    assert "html" not in str(raised.value)
    create.assert_awaited_once()


def test_p0_17_transport_only_and_missing_second_turn():
    """新统计不能同时接受交通分项和全程上限，也不能把首轮技术失败排出分母。"""
    expense = dict(category="transport", amount=1000, purpose="cap", scope="total")
    state = {"expenses":[expense]}
    assert transport_only(state, {}, 1000, "cap")
    assert not transport_only(state, {"budget_cny":1000}, 1000, "cap")
    assert not transport_only(state, {}, 1000, "reference")
    assert outcome("M02", {"status":"error"}, [], {}) == "技术失败或未进入第二轮"


def test_p0_18_single_room_requires_capacity_even_when_intent_missed_it():
    """Q04-2 历史意图遗漏同房约束时，不能把三成人查询条件当成酒店已证实容量。"""
    from travel_agent.deals.models import Search
    from travel_agent.deals.planning import Evidence, Price
    from travel_agent.recommendation_policy import Citation, reviewed

    query = Search(destination="北京", start="2027-03-12", end="2027-03-14", adults=3)
    row = Price(name="合成酒店", cny="1200", basis="两晚", score=None, labels=[], route="")
    prices = Evidence(query=query, checked="2026-12-29", cached=False, rows=[row])
    sources = Sources.from_context({"user_message": INPUTS["Q04"][0], "trip_prices": prices.model_dump()})
    ref = Citation(kind="住宿", name=row.name)
    assert not sources.supports(ref)
    proposal = ModelDecision(stage="requirements_review", summary="参考价", message="推荐合成酒店")
    assert "同房人数" in reviewed(proposal, sources, None).message
    sources.prices.rows[0].labels = ["最多3位成人"]
    ref.facts = {"occupancy": "最多3位成人"}
    assert sources.supports(ref)
