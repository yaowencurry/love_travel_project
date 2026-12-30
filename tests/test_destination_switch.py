"""DC01–DC07 使用独立存档和合成模型，验证换址发生在工具、规划和交付之前。"""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from travel_agent.agent import AgentService
from travel_agent.agent_models import AgentSession, AgentSnapshot, ChatMessage, ModelDecision
from travel_agent.budget_intent import BudgetState, TurnReading
from travel_agent.context_builder import AgentContextBuilder
from travel_agent.models import DayPlan, TripRequest
from travel_agent.plan_store import JsonPlanStore
from travel_agent.semantic_context import prepare_turn
from travel_agent.turn_intent import Access, Facts, TurnIntent


def reading(place, **options):
    """省略没有改动的字段，模拟只补充一个地名的回复。测试关闭全部外部工具。"""
    mode = options.pop("mode", "plan")
    facts = Facts(destination=place, **options.pop("facts", {}))
    return TurnReading(action="keep", intent=TurnIntent(mode=mode, facts=facts,
        access=Access(**dict.fromkeys(Access.model_fields, False)), **options))


def first(place):
    return reading(place, facts=dict(origin="上海", travelers=2, start="2027-05-15", days=1,
                                    preferences=["自驾", "轻松"], profile="couple"))


def draft(place, activity):
    """将标题和活动分开，防止仅修改地名就通过复核。"""
    day = DayPlan(day=1, title=place, morning=activity, afternoon="休息", evening="返程")
    return ModelDecision(stage="final_confirmation", decision_required=False, message=place, summary=place,
                         itinerary=[day])


def archived(place):
    """模拟先前已有日程和预算的会话，旧草稿只能在历史中回看。"""
    message = ChatMessage(role="user", content=f"从上海去{place}，预算共 1600 元")
    return AgentSession(messages=[message, ChatMessage(role="assistant", content="旧路线建议")],
        budget_state=BudgetState(through=message.id, intent=first(place).intent, limit={"scope":"total","amount":1600}),
        trip_request=TripRequest(origin="上海", destination=place, days=1, travelers=2),
        snapshots=[AgentSnapshot(stage="plan_draft", summary="旧路线建议", itinerary=draft(place, "游览老街").itinerary)])


async def change(session, text, answer):
    session.messages.append(ChatMessage(role="user", content=text))
    await prepare_turn(session, None, AsyncMock(return_value=answer))


@pytest.mark.parametrize("old,new", [("苏州", "宁波"), ("大理", "昆明")])
async def test_dc01_change_before_weather_and_planner(old, new):
    """模拟模型已识别新地名，却同时复制了旧城市、天气、酒店和餐饮目标。"""
    s = archived(old)
    await change(s, f"还是去{new}吧", reading(new, facts={"city":old,"route":[old]},
        forecast_city=old, dining_city=old, pricing={"action":"history"}))
    s = AgentSession.model_validate_json(s.model_dump_json())
    ctx = await AgentContextBuilder().build(session=s, stage="plan_draft", user_message=s.messages[-1].content,
                                         pending_decision=None, next_stage="budget_tradeoff")
    assert ctx.payload["weather_context"]["destination"] == new
    assert not s.intent.facts.route and not s.intent.dining_city and s.intent.pricing.action == "none"
    assert s.trip_request.destination == new and s.answered_decisions["destination"] == new
    assert s.trip_request.budget_cny == 1600 and s.trip_request.travelers == 2
    assert str(s.intent.facts.start) == "2027-05-15" and s.intent.facts.profile == "couple"
    assert s.intent.facts.preferences == ["自驾", "轻松"]
    assert not ctx.payload["latest_snapshot"] and len(ctx.payload["messages"]) == 1
    assert s.snapshots[0].itinerary and s.awaiting_destination_snapshot


async def test_dc02_delivery_rejects_old_activities_and_accepts_correction(tmp_path):
    """先交付、重启、再换目的地。换标题照抄旧稿和改写后仍游览旧地点都须重新规划。"""
    old = draft("苏州", "参观拙政园")
    answers = [old, draft("无锡", "参观拙政园"), draft("无锡", "上午游览苏州的拙政园"), draft("无锡", "游览无锡鼋头渚")]
    client = SimpleNamespace(read_budget=AsyncMock(side_effect=[first("苏州"), reading("无锡")]),
                             decide=AsyncMock(side_effect=answers))
    store = JsonPlanStore(tmp_path/"archive.json")
    service = AgentService(model_client=client, plan_store=store)
    sid = (await service.create_session("上海出发，两人自驾去苏州一天")).id
    await service.wait_for_idle()
    assert store.get(sid).session.result.itinerary.destination == "苏州"
    service = AgentService(model_client=client, plan_store=store)
    await service.add_message(sid, message="目的地换成无锡")
    await service.wait_for_idle()
    saved = store.get(sid).session
    assert saved.result.itinerary.days[0].morning == "游览无锡鼋头渚"
    assert saved.result.itinerary.destination == saved.trip_request.destination == "无锡"
    assert client.decide.await_count == 4 and saved.snapshots[0].itinerary == old.itinerary


