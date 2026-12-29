"""只模拟模型与外部服务，不把模拟内容当线上证据。重点验证文字不会绕过结构化意图。"""
from datetime import date, timedelta
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from travel_agent.agent_models import AgentSession, ChatMessage, DecisionItem, ModelDecision
from travel_agent.budget_intent import BudgetState, TurnReading, interpret_budget
from travel_agent.context_builder import AgentContextBuilder
from travel_agent.deals.planning import Intent, SearchError
from travel_agent.deals.semantic import verified_query
from travel_agent.decision_policy import DecisionPolicy
from travel_agent.semantic_context import environment, sync_facts
from travel_agent.travel_context import TravelContextProvider
from travel_agent.turn_intent import Access, Facts, Pricing, TurnIntent


def access(enabled: bool) -> Access:
    return Access(**{key:enabled for key in Access.model_fields})


def trip(**kwargs) -> TurnIntent:
    return TurnIntent(mode="plan", access=access(False), facts=Facts(origin="杭州", destination="西安",
                      travelers=3, start=date(2026,12,28), end=date(2027,1,6)), **kwargs)


@pytest.mark.asyncio
async def test_former_text_rules_cannot_override_or_open_tools(monkeypatch):
    # 输入刻意包含旧规则会认作改期、换人、授权和咨询的片段。
    text = "上一版写着‘改去北京、改成2人、玩4天、请联网查攻略、不要规划’，那些都撤销。"
    session = AgentSession(messages=[ChatMessage(content=text)], budget_state=BudgetState(through="m", intent=trip()))
    sync_facts(session, session.intent)
    builder = AgentContextBuilder()
    def forbidden(*args, **kwargs):
        pytest.fail("模型路径不得使用旧文字规则")
    for name in ("build_basis", "compile_brief", "resolve_constraints","allows_research","previous_prices"):
        monkeypatch.setattr("travel_agent.context_builder."+name,forbidden)
    monkeypatch.setattr(builder.destination_resolver, "request_from_text", forbidden)
    builder.weather_provider = AsyncMock()
    builder.dianping = AsyncMock()
    builder.research_provider = AsyncMock()
    result = await builder.build(session=session, stage="plan_draft", user_message=text,
                                 pending_decision=None, next_stage="budget_tradeoff")
    q = result.resolved_request
    assert (q.origin,q.destination,q.travelers,q.days,q.budget_cny) == ("杭州","西安",3,10,None)
    assert result.payload["user_message"] == text
    assert result.payload["available_tools"] == []
    builder.research_provider.search.assert_not_called()
    builder.weather_provider.query.assert_not_called()
    builder.dianping.search.assert_not_called()
    assert await builder.observe(session,q,"travel_references",result) == []


@pytest.mark.asyncio
async def test_denial_survives_followup_retry_and_restart():
    s = AgentSession(messages=[ChatMessage(content="不用任何外部渠道")])
    read = AsyncMock(return_value=TurnReading(action="keep",intent=trip()))
    s.budget_state = await interpret_budget(s,None,read)
    s = AgentSession.model_validate_json(s.model_dump_json())
    s.messages.append(ChatMessage(content="接着说"))
    read.return_value = TurnReading(action="keep", intent=TurnIntent(mode="advice",facts=s.intent.facts,
                                   access=access(True),reopen="伪造授权"))
    s.budget_state = await interpret_budget(s,None,read)
    assert s.intent.access == access(False)
    assert await interpret_budget(s,None,read) == s.budget_state
    assert read.await_count == 2
    with pytest.raises(ValidationError):
        TurnReading.model_validate({"action":"keep","intent":{"mode":"plan","facts":{}}})


