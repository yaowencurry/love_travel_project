"""选址扩展集 DS01–DS10。模型、检索均为合成响应，使用独立会话存档，禁止写入固定百题。"""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from travel_agent.agent import AgentService
from travel_agent.agent_loop import AgentLoopRefiner, PlanningPaused
from travel_agent.agent_models import AgentSession, DestinationOption, ModelDecision
from travel_agent.budget_intent import BudgetState, TurnReading
from travel_agent.delivery import validate_delivery
from travel_agent.destination_discovery import destination_question
from travel_agent.destination_intent import DestinationIntent, resolve_destination
from travel_agent.models import DayPlan, TripRequest
from travel_agent.plan_store import JsonPlanStore
from travel_agent.research import AgentReachUnavailableError
from travel_agent.review_questions import NO_VISIT
from travel_agent.turn_intent import Access, Facts, TurnIntent

ORIGINAL = "一家三口，规划一个元旦杭州周边两天一晚的行程，小孩 3 岁多，轻松，小孩能玩的舒服，自驾，住一晚上，预算 1500 左右。"


def intent(place=None, **fields):
    """默认关闭所有外部渠道，测试中只开启明确要检查的通道。"""
    return TurnIntent(mode="plan", facts=Facts(origin="杭州", destination=place, travelers=3, days=2,
                      start="2027-01-01", child_ages=[3], preferences=["自驾", "轻松"]),
                      access=Access(**dict.fromkeys(Access.model_fields, False)), **fields)


def proposals(*names):
    """故意使用完成阶段，验证即使模型自称完成也不能在选址轮交付。"""
    options = [DestinationOption(name=n, highlight=h, reason="适合带孩子短时间参观，累了可停下。",
                                 tradeoff="假期要核实能否进入。") for n,h in zip(names, ["自然博物院", "湿地公园", "古镇"])]
    return ModelDecision(stage="final_confirmation", decision_required=False, summary="选址",
                         message="建议优先考虑低强度活动。", destination_options=options)


def draft(text, marks=()):
    """只有时段正文可以充当游览依据，标题始终包含地名。"""
    day = DayPlan(day=1, title="浙江自然博物院安吉馆", morning=text, afternoon="午休", evening="返程")
    return ModelDecision(stage="final_confirmation", decision_required=False, summary="安吉", message="行程",
                         itinerary=[day], activity_marks=list(marks))


async def test_ds01_replay_and_resume(tmp_path):
    """原需求 → 已知条件落盘 → 重启后选择非首推地点。保留预算、日期、同行和自驾要求。"""
    start = intent("杭州周边")
    follow = intent("安吉", destination_choice=DestinationIntent(kind="selected", evidence="安吉"))
    selected = "本轮只确认「你更想去哪儿？」：安吉。"
    client = SimpleNamespace(read_budget=AsyncMock(side_effect=[
        TurnReading(action="set", turn=1, evidence="预算 1500 左右", limit={"amount":1500,"scope":"total"}, intent=start),
        TurnReading(action="keep", intent=follow)]),
        decide=AsyncMock(return_value=proposals("德清","安吉","南浔")))
    store = JsonPlanStore(tmp_path/"test.json")
    service = AgentService(model_client=client, plan_store=store)
    sid = (await service.create_session(ORIGINAL)).id
    await service.wait_for_idle()
    d = store.get(sid).session
    assert d.stage == "requirements_review" and not d.trip_request and not d.result
    assert "destination" not in d.answered_decisions and not d.snapshots[-1].itinerary
    item, = d.pending_decision.decision_items
    assert item.topic == "destination" and item.options[:3] == ["德清","安吉","南浔"]
    assert all(n in d.messages[-1].content for n in item.options[:3]) and "还没核实" in d.messages[-1].content
    assert client.decide.await_count == 1
    # 将提交后的模型响应限于一次追问题，检查本轮已进入普通规划路径，未自动采纳首项。
    client.decide.return_value = ModelDecision(stage="requirements_review", message="请选择交通。",
        summary="交通", decision_items=[{"title":"交通方式","topic":"transport","options":["火车","自驾"]}])
    service = AgentService(model_client=client, plan_store=store)
    await service.add_message(sid,message=selected,decision_id=d.pending_decision.id)
    await service.wait_for_idle()
    d = store.get(sid).session
    assert d.trip_request.destination=="安吉" and d.trip_request.budget_cny==1500
    assert d.intent.facts.child_ages==[3] and d.intent.facts.end.isoformat()=="2027-01-02"
    assert "自驾" in d.trip_request.interests and d.trip_request.travelers==3
    assert json.loads(client.read_budget.await_args.args[0])["previous_intent"]["destination_choice"]["offered"][1]=="安吉"


