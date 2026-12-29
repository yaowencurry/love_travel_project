"""使用临时归档和脚本模型，验证工具调用、复核和人工接管的边界。"""
import asyncio

import pytest
from pydantic import ValidationError

from travel_agent.agent import AgentService
from travel_agent.agent_models import AgentSession, ModelDecision
from travel_agent.decision_policy import DecisionPolicy
from travel_agent.models import DayPlan, TripRequest
from travel_agent.plan_store import JsonPlanStore
from travel_agent.research import TravelReference


class LocalResearch:
    """记录真实传给查询接口的目的地，不访问外网。"""

    def __init__(self):
        self.targets = []

    async def search(self, request):
        self.targets.append(request.destination)
        return [TravelReference(title="西湖", url="https://example.org", query="杭州", summary="步行")]

    async def search_photo_examples(self, *args, **kwargs):
        """隔离图片参考来源，避免读取本机账号或触发外部检索。"""
        return []


class ScriptedPlanner:
    """每次调用消费一条决策，额外调用会直接导致测试失败。"""

    def __init__(self, *responses):
        self.responses = iter(responses)
        self.calls = []

    async def decide(self, *, stage, payload):
        self.calls.append(payload)
        return next(self.responses)


def draft(*, tool=None, valid=False, stage="budget_tradeoff"):
    days = [DayPlan(day=1, title="西湖", morning="散步", afternoon="赏湖", evening="返程")] if valid else []
    return ModelDecision(stage=stage, message="核对行程", summary="杭州", requested_tool=tool, itinerary=days)


def checkpoint(tmp_path, model):
    """从已知目的地的预算阶段开始，初始消息不触发自动攻略检索。"""
    store = JsonPlanStore(tmp_path / "plans.json")
    session = AgentSession(stage="budget_tradeoff", trip_request=TripRequest(origin="上海", destination="杭州", days=1))
    store.save(session)
    service = AgentService(plan_store=store, model_client=model, research_provider=LocalResearch(),
                           xhs_research_provider=LocalResearch())
    return service, session.id


@pytest.mark.asyncio
async def test_observe_correct_and_deliver_without_booking(tmp_path):
    # 请求资料、缺失行程、修正后试图直接完成，共三次决策。
    model = ScriptedPlanner(draft(tool="travel_references"), draft(), draft(valid=True, stage="completed"))
    service, sid = checkpoint(tmp_path, model)
    await service.add_message(sid, message="慢一点")
    await service.wait_for_idle()
    assert "travel_references" in model.calls[0]["available_tools"]
    assert model.calls[1]["travel_references"][0]["title"] == "西湖"
    assert "缺少按天行程" in model.calls[2]["agent_loop"]["instruction"]
    assert model.calls[2]["available_tools"] == []
    current = service.get_session(sid)
    assert current.stage == "completed" and current.result and not current.result.bookings
    # 新服务读取的是完整行程，不发起新任务，也不允许用过期的决策 ID 再提交。
    restored = AgentService(plan_store=service.plan_store, model_client=model)
    delivered = restored.get_session(sid)
    assert delivered.pending_decision is None and delivered.result == current.result
    assert all(e.event != "agent.decision_required" for e in delivered.events)
    assert sum(e.event == "agent.completed" for e in delivered.events) == 1
    with pytest.raises(ValueError, match="过期"):
        await restored.add_message(sid, message="确认继续", decision_id="expired")
    assert len(model.calls) == 3


@pytest.mark.asyncio
async def test_exhausted_review_pauses_without_snapshot(tmp_path):
    model = ScriptedPlanner(draft(), draft(), draft(), draft(valid=True, stage="final_confirmation"))
    service, sid = checkpoint(tmp_path, model)
    await service.add_message(sid, message="慢一点")
    await asyncio.wait_for(service.wait_for_idle(), 3)
    paused = service.get_session(sid)
    assert len(model.calls) == 3 and not paused.snapshots and not paused.result
    assert "还没列出每天去哪里" in paused.pending_decision.summary
    await service.add_message(sid, message="按原要求重新规划", decision_id=paused.pending_decision.id)
    await service.wait_for_idle()
    assert service.get_session(sid).stage == "completed"


@pytest.mark.asyncio
async def test_duplicate_search_executes_once(tmp_path):
    model = ScriptedPlanner(draft(tool="travel_references"), draft(tool="travel_references"),
                            draft(valid=True, stage="final_confirmation"))
    service, sid = checkpoint(tmp_path, model)
    await service.add_message(sid, message="慢一点")
    await service.wait_for_idle()
    assert service.context_builder.research_provider.targets == ["杭州"]
    assert service.get_session(sid).stage == "completed"


