"""12 月 29 日六项扩展回归。原题输入来自 v1，构造的反例不计真实模型成功率。"""
import asyncio
import json
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from scripts.baseline.pressure import Admission
from scripts.baseline.report import CASES
from scripts.baseline.route_assertions import route_issues
from travel_agent.activity_semantics import ActivityMark, scheduled
from travel_agent.agent_loop import AgentLoopRefiner
from travel_agent.agent_models import AgentSession, ChatMessage, ModelDecision
from travel_agent.budget_intent import TurnReading, interpret_budget
from travel_agent.llm import planning_schema
from travel_agent.models import DayPlan
from travel_agent.planning_input import concise_reply, intent_instructions, planning_input
from travel_agent.revision import stale_route
from travel_agent.schedule_checks import Connection, Deadline, connection_issues
from travel_agent.turn_intent import Access, Facts, TurnIntent

CASES_BY_ID = {row["id"]: row for row in CASES}


def day(index=1, morning="散步", afternoon="休息", evening="自由活动"):
    """所有测试只改变对应时段，避免标题给出额外证据。"""
    return DayPlan(day=index, title="行程", morning=morning, afternoon=afternoon, evening=evening)


@pytest.mark.parametrize("text,expected", [
    ("原计划去栈桥，现已取消", False), ("从栈桥附近路过，不进去游览", False),
    ("不再安排去栈桥", False), ("路过栈桥但不下车", False), ("备选：栈桥", False),
    ("不去栈桥站，改去栈桥游览", True), ("先游栈桥，取消午后散步", True)])
def test_s01_actual_visit(text, expected):
    """S01 原版被误判的四种句式，以及否定句旁边的真正肯定安排。"""
    assert scheduled("栈桥", text) is expected


def test_s02_grounded_activity_mark():
    """S02 结构化标注只能收紧校验，不能用假引文满足必去或绕过禁去。"""
    mark = ActivityMark(day=1, period="morning", kind="transit", place="栈桥", quote="到栈桥")
    proposal = ModelDecision(stage="final_confirmation", message="去栈桥", summary="新安排",
                             itinerary=[day(morning="到栈桥")], activity_marks=[mark])
    must = {"turn_intent":{"required_visits":[{"place":"栈桥"}]}}
    assert stale_route(proposal, must)
    assert stale_route(proposal, {"turn_intent":{"removed_places":["栈桥"]}})
    mark.kind, mark.quote = "visit", "游览栈桥"
    assert stale_route(proposal, must)
    mark.quote = "到栈桥"
    assert not stale_route(proposal, must)


@pytest.mark.parametrize("key,start,back,bad", [
    ("M05", "从成都乘高铁去乐山", "高铁返回成都", "开车返回成都"),
    ("M10", "参观洛阳博物馆", "去车站", "改去龙门石窟"),
    ("M15", "首日去栈桥", "不再去栈桥", "再次游栈桥")])
def test_s03_independent_grader(key, start, back, bad):
    """S03 保持标题、摘要、完成状态不变，仅篡改一个活动，独立评分必须识别错误。"""
    days = [day(morning=start), day(2, afternoon=back)]
    assert not route_issues(key, days)
    days[-1].afternoon = bad
    assert route_issues(key, days)


def test_s04_input_projection_preserves_history():
    """S04 不把重复展示块发给规划器。原始快照、回读消息及用户访问约束不能被修改。"""
    full = {"turn_intent":{"mode":"plan","access":{"web": False}},
            "latest_snapshot":{"blocks":[{"summary":"冗余"}],"itinerary":[{"day":1}]},
            "messages":[{"role":"user","content":"离线","id":"u1"}]}
    reduced = planning_input(full)
    assert reduced["latest_snapshot"] == {"itinerary":[{"day":1}]}
    assert "blocks" in full["latest_snapshot"] and reduced["turn_intent"]["access"]["web"] is False
    simple = json.dumps({"users":[{"text": CASES_BY_ID["P47"]["messages"][0]}]})
    quote = json.dumps({"users":[{"text": CASES_BY_ID["Q04"]["messages"][0]}]})
    assert len(intent_instructions(simple)) < len(intent_instructions(quote))