@pytest.mark.parametrize("area", ["成都周边","上海附近","西安近郊","目的地待定"])
def test_ds02_area_is_not_a_choice(area):
    """异地范围和未知值不能被误作已确定地名。"""
    t = intent(area)
    resolve_destination(t, None, "推荐几个去处")
    assert t.facts.destination is None and t.destination_choice.kind=="explore"


def test_ds03_direct_and_delegated():
    """已定城市、指定多城和明确委托都能继续。授权证据不得来自推荐文案。"""
    fixed = intent("南京")
    resolve_destination(fixed,None,"去南京玩两天")
    assert fixed.facts.destination=="南京" and not fixed.destination_choice
    fixed.facts.route=["南京","扬州"]
    resolve_destination(fixed,None,"第二天去扬州")
    assert fixed.facts.route==["南京","扬州"] and not fixed.destination_choice
    for text, expected in [("去哪你决定", "苏州"), ("先看看", None)]:
        t = intent("苏州",destination_choice=DestinationIntent(kind="delegate", evidence="你决定"))
        resolve_destination(t,None,text)
        assert t.facts.destination==expected


def test_ds04_refresh_and_select():
    """换一批不得重复上批，追问条件不算采纳。短答按上一轮实际展示的排序理解。"""
    prev = intent(destination_choice=DestinationIntent(kind="explore",offered=["德清","安吉"]))
    t = intent(destination_choice=DestinationIntent(kind="explore", refresh=True))
    resolve_destination(t, prev, "换一批")
    session = AgentSession(budget_state=BudgetState(through="a",intent=t))
    assert not destination_question(session,proposals("德清","绍兴"),researched=True)
    assert destination_question(session,proposals("桐庐","绍兴"),researched=True)
    choice = intent("绍兴",destination_choice=DestinationIntent(kind="selected",evidence="第二个"))
    resolve_destination(choice,t,"第二个")
    assert choice.facts.destination=="绍兴"
    more = intent("桐庐",destination_choice=DestinationIntent(kind="selected"))
    resolve_destination(more,t,"预算改成2000")
    assert not more.facts.destination


async def test_ds05_research_unavailable(tmp_path):
    """只发公开地点，失败换一个角度检索。允许标明未核实的稳定玩法，不允许虚构报价。"""
    t = intent("苏州周边",web_query=True)
    t.access.web=True
    provider=SimpleNamespace(search=AsyncMock(side_effect=[AgentReachUnavailableError(),[]]))
    client=SimpleNamespace(read_budget=AsyncMock(return_value=TurnReading(action="keep",intent=t)),
                           decide=AsyncMock(return_value=proposals("无锡","常熟")))
    service=AgentService(model_client=client,plan_store=JsonPlanStore(tmp_path/"test.json"),research_provider=provider)
    sid=(await service.create_session("苏州周边自驾，给我选几个地方")).id
    await service.wait_for_idle()
    d=service.get_session(sid)
    assert d.pending_decision and "还没核实" in d.messages[-1].content and not d.result
    assert len({call.args[0].destination for call in provider.search.await_args_list})==2
    assert all("自驾" not in call.args[0].destination for call in provider.search.await_args_list)