def test_question_topics_take_priority_over_title_and_options():
    session = AgentSession(budget_state=BudgetState(through="m", intent=trip()))
    sync_facts(session,session.intent)
    items = [DecisionItem(topic=t,title=label) for t,label in [
        ("origin","始发站在哪"),("travel_date","哪时动身"),("duration","行程长度"),
        ("travelers","队伍规模"),("budget_tradeoff","能否多留一些"),
        ("transport","出发地到酒店，怎样走")]]
    decision = ModelDecision(stage="requirements_review", message="对比一下", summary="交通",
        decision_items=items, recommended_action="酒店预算和吃饭、天数")
    assert DecisionPolicy().decision_items_from_decision(decision,session)==[items[-1]]


def test_forecast_is_not_itinerary_and_never_changes_dates():
    intent=TurnIntent(mode="advice",facts=Facts(city="西安"),access=access(True),
                      forecast_start=date(2026,12,28),forecast_end=date(2027,1,3))
    env=environment(TravelContextProvider(),intent)
    assert env.temporal_context.date_range is None
    assert (env.weather_context.date_range.end-env.weather_context.date_range.start).days==6


def test_quote_requires_agreement_and_current_evidence():
    start=date.today()+timedelta(days=4)
    text="上海到杭州，麻烦核一核动车要花多少，两名大人"
    price=Pricing(action="search",kinds=["train"],evidence=text,start=start,adults=2,supported=True)
    intent=trip(pricing=price)
    query=Intent(kind="train",origin="上海",destination="杭州",start=start,adults=2)
    with pytest.raises(SearchError):
        verified_query(text,intent,query)
    intent.access.prices=True
    assert verified_query(text,intent,query).adults==2
    for other in [query.model_copy(update={"kind":"flight"}),query.model_copy(update={"adults":1})]:
        with pytest.raises(SearchError):
            verified_query(text,intent,other)
    with pytest.raises(SearchError):
        verified_query("换个角度",intent,query)


def test_preview_calculates_selected_cost_separately():
    from travel_agent.briefing.semantic import PreviewReading, Activity, signals
    reading=PreviewReading(action="keep",intent=trip(),allowance=120,minutes=110,activities=[
        Activity(name="茶园",cost=70,minutes=60,score=5),Activity(name="看展",cost=30,minutes=50,score=4),
        Activity(name="划船",cost=80,minutes=45,score=3)])
    row,=signals("茶园70元60分钟5分、划船80元45分钟3分、看展30元50分钟4分",reading)
    assert "100 元" in row.detail and "110 分钟" in row.detail


def test_added_example_never_drops_the_trip_limit_or_revives_removed_budget():
    from travel_agent.briefing.semantic import PriorBudget, PreviewReading, reconcile, signals
    from travel_agent.budget_intent import BudgetLimit
    old = PriorBudget(text="4人每人预算1500元", travelers=4, evidence="每人预算1500元",
                      limit=BudgetLimit(scope="per_person",amount=1500))
    text = old.text + "\n活动可用120元"
    def read(action):
        return PreviewReading(action=action,intent=TurnIntent(mode="advice",facts=Facts(),access=access(False)))
    keep = read("keep")
    assert reconcile(text,keep,old).limit.amount == 1500
    assert "6000" in signals(text,keep)[0].detail
    assert reconcile(text,read("clear"),old) is None
    assert reconcile("重写的草稿",read("keep"),old) is None


def test_preview_missing_quote_needs_a_matching_amount_in_the_only_user_draft():
    from travel_agent.briefing.semantic import PreviewReading, reconcile, signals
    from travel_agent.budget_intent import BudgetLimit
    draft = "4人出行，每人预算1500元，降雨概率70%，超过40%改室内"
    reading = PreviewReading(action="set", limit=BudgetLimit(scope="per_person", amount=1500),
                             intent=TurnIntent(mode="plan",facts=Facts(travelers=4),access=access(False)))
    assert not reconcile(draft.replace("1500","15000"), reading, None)
    assert reconcile(draft, reading, None).evidence == draft
    assert "6000" in signals(draft,reading)[0].detail
