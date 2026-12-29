"""跨消息、跨重启的停止条件。模型全部使用脚本，不读取真实旅行归档。"""
import asyncio

import pytest

from travel_agent.agent import AgentService
from travel_agent.agent_models import AgentSession, DecisionItem, ModelDecision
from travel_agent.model_runner import ModelDecisionTimeoutError, ModelRunner
from travel_agent.plan_store import JsonPlanStore
from tests.test_planning_loop import LocalResearch, ScriptedPlanner, checkpoint, draft
from tests.test_replan_constraints import archived, answer, day


def service_for(store, *decisions):
    """每次重建实例，让测试覆盖真正持久化的状态，而非进程内变量。"""
    return AgentService(plan_store=store, model_client=ScriptedPlanner(*decisions),
                        research_provider=LocalResearch(), xhs_research_provider=LocalResearch())


async def send(service, sid, message):
    before = service.get_session(sid)
    await service.add_message(sid, message=message,
                              decision_id=before.pending_decision.id if before.pending_decision else None)
    await asyncio.wait_for(service.wait_for_idle(), timeout=2)
    return service.plan_store.get(sid).session


@pytest.mark.asyncio
async def test_same_failed_review_stops_after_reload_and_can_recover(tmp_path):
    """首次复核允许重试，第二次同样失败恢复输入框；修订后可以正常交付。"""
    service, sid = checkpoint(tmp_path, ScriptedPlanner(draft(), draft(), draft()))
    first = await send(service, sid, "慢一点")
    assert first.pending_decision and not first.snapshots
    store = service.plan_store
    second = await send(service_for(store, draft(), draft(), draft()), sid, answer("按原要求重新规划"))
    assert second.pending_decision is None and second.stage == "error"
    assert second.events[-1].event == "agent.error" and not second.snapshots
    assert "还没列出每天去哪里" in second.messages[-1].content
    recovered = await send(service_for(store, draft(valid=True, stage="final_confirmation")), sid, "只安排西湖一日游")
    assert recovered.stage == "completed" and not recovered.result.bookings


def question(title):
    """未知题名也可能反复出现。每次都生成新的题目 ID，不能靠 ID 比较。"""
    model = draft(valid=True)
    model.decision_items = [DecisionItem(title=title, recommended_option="靠窗", options=["靠窗", "过道"])]
    return model


@pytest.mark.asyncio
@pytest.mark.parametrize("topics", [("座位", "座位"), ("座位", "房间朝向", "座位", "房间朝向")])
async def test_repeated_or_alternating_questions_do_not_loop(tmp_path, topics):
    service, sid = checkpoint(tmp_path, ScriptedPlanner(*(question(t) for t in topics)))
    for i, _ in enumerate(topics):
        state = await send(service, sid, "继续" if not i else answer("靠窗", topics[i-1]))
        if not state.pending_decision:
            break
    assert state.stage == "error" and not state.pending_decision
    assert len(state.snapshots) == i and state.result is None
    # 原问题已失效。旧标签页回放不能发起另一轮。
    with pytest.raises(ValueError, match="过期"):
        await service.add_message(sid, message="继续", decision_id="stale")


@pytest.mark.asyncio
async def test_continue_after_advice_does_not_ask_to_continue_again(tmp_path):
    advice = draft()
    advice.advice_only = True
    service, sid = checkpoint(tmp_path, ScriptedPlanner(advice, advice, advice))
    assert (await send(service, sid, "先聊一下交通")).pending_decision
    assert (await send(service, sid, "那住宿呢")).pending_decision
    state = await send(service, sid, answer("继续规划", "接下来怎么安排？"))
    assert not state.pending_decision and state.stage == "error"


@pytest.mark.asyncio
async def test_timeout_cannot_deliver_stale_itinerary(tmp_path):
    class Timeout:
        async def decide(self, **kwargs):
            await asyncio.Event().wait()

    store = JsonPlanStore(tmp_path / "plans.json")
    session = archived([])
    store.save(session)
    service = AgentService(model_client=Timeout(), plan_store=store, progress_interval_seconds=.005,
                           research_provider=LocalResearch(), xhs_research_provider=LocalResearch())
    service.model_timeout_seconds = .02
    state = await send(service, session.id, "改成三天，总预算改为 2000 元")
    assert state.stage == "error" and not state.result and len(state.snapshots) == 1
    assert (state.trip_request.days, state.trip_request.budget_cny) == (3, 2000)