@pytest.mark.parametrize("text", ["安排一个主要活动点","路过西湖","取消西湖","备选：西湖","在附近散步"])
def test_ds06_empty_or_not_a_visit(text):
    """标题、取消、路过、备选和通用占位语都不能证明已安排实际游览。"""
    mark={"place":"西湖","day":1,"period":"morning","kind":"visit","quote":text}
    payload={"turn_intent":{"mode":"plan","sightseeing":True}}
    review=AgentLoopRefiner().review_issues
    assert NO_VISIT in review("final_confirmation",payload,draft(text,[mark]))
    assert NO_VISIT not in review("final_confirmation",payload,draft("游览西湖",[{**mark,"quote":"游览西湖"}]))


def test_ds07_rest_and_legacy():
    """纯休息不强加景点，旧版伪目的地即使天数一致也不可完成。"""
    review=AgentLoopRefiner().review_issues
    assert NO_VISIT not in review("final_confirmation",{"turn_intent":{"sightseeing":False}},draft("睡到自然醒"))
    with pytest.raises(PlanningPaused):
        validate_delivery(draft("上午轻活动"),TripRequest(origin="北京",destination="北京周边",days=1,travelers=1),None)


async def test_ds08_refuse_empty_candidates(tmp_path):
    """候选缺失可纠正一次，两次均无有效比较时不产生假行程，也不无限重试。"""
    client=SimpleNamespace(read_budget=AsyncMock(return_value=TurnReading(action="keep",intent=intent("武汉周边"))),
                           decide=AsyncMock(return_value=draft("找个地方休息")))
    service=AgentService(model_client=client,plan_store=JsonPlanStore(tmp_path/"test.json"))
    sid=(await service.create_session("武汉周边自驾")).id
    await service.wait_for_idle()
    d=service.get_session(sid)
    assert client.decide.await_count==2 and d.stage=="error" and not d.result and not d.snapshots


def test_ds09_missing_label_and_advice():
    """漏掉选址标签也不允许在范围内擅自指定城市。仅比较、已有城市和休息要求不得被改写。"""
    t = intent("宁波", sightseeing=True)
    resolve_destination(t, None, "杭州周边玩两天")
    assert t.destination_choice.kind=="explore" and not t.facts.destination
    t.destination_choice.offered=["桐庐","德清"]
    compare = intent("德清")
    compare.mode="advice"
    resolve_destination(compare,t,"只比较一下，先别决定")
    assert compare.mode=="advice" and compare.destination_choice.offered==["桐庐","德清"]
    selected=intent("桐庐",destination_choice=DestinationIntent(kind="selected",evidence="第二个"))
    resolve_destination(selected,compare,"第二个")
    assert selected.facts.destination=="德清"
    explicit=intent("西湖",sightseeing=True)
    resolve_destination(explicit,None,"杭州附近想去西湖")
    assert explicit.facts.destination=="西湖" and not explicit.destination_choice


async def test_ds10_empty_plan_repair_limit(tmp_path):
    """实际走完三次失败复核，确保归档、事件和快照都不会把空模板当成一份可用行程。"""
    t=intent("青岛",sightseeing=True)
    t.facts=Facts(origin="济南",destination="青岛",travelers=2,days=1)
    client=SimpleNamespace(read_budget=AsyncMock(return_value=TurnReading(action="keep",intent=t)),
                           decide=AsyncMock(return_value=draft("安排一个主要活动点")))
    service=AgentService(model_client=client,plan_store=JsonPlanStore(tmp_path/"test.json"))
    sid=(await service.create_session("两人济南去青岛玩一天，排具体景点")).id
    await service.wait_for_idle()
    d=service.plan_store.get(sid).session
    assert d.pending_decision and not d.result and not d.snapshots
    assert not any(e.event=="agent.completed" for e in d.events)
    assert client.decide.await_count==service.loop_refiner.max_iterations