def test_booking_is_not_a_model_tool():
    with pytest.raises(ValidationError):
        draft(tool="create_bookings")
    for message in ("先不确认", "可以改成三天吗", "不能确认", "确认吗？"):
        assert not DecisionPolicy.looks_like_final_confirmation(message)
    # 与真实页面的整卡提交格式保持一致，不能仅凭消息前缀判定确认。
    card = "确认当前卡片全部问题：\n- 最终确认："
    assert DecisionPolicy.looks_like_final_confirmation(card + "确认生成最终方案")
    assert not DecisionPolicy.looks_like_final_confirmation(card + "继续修改")
    assert not DecisionPolicy.looks_like_final_confirmation(card + "确认生成最终方案\n预算改成 5000")


@pytest.mark.asyncio
async def test_tool_failure_survives_next_review(tmp_path):
    """补查失败后还要纠正草稿，第三次调用仍应知道没有可用来源。"""
    class OfflineResearch:
        async def search(self, request):
            raise OSError("offline")

    model = ScriptedPlanner(draft(tool="travel_references"), draft(), draft(valid=True, stage="final_confirmation"))
    service, sid = checkpoint(tmp_path, model)
    service.context_builder.research_provider = OfflineResearch()
    await service.add_message(sid, message="慢一点")
    await service.wait_for_idle()
    assert "暂不可用" in model.calls[2]["agent_loop"]["observations"][0]
    assert service.get_session(sid).stage == "completed"


@pytest.mark.asyncio
async def test_quote_lookup_follows_latest_budget(tmp_path):
    """对已识别目的地补查酒店未获报价时，按最新预算复核并在第二次决策停止。"""
    final = draft(valid=True, stage="final_confirmation")
    final.extracted_request = TripRequest(origin="杭州", destination="安吉 Hello Kitty 乐园", days=1, budget_cny=5000)
    model = ScriptedPlanner(draft(tool="quotes"), final)
    service, sid = checkpoint(tmp_path, model)
    session = service._require_session(sid)
    session.stage = "requirements_review"
    session.trip_request = final.extracted_request.model_copy(update={"budget_cny": 2000})
    await service.add_message(sid, message="预算改成 5000")
    await service.wait_for_idle()
    assert len(model.calls) == 2
    assert model.calls[1]["resolved_request"]["budget_cny"] == 5000
    assert model.calls[1]["quotes"]["hotel_options"] == []
    assert service.get_session(sid).stage == "completed"


@pytest.mark.asyncio
@pytest.mark.parametrize(("note", "flag"), [
    ("预算改为1800，先不要做完整规划。", False),
    ("先讲讲为什么推荐这条路线", True),
])
async def test_advice_holds_until_explicit_resume(tmp_path, note, flag):
    """无论模型缺少范围字段还是主动标记咨询，都保留新约束并等待用户继续。"""
    advice = ModelDecision(
        stage="plan_draft", message="保留平江路，放弃茶馆。", summary="只做比较",
        extracted_request=TripRequest(origin="上海", destination="杭州", days=1, budget_cny=1800),
        advice_only=flag, decision_required=False,
    )
    model = ScriptedPlanner(advice, draft(valid=True, stage="final_confirmation"))
    service, key = checkpoint(tmp_path, model)
    await service.add_message(key, message=note)
    await service.wait_for_idle()
    session = service.get_session(key)
    assert len(model.calls) == 1
    assert session.stage == "budget_tradeoff"
    assert session.trip_request.budget_cny == 1800 and not session.snapshots
    assert session.messages[-1].content == advice.message
    assert session.pending_decision.options == ["继续规划"]
    # 重新加载后允许交付行程，但不代用户确认订单。
    restored = AgentService(plan_store=service.plan_store, model_client=model, research_provider=LocalResearch(),
                            xhs_research_provider=LocalResearch())
    await restored.add_message(key, message="继续规划", decision_id=session.pending_decision.id)
    await restored.wait_for_idle()
    assert len(model.calls) == 2
    assert restored.get_session(key).stage == "completed"
    assert restored.get_session(key).result.bookings == []


def test_consultation_does_not_treat_local_preferences_as_stop():
    """预订与局部节奏限制不应拦截正常的行程规划，最终确认的咨询不可直接进入下单。"""
    from travel_agent.consultation import advice_only, continuation_card

    for note in ["不用预订，继续规划", "不要做高强度规划。", "先不安排酒店，其他照常"]:
        assert not advice_only(note, draft())
    assert continuation_card("final_confirmation").stage == "plan_draft"


@pytest.mark.asyncio
async def test_auto_advance_does_not_speak_for_user(tmp_path):
    """无人介入的预算到交付过程，模型不能收到伪造的用户确认。"""
    model = ScriptedPlanner(draft(valid=True), draft(valid=True, stage="final_confirmation"))
    service, sid = checkpoint(tmp_path, model)
    await service.add_message(sid, message="慢一点")
    await service.wait_for_idle()
    assert [p["user_message"] for p in model.calls] == ["慢一点", ""]
    assert "系统正在自动推进" in model.calls[-1]["interaction_policy"]
    assert service.get_session(sid).stage == "completed"