async def test_s05_reload_and_revoke():
    """S05 M15 五轮中每次重新加载状态。修改预算、日期、人数不丢禁令，显式解除后不复活。"""
    inputs = [*CASES_BY_ID["M15"]["messages"], "改成总预算4500", "日期改成5月16日", "改成三人",
              "解除栈桥的位置限制", "另开一趟到杭州"]
    session = AgentSession()
    for index, message in enumerate(inputs):
        session = AgentSession.model_validate_json(session.model_dump_json())
        session.messages.append(ChatMessage(role="user", content=message))
        facts = {0:dict(origin="北京",destination="青岛",travelers=2,days=3,start="2027-05-09"),
                 3:dict(start="2027-05-16"),4:dict(travelers=3),6:dict(destination="杭州")}.get(index,{})
        change = {1:dict(revise_route=True,required_visits=[dict(day=1,place="栈桥")],
                         excluded_visits=[dict(day=2,place="栈桥")]),
                  5:dict(release_places=["栈桥"]),6:dict(reset=True)}.get(index,{})
        intent = TurnIntent(mode="plan", facts=Facts(**facts), access=Access(**dict.fromkeys(Access.model_fields,index>0)), **change)
        budget = {0:(4000,"全部四千"),2:(4500,"总预算4500")}.get(index)
        item = dict(action="set",turn=1,limit={"scope":"total","amount":budget[0]},evidence=budget[1]) if budget else dict(action="keep")
        reading = TurnReading(intent=intent, **item)
        state = await interpret_budget(session, None, AsyncMock(return_value=reading))
        session.budget_state = state
        assert not any(state.intent.access.model_dump().values())
        assert bool(state.intent.required_visits) == bool(state.intent.excluded_visits) == (1 <= index <= 4)
        if index==4:
            assert state.intent.facts.travelers==3 and state.limit.amount==4500
            assert str(state.intent.facts.end)=="2027-05-18"
    assert not state.limit and not state.intent.facts.origin


def test_s06_time_windows_and_transfers():
    """S06 入场、闭馆和接车都按明确时刻核对，不把跨日或未知交通时长算作零。"""
    slots = {1:("游园至12:30", "14:00发车", "休息")}
    leg = Connection(day=1, finish="12:30", deadline="14:00", transfer_minutes=60, buffer_minutes=30, kind="departure")
    assert not connection_issues(slots, [leg])
    leg.buffer_minutes += 1
    assert connection_issues(slots, [leg])
    leg.transfer_minutes = None
    assert connection_issues(slots, [leg])
    assert connection_issues({1:("09:00–11:00游园", "10:30–12:00参观", "")}, [])
    midnight = Connection(day=1, finish="23:40", deadline="00:10", transfer_minutes=20, next_day=True, kind="arrival")
    assert not connection_issues({1:("", "", "23:40结束"),2:("00:10到达","","")}, [midnight])


@pytest.mark.parametrize("key,quote,at,kind", [("P07","下午四点前","16:00","departure"),("P17","晚上九点前","21:00","arrival")])
def test_s07_hard_deadline(key, quote, at, kind):
    """S07 旧单日题原话。硬时间未落实要给出明确的修正目标，不把正文承诺当成实际衔接。"""
    limit = Deadline(day=1, evidence=quote, at=at, kind=kind)
    assert limit.supported(CASES_BY_ID[key]["messages"][0])
    proposal = ModelDecision(stage="final_confirmation", summary="路线", message="按时回来", itinerary=[day()])
    issues = AgentLoopRefiner().review_issues("final_confirmation", {"turn_intent":{"deadline":limit.model_dump()}}, proposal)
    assert any(at in i.instruction and "connections" not in i.explanation for i in issues)


def test_s08_remove_only_irrelevant_status():
    """S08 没有查询示例的离线改排去掉空模板，保留报价风险和显式查询失败。"""
    text = "已取消预算上限。车次待核实。暂未获取到小红书示例。"
    payload = {"turn_intent":{"mode":"plan"}, "user_message":CASES_BY_ID["M06"]["messages"][1]}
    assert concise_reply(text, payload) == "已取消预算上限。车次待核实。"
    assert concise_reply(text, {**payload, "user_message":"找小红书示例"}) == text


