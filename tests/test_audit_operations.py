"""R14–R22，模拟供应商、时钟和归档。只在临时目录读写，绝不调用收费服务。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, UTC
import json
from unittest.mock import AsyncMock, Mock

import pytest

from scripts.baseline.workspace import freeze, REPO
from travel_agent.agent_models import AgentSession, ChatMessage
from travel_agent.context_builder import AgentContextBuilder, AgentStageContext
from travel_agent.budget_intent import BudgetState
from travel_agent.deals import adapters, client
from travel_agent.deals.models import Results, Offer, Search
from travel_agent.deals.planning import brief
from travel_agent.dining_policy import dining_event
from travel_agent.dianping import DiningResult
from travel_agent.harness.review import examine
from travel_agent.plan_store import JsonPlanStore, PlanArchiveUnreadable
from travel_agent.research import TravelReference
from travel_agent.run_metrics import current, Measurements
from travel_agent.semantic_context import sources
from tests.test_audit_regressions import plan, reading


@pytest.mark.parametrize("restricted", [True,False])
async def test_empty_hotel_fallback(monkeypatch, restricted):
    """R15 正常空不代表停服。允许时补查，指定 Trip.com 时不得跨平台。"""
    query = Search(destination="上海", start="2030-01-01",end="2030-01-03")
    empty = Results(query=query,checked=datetime.now(UTC))
    backup = Results(query=query,checked=empty.checked,source="RouteAnyDay",
        offers=[Offer(id="a",kind="hotel",title="合成房",availability="QUOTED",
                      total=20000, tax=2000, pretax=18000, distance=1.5)])
    monkeypatch.setattr(client,"call",AsyncMock(return_value=object()))
    monkeypatch.setattr(adapters,"normalize",Mock(return_value=empty))
    alternate = AsyncMock(return_value=backup)
    monkeypatch.setattr(client,"alternate",alternate)
    result = await client.Provider().search(query,trip_only=restricted)
    assert alternate.await_count == int(not restricted)
    if restricted:
        assert result.source=="Trip.com" and not result.offers
    else:
        row = brief(result).rows[0]
        assert "未返回酒店" in result.notices[0] and row.distance_km==1.5
        assert row.tax_cny and row.pretax_cny and row.tax_cny != row.pretax_cny


async def test_dining_area_and_private_filters():
    """R16 只向门店渠道发送明确的公开地标和食物类型，不带同行人口或过敏信息。"""
    intent=reading(dining_area="人民广场",dining_city="上海",dining_time="19:00",food="素食").intent
    intent.access.dining=True
    text="上海人民广场附近，带孩子、花生过敏"
    intent.restrict(None,text)
    session=AgentSession(budget_state=BudgetState(through="a",intent=intent))
    provider=AsyncMock()
    provider.search.side_effect=lambda q: DiningResult(query=q,state="empty")
    event=await dining_event(provider,session,[],text,[],"上海")
    assert event.data["dianping"]["state"]=="empty"
    assert provider.search.await_args.args[0].model_dump()=={"city":"上海","keyword":"人民广场 素食"}
    intent.restrict(None,"换片区")
    assert intent.dining_area is None


async def test_reuse_isolation_and_revocation():
    """R18 同一任务自动推进、补行李不重复查。改期、换城和撤权都要隔离。"""
    intent=reading(web_query=True).intent
    intent.access.web=True
    session=AgentSession(budget_state=BudgetState(through="a",intent=intent))
    provider=AsyncMock()
    provider.search.return_value=[TravelReference(title="样例",url="https://example.org",query="无锡",summary="测试")]
    builder=AgentContextBuilder(research_provider=provider)
    async def load(msg):
        ctx=AgentStageContext(payload={"interaction_policy":""})
        await sources(builder,session,ctx,msg)
        return ctx.payload["travel_references"]
    assert await load("无锡") and await load("")
    session.budget_state.through="b"
    assert await load("带大件行李")
    assert provider.search.await_count==1
    intent.facts.start=intent.facts.start.replace(day=21)
    assert await load("改期")
    intent.facts.destination="扬州"
    assert await load("换城")
    assert provider.search.await_count==3
    intent.access.web=False
    assert not await load("不再联网")
    assert provider.search.await_count==3
    intent.access.web=True
    assert await load("重新授权")
    assert provider.search.await_count==4


def test_frozen_runner_is_separate_and_immutable(tmp_path):
    """R19 评分文件与程序版本可复查，不能拿新评分覆盖已冻结的批次。"""
    data=REPO/"scripts/baseline/cases.json"
    freeze(tmp_path,data,workers=2)
    root=tmp_path/"frozen"
    info=json.loads((root/"manifest.json").read_text())
    assert info["workers"]==2 and "audit.py" in info["runner"] and "agent.py" in info["backend"]
    assert len(info["dates"])==100 and "App.tsx" in info["frontend"]
    freeze(tmp_path,data)
    (root/"scripts/baseline/report.py").write_text("changed")
    with pytest.raises(ValueError):
        freeze(tmp_path,data)


def test_observe_rules_without_copying_response():
    """R20 每条发布规则的执行及命中分别计数，合成输入不能成为遥测字段。"""
    token=current.set(Measurements())
    try:
        examine(AgentSession(),plan(),None)
        from travel_agent.harness.catalog import policies
        counts=current.get().rules
        assert sum(key.startswith("executed.") for key in counts)==len(policies)
        assert "太湖" not in str(counts)
    finally:
        current.reset(token)


def test_concurrent_archive_roundtrip(tmp_path):
    """R21 线程并发仍须完整读改写，真实损坏的文件不能当新文件处理。"""
    path=tmp_path/"shared.json"
    sessions=[AgentSession(messages=[ChatMessage(content=str(i))]) for i in range(100)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(JsonPlanStore(path).save, sessions))
    assert set(json.loads(path.read_text()))=={s.id for s in sessions}
    for s in sessions:
        assert JsonPlanStore(path).get(s.id).session.messages==s.messages
    path.write_text("{")
    with pytest.raises(PlanArchiveUnreadable):
        JsonPlanStore(path).save(sessions[0])
    assert path.read_text()=="{"


def test_price_conflict_is_not_a_budget():
    """R09 数字出现在“预算”前面也可能属于上限，不能被当作第二个商品价格。"""
    query=Search(destination="北京",start="2030-03-12",end="2030-03-14",adults=3)
    result=Results(query=query,checked=datetime.now(UTC),offers=[
        Offer(id="h1",kind="hotel",title="合成乙酒店",availability="AVAILABLE",total=36000)])
    decision=plan()
    decision.message="合成乙酒店两晚合计360元，符合1500元预算。"
    assert not examine(AgentSession(),decision,result).correction
    decision.message="合成乙酒店两晚合计300元，符合1500元预算。"
    assert examine(AgentSession(),decision,result).correction


def test_hotel_distance_and_lodging_cap():
    """R09 只比较同一报价口径，缺测距离、超半径或超过住宿上限都不可推荐。"""
    from travel_agent.recommendation_policy import Sources, Citation
    query=Search(destination="北京",start="2030-03-12",end="2030-03-14",adults=3)
    result=Results(query=query,checked=datetime.now(UTC),offers=[
        Offer(id="h1",kind="hotel",title="合成乙酒店",availability="AVAILABLE",total=36000)])
    src=Sources.from_context(dict(turn_intent={"max_distance_km":1},trip_prices=brief(result).model_dump(),
        expenses=[dict(category="lodging",purpose="cap",scope="total",amount=400)]))
    ref=Citation(kind="住宿",name="合成乙酒店")
    assert not src.supports(ref)
    src.prices.rows[0].distance_km=1.2
    assert not src.supports(ref)
    src.prices.rows[0].distance_km=0.7
    assert src.supports(ref)
    src.prices.rows[0].total_cents=40100
    assert not src.supports(ref)


async def test_model_timing_and_privacy():
    """R17 评测仅记录调用时限和统计量，既不记录请求体也不拆掉独立审核。"""
    import asyncio
    from types import SimpleNamespace
    from scripts.baseline.run import watch
    from travel_agent.run_metrics import phase
    from travel_agent import recommendation_policy
    response=SimpleNamespace(usage=None,choices=[SimpleNamespace(finish_reason="stop")],model="fake")
    endpoint=SimpleNamespace(create=AsyncMock(return_value=response))
    primary=SimpleNamespace(client=SimpleNamespace(chat=SimpleNamespace(completions=endpoint)))
    records=[]
    watch(primary,records)
    token=current.set(Measurements())
    try:
        with phase("model_step",until=asyncio.get_running_loop().time()+5):
            await endpoint.create(response_format={"type":"json_object"},messages=[
                {"content":recommendation_policy.INSTRUCTION},{"content":"模拟私密字段"}])
        assert records[0]["phase"]=="review" and 0 < records[0]["step_remaining"] <= 5
        assert 0 < records[0]["task_remaining"] <= 240 and "模拟私密字段" not in str(records)
        assert current.get().phases[0]["status"]=="ok"
    finally:
        current.reset(token)


def test_planning_schema_references_resolve():
    """R20 精简后每一处引用都能在本次协议中找到，不允许让模型重做服务端评分。"""
    import re
    from travel_agent.llm import planning_schema
    schema=planning_schema()
    assert set(re.findall(r"#/\$defs/(\w+)",json.dumps(schema))) == set(schema["$defs"])
    assert {"itinerary","decision_items","meal_recommendations"} <= schema["properties"].keys()
    assert "plan_evaluation" not in schema["properties"]


def test_missing_measurements_are_unknown():
    """R17、R22 没有账单、真人或逐阶段信息，不能当作零开销或全对。"""
    from scripts.baseline.observations import Observations
    stats=Observations()
    stats.add({"calls":[{"status":429}], "seconds":30})
    report=stats.report()
    assert report["totals"]["429"]==1 and report["totals"]["missing_usage"]==1
    assert report["timings"]["seconds"]["p95"]==30
    assert report["timings"]["review_remaining"]["p95"] is None
    assert report["human_tasks"] is report["fact_error_rate"] is report["actual_cost"] is None


async def test_timeout_records_the_shared_budget_and_keeps_delivery(tmp_path):
    """R04、R17 让真正的服务端时限触发，原结果与新任务不能混报。"""
    import asyncio
    from tests.test_audit_regressions import delivered,update
    from travel_agent.run_metrics import remaining
    service, client, saved=await delivered(tmp_path,reading("扬州"))
    service.model_timeout_seconds=.04
    left=[]
    async def slow(**kwargs):
        left.append(remaining())
        await asyncio.sleep(1)
    client.decide.side_effect=slow
    client.has_fallback=False
    token=current.set(Measurements())
    try:
        new=await update(service,saved,"去扬州。")
        assert new.stage=="error" and new.result is None and new.requires_revision
        assert new.snapshots[-1].stage=="completed" and new.snapshots[-1].itinerary==saved.snapshots[-1].itinerary
        assert len(left)==1 and 0 < left[0] <= .04
        assert any(p["phase"]=="model_step" and p["status"]=="CancelledError" for p in current.get().phases)
    finally:
        current.reset(token)


@pytest.mark.parametrize("topic",["pace","hotel"])
async def test_optional_preference_does_not_interrupt_or_appear_in_text(tmp_path,topic):
    """R06 向用户明说要等他选择才保留。其他可逆偏好不单独发问。"""
    from travel_agent.agent import AgentService
    from travel_agent.agent_models import DecisionItem,ModelDecision
    from travel_agent.semantic_context import questions
    decision=ModelDecision(stage="requirements_review",message="偏好选哪个？",summary="偏好",
                           decision_items=[DecisionItem(topic=topic,title="先确认偏好？")])
    client=AsyncMock()
    client.read_budget.return_value=reading()
    client.decide.side_effect=[decision,plan()]
    service=AgentService(model_client=client,plan_store=JsonPlanStore(tmp_path/"preferences.json"))
    session=await service.create_session("南京出发去无锡玩两天，两人出行。")
    await service.wait_for_idle()
    saved=service.get_session(session.id)
    assert saved.stage=="completed" and len(saved.messages)==2
    assert not any(e.event in {"agent.decision_required"} or str(e.data.get("tool","")).startswith("quote_")
                   for e in saved.events)
    saved.intent.choose_first=[topic]
    assert questions(saved,decision)==decision.decision_items


@pytest.mark.parametrize("expensive", [True,False])
async def test_mixed_query_with_no_eligible_offer(expensive, tmp_path, monkeypatch):
    """R14 同时排路线并查价。正常空和有价但超预算都不能吞掉路线，也不能触发重复查询。"""
    from tests.test_audit_regressions import delivered,update
    from travel_agent.agent_models import ModelDecision
    from travel_agent.turn_intent import Pricing
    from travel_agent.deals.planning import Intent
    query=Search(destination="扬州",start="2027-03-20",end="2027-03-21",adults=2)
    price=Pricing(action="search",supported=True,kinds=["hotel"],start=query.start,end=query.end,
                  adults=2,evidence="查扬州酒店",max_cny=300)
    service,adapter,saved=await delivered(tmp_path,reading("扬州",pricing=price,reopen="查扬州酒店"))
    offer=Offer(id="too-high",kind="hotel",title="超标酒店",total=60000,availability="AVAILABLE")
    lookup=AsyncMock(return_value=Results(query=query,checked=datetime.now(UTC),offers=[offer] if expensive else []))
    monkeypatch.setattr("travel_agent.deals.semantic.provider.search", lookup)
    adapter.decide.side_effect=[
        ModelDecision(stage="plan_draft",summary="查价",message="查价",deal_query=Intent.model_validate(query.model_dump())),
        plan("扬州")]
    result=await update(service,saved,"改去扬州，查扬州酒店，没找到也照排。")
    assert result.stage=="completed" and result.result and result.trip_request.destination=="扬州"
    assert "待核实" in result.messages[-1].content and lookup.await_count==1
    assert "超标酒店" not in result.messages[-1].content