@pytest.mark.asyncio
async def test_hung_fallback_has_deadline_and_cleans_window():
    class Hanging:
        async def decide(self, **kwargs):
            await asyncio.Event().wait()

        async def decide_fallback(self, **kwargs):
            await asyncio.Event().wait()

    runner = ModelRunner(model_client=Hanging(), timeout_seconds=.02, progress_interval_seconds=.005)
    with pytest.raises(ModelDecisionTimeoutError):
        await asyncio.wait_for(runner.decide(session=AgentSession(), stage="plan_draft", payload={},
            emit=lambda *args: None, emit_thinking=lambda *args, **kwargs: None), .4)
    assert not runner.retry_windows


@pytest.mark.asyncio
async def test_budget_and_duration_survive_next_turn(tmp_path):
    """前面明确报过旧预算，后面改成新值，不能因下一轮普通确认又恢复历史金额。"""
    session = archived([])
    session.messages[0].content += "，总预算3000元"
    store = JsonPlanStore(tmp_path / "plans.json")
    store.save(session)
    first = question("座位")
    first.itinerary = [day(1), day(2)]
    final = first.model_copy(update={"stage": "final_confirmation"})
    service = service_for(store, first, final)
    updated = await send(service, session.id, "改成两天，预算1800元")
    assert updated.trip_request.budget_cny == 1800
    done = await send(service, session.id, answer("靠窗", "座位"))
    assert done.stage == "completed" and done.result.budget.budget_cny == 1800
    assert len(done.result.itinerary.days) == 2


@pytest.mark.asyncio
async def test_city_without_special_guide_gets_concrete_correction(tmp_path):
    """同样的故障在非乐园目的地也要修正，不能依赖景区专属上下文。"""
    wrong = draft(valid=True)
    wrong.itinerary.append(day(2))
    from travel_agent.models import TripRequest
    wrong.extracted_request = TripRequest(origin="上海", destination="杭州", days=1, budget_cny=3000)
    corrected = wrong.model_copy(update={"stage": "final_confirmation",
        "extracted_request": wrong.extracted_request.model_copy(update={"days": 2, "budget_cny": 1800})})
    model = ScriptedPlanner(wrong, corrected)
    service, sid = checkpoint(tmp_path, model)
    state = await send(service, sid, "改成两天，预算改为1800元")
    assert state.stage == "completed" and len(model.calls) == 2
    instruction = model.calls[1]["agent_loop"]["instruction"]
    assert "2 天" in instruction and "1800 元" in instruction


@pytest.mark.asyncio
async def test_repeated_manual_timeout_has_no_more_retry_windows():
    """超时后只允许替换一次模型调用。第二次失败不能不断产生新令牌。"""
    started = asyncio.Event()

    class Hung:
        calls = 0

        async def decide(self, **kwargs):
            self.calls += 1
            await asyncio.Event().wait()

        async def decide_fallback(self, **kwargs):
            started.set()
            await asyncio.Event().wait()

    client = Hung()
    runner = ModelRunner(model_client=client, timeout_seconds=.05, progress_interval_seconds=.01)
    session = AgentSession()
    task = asyncio.create_task(runner.decide(session=session, stage="plan_draft", payload={},
        emit=lambda *args: None, emit_thinking=lambda *args, **kwargs: None))
    await asyncio.wait_for(started.wait(), 1)
    token, _ = runner.retry_windows[session.id]
    assert runner.retry(session.id, token) and not runner.retry(session.id, token)
    with pytest.raises(ModelDecisionTimeoutError, match="重试"):
        await asyncio.wait_for(task, 1)
    assert client.calls == 2 and not runner.retry_windows


@pytest.mark.asyncio
async def test_changed_date_is_progress_even_if_duration_stays_same(tmp_path):
    """同一阶段改期后允许重新选车次，不能把相同天数当成用户没改要求。"""
    service, sid = checkpoint(tmp_path, ScriptedPlanner(question("座位"), question("座位")))
    first = await send(service, sid, answer("2026-12-26 上午 - 2026-12-26 下午", "出行时间"))
    second = await send(service, sid, answer("2026-12-27 上午 - 2026-12-27 下午", "出行时间"))
    assert first.pending_decision and second.pending_decision
    assert second.pending_decision.id != first.pending_decision.id


@pytest.mark.asyncio
async def test_changed_options_cannot_restart_same_question_forever(tmp_path):
    """每次只改推荐措辞、用户已经反复作答，第四轮交还输入框。"""
    proposals = [question("座位") for _ in range(4)]
    for i, proposal in enumerate(proposals):
        proposal.decision_items[0].options.append(f"优先第{i+1}排")
    service, sid = checkpoint(tmp_path, ScriptedPlanner(*proposals))
    for i in range(4):
        current = await send(service, sid, "继续" if not i else answer("靠窗", "座位"))
        if i < 3:
            assert current.pending_decision
    assert current.stage == "error" and not current.pending_decision