def test_s09_schema_portable_and_stop_invalid_batch():
    """S09 原样复现网关拒绝的本地 Unicode 模式。外发正则应可编译，本地继续拒绝非法地名。"""
    def check(value):
        if isinstance(value, dict):
            if "pattern" in value:
                re.compile(value["pattern"])
            for item in value.values():
                check(item)
        if isinstance(value, list):
            for item in value:
                check(item)
    check(planning_schema())
    with pytest.raises(ValidationError):
        ActivityMark(day=1,period="morning",place="{}",kind="visit",quote="无效")
    gate = Admission(3)
    gate.observe([{"received":True,"seconds":1},{"status":400,"schema_rejected":True,"seconds":1}])
    assert gate.stopped and gate.schema_rejected


def test_s10_replacement_and_arrival_are_not_sightseeing():
    """S10 M05 的自驾不能和高铁往返并存。M02 晚间返京是交通，上午出发不算晚上到达。"""
    from travel_agent.revision_facts import carry_route
    def request(*places):
        return TurnIntent(mode="plan", facts=Facts(destination="乐山", days=2),
                          access=Access(**dict.fromkeys(Access.model_fields,False)),
                          required_visits=[{"place":p} for p in places])
    current = request("高铁往返")
    carry_route(current, request("自驾", "大佛"))
    assert [v.place for v in current.required_visits] == ["高铁往返","大佛"]
    route = ModelDecision(stage="final_confirmation", message="重排", summary="天津当天往返",
                          itinerary=[day(morning="从北京出发", evening="乘城际返回北京南站")],
                          activity_marks=[ActivityMark(day=1, period="evening", place="北京",
                                                      kind="transit", quote="乘城际返回北京南站")])
    payload = {"turn_intent":{"facts":{"origin":"北京"},
                               "required_visits":[dict(day=1, period="evening", place="北京")]}}
    assert not stale_route(route, payload)
    route.itinerary[0].evening = "从北京南站出发"
    assert stale_route(route, payload)


async def test_s11_parallel_channels_keep_order_and_permissions(monkeypatch):
    """S11 两个渠道用事件互相等待证明并行，不靠不稳定的墙钟比较。撤销授权后不能复用旧结果。"""
    from travel_agent import semantic_context as context
    from travel_agent.budget_intent import BudgetState
    from travel_agent.research_cache import ResearchCache
    from travel_agent.source_pipeline import Sources
    from travel_agent.xhs_cli import XhsCliResearchProvider

    web_started, notes_started = asyncio.Event(), asyncio.Event()

    async def web(_session, _target, events):
        web_started.set()
        await notes_started.wait()
        events.append("web")
        return []

    async def notes(*args):
        notes_started.set()
        await web_started.wait()
        return Sources(events=["notes"])

    monkeypatch.setattr(context, "initial_sources", notes)
    builder = SimpleNamespace(research_cache=ResearchCache(), xhs_research_provider=object.__new__(XhsCliResearchProvider),
                              _search_travel_references=web)
    access = Access(web=True, notes=True, dining=False, prices=False, weather=False)
    intent = TurnIntent(mode="plan", facts=Facts(destination="西安"), access=access, notes_query=True, web_query=True)
    session = AgentSession(budget_state=BudgetState(through="test", intent=intent))
    ctx = SimpleNamespace(payload={"interaction_policy":""}, events=[])
    await asyncio.wait_for(context.sources(builder, session, ctx, "先查攻略"), timeout=2)
    assert ctx.events == ["web", "notes"]
    session.intent.access.web = session.intent.access.notes = False
    ctx.events.clear()
    await context.sources(builder, session, ctx, "不再查询")
    assert not ctx.events and not ctx.payload["travel_references"] and not ctx.payload["note_sources"]


def test_s12_scoped_schema_cache_has_no_cross_session_mutation():
    """S12 离线规划不传候选商户和工具结构，已授权任务仍使用完整结构，各次修改不能污染缓存。"""
    access = dict.fromkeys(Access.model_fields, False)
    offline = planning_schema({"turn_intent":{"mode":"plan","access":access}})
    assert {"deal_query","meal_recommendations","activity_marks"}.isdisjoint(offline["properties"])
    full = planning_schema()
    assert {"deal_query","meal_recommendations","activity_marks"} <= full["properties"].keys()
    assert len(json.dumps(offline)) < len(json.dumps(full))
    full["properties"].clear()
    assert "itinerary" in planning_schema()["properties"]