async def test_dc03_cancel_while_planning(tmp_path):
    """旧模型收到取消后仍返回草稿，不能晚于新地点发布。连续切换以最后一次为准。"""
    entered = [asyncio.Event(), asyncio.Event()]
    async def decide(*args, **kwargs):
        index = client.decide.await_count - 1
        if index < 2:
            entered[index].set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                return draft("杭州", "游览西湖")
        return draft("绍兴", "参观绍兴鲁迅故里")
    client = SimpleNamespace(read_budget=AsyncMock(side_effect=[first("杭州"), reading("嘉兴"), reading("绍兴")]),
                             decide=AsyncMock(side_effect=decide))
    store = JsonPlanStore(tmp_path/"rapid.json")
    service = AgentService(model_client=client, plan_store=store)
    sid = (await service.create_session("上海去杭州")).id
    for signal, city in zip(entered, ["嘉兴", "绍兴"]):
        await asyncio.wait_for(signal.wait(), timeout=3)
        await service.add_message(sid, message=f"改去{city}")
    await service.wait_for_idle()
    saved = store.get(sid).session
    assert saved.result.itinerary.destination == "绍兴"
    assert len([e for e in saved.events if e.event == "agent.completed"]) == 1
    assert not any("西湖" in str(snapshot.itinerary) for snapshot in saved.snapshots)


async def test_dc04_comparison_multi_stop_and_same_destination():
    """比较不代表选定。保留原城市为明确一站、只改日期也不能清空原草案。"""
    for text, answer in [
        ("无锡和苏州比呢？", reading("苏州", mode="advice")),
        ("第二天再去无锡", reading("无锡", facts={"days":2, "route":["苏州","无锡"]})),
        ("还是苏州，改到下周", reading("苏州", facts={"start":"2027-05-22"})),
    ]:
        s = archived("苏州")
        await change(s, text, answer)
        assert len(s.snapshots) == 1 and s.snapshots[-1].itinerary
        assert not s.destination_update


async def test_dc05_repeated_conflict_stops_instead_of_publishing(tmp_path):
    """模型反复返回旧地点，重试耗尽后不得交付错误结果或暴露冲突中的草案。"""
    client = SimpleNamespace(read_budget=AsyncMock(side_effect=[first("桂林"), reading("南宁")]),
        decide=AsyncMock(side_effect=[draft("桂林", "游览象鼻山")] +
                                     [draft("南宁", f"游览桂林象鼻山，路线{i}") for i in range(3)]))
    store = JsonPlanStore(tmp_path/"stop.json")
    service = AgentService(model_client=client, plan_store=store)
    sid = (await service.create_session("去桂林玩一天")).id
    await service.wait_for_idle()
    await service.add_message(sid, message="不去桂林了，去南宁")
    await service.wait_for_idle()
    saved = store.get(sid).session
    assert saved.pending_decision and not saved.result and saved.awaiting_destination_snapshot
    assert saved.trip_request.destination == "南宁" and client.decide.await_count == 4
    last = max(i for i,e in enumerate(saved.events) if e.event == "agent.message" and e.data["role"] == "user")
    assert not any(e.event == "agent.completed" or (e.event == "agent.block" and e.data["kind"] == "itinerary"
                   and e.data["payload"].get("itinerary")) for e in saved.events[last:])


async def test_dc06_backtrack_and_transit():
    """途经旧城、明确改回和同城地标都不能命中旧城禁令。"""
    from travel_agent.destination_switch import conflicts_with_destination

    s = archived("杭州")
    await change(s, "去绍兴吧", reading("绍兴"))
    assert not conflicts_with_destination(s, draft("绍兴", "途经杭州，参观绍兴鲁迅故里"))
    await change(s, "还是回杭州", reading("杭州"))
    assert not conflicts_with_destination(s, draft("杭州", "游览杭州西湖"))
    assert conflicts_with_destination(s, draft("杭州", "游览绍兴鲁迅故里"))
    await change(s, "目的地定杭州西湖", reading("杭州西湖", facts={"city":"杭州"}))
    assert not conflicts_with_destination(s, draft("杭州西湖", "游览杭州西湖"))


async def test_dc07_conflicting_structured_destination_and_retry():
    """原始结构化地点与新目的地冲突时，即使路线正文省略城市，也不能用字段覆盖掩盖冲突。"""
    from travel_agent.destination_switch import conflicts_with_destination, current_messages

    s = archived("泉州")
    await change(s, "改厦门吧", reading("厦门"))
    original = s.destination_update
    proposed = draft("厦门", "游览开元寺")
    proposed.extracted_request = TripRequest(origin="上海", destination="泉州", days=1, travelers=2)
    s.intent.apply(proposed)
    assert proposed.extracted_request.destination == "厦门"
    assert conflicts_with_destination(s, proposed)
    # 原任务恢复时不应再次分割对话，重试新地点也不能把上一版景点带回来。
    await prepare_turn(s, None, AsyncMock(side_effect=AssertionError("不能重复理解同一消息")))
    await change(s, "继续", reading("厦门"))
    assert s.destination_update == original and s.awaiting_destination_snapshot
    assert [m.content for m in current_messages(s)] == ["改厦门吧", "继续"]
