"""暂停、进程恢复和草案复核的回归。所有文件与模型都只在测试目录中。"""
import asyncio

import pytest

from tests.test_planning_loop import LocalResearch, ScriptedPlanner, checkpoint, draft
from travel_agent.agent import AgentService
from travel_agent.agent_models import AgentSession, ChatMessage, MealRecommendation
from travel_agent.draft_review import draft_issues
from travel_agent.plan_store import JsonPlanStore
from travel_agent.planning_lifecycle import interrupted


@pytest.mark.asyncio
async def test_interruption_is_idempotent_and_never_confirms(tmp_path):
    # 进程退出时只留下用户要求和阶段；两个标签先后订阅不得发起两次模型请求。
    store = JsonPlanStore(tmp_path / "resume.json")
    session = AgentSession(stage="final_confirmation", messages=[ChatMessage(role="user", content="改为散步")])
    store.save(session)
    model = ScriptedPlanner(draft(valid=True, stage="final_confirmation"))
    service = AgentService(plan_store=store, model_client=model, research_provider=LocalResearch(),
                           xhs_research_provider=LocalResearch())
    for _ in range(2):
        stream = service.subscribe(session.id)
        assert (await anext(stream)).event == "agent.decision_required"
        await stream.aclose()
    saved = store.get(session.id).session
    assert saved.stage == "plan_draft" and saved.result is None and not model.calls
    assert len(saved.events) == 1 and not interrupted(saved, [])
    await service.add_message(saved.id, message="按原要求重新规划", decision_id=saved.pending_decision.id)
    await service.wait_for_idle()
    assert len(model.calls) == 1 and service.get_session(saved.id).pending_decision
    assert service.get_session(saved.id).result is None


@pytest.mark.asyncio
async def test_old_pause_cannot_cancel_new_work(tmp_path):
    # 通过真实调度器启动任务，暂停保留协程，过期消息和过期令牌都不得切换状态。
    model = ScriptedPlanner(draft(valid=True, stage="final_confirmation"))
    service, sid = checkpoint(tmp_path, model)
    session = await service.add_message(sid, message="新要求")
    message_id = session.messages[-1].id
    task = next(iter(service.tasks[sid]))
    with pytest.raises(ValueError):
        service.pause_planning(sid, "stale")
    paused = service.pause_planning(sid, message_id)
    await asyncio.sleep(0)
    assert not task.cancelling() and not task.done() and not model.calls
    with pytest.raises(ValueError):
        service.pause_planning(sid, message_id)
    resumed = service.resume_planning(sid, paused.data["token"])
    with pytest.raises(ValueError):
        service.resume_planning(sid, paused.data["token"])
    # 同一个事件循环内连续恢复又暂停，已唤醒的协程也要重新检查状态。
    second = service.pause_planning(sid, message_id, resumed.data["token"])
    await asyncio.sleep(0)
    assert not model.calls
    with pytest.raises(ValueError):
        service.resume_planning(sid, paused.data["token"])
    service.resume_planning(sid, second.data["token"])
    await asyncio.wait_for(task, timeout=3)
    assert len(model.calls) == 1 and service.get_session(sid).result


@pytest.mark.asyncio
async def test_pause_between_observation_and_refinement(tmp_path):
    """工具在暂停期间返回，复核必须等到恢复后再开始；已用的工具和首轮模型都只执行一次。"""
    started, release, returned = asyncio.Event(), asyncio.Event(), asyncio.Event()

    class Research(LocalResearch):
        async def search(self, request):
            started.set()
            await release.wait()
            result = await super().search(request)
            returned.set()
            return result

    model = ScriptedPlanner(draft(tool="travel_references"), draft(valid=True, stage="final_confirmation"))
    service, sid = checkpoint(tmp_path, model)
    provider = service.context_builder.research_provider = Research()
    initial = await service.add_message(sid, message="慢一点")
    await asyncio.wait_for(started.wait(), 3)
    pause = service.pause_planning(sid, initial.messages[-1].id)
    release.set()
    await asyncio.wait_for(returned.wait(), 3)
    await asyncio.sleep(.03)
    saved = service.plan_store.get(sid).session
    assert saved.events[-1] == pause and saved.pending_decision is None
    assert service.get_session(sid).events == saved.events and len(model.calls) == 1
    service.resume_planning(sid, pause.data["token"])
    await asyncio.wait_for(service.wait_for_idle(), 3)
    result = service.get_session(sid)
    assert provider.targets == ["杭州"] and len(model.calls) == 2
    assert model.calls[1]["travel_references"][0]["title"] == "西湖"
    assert sum(e.event == "agent.stage" for e in result.events) == 1
    assert result.result and len([m for m in result.messages if m.role == "user"]) == 1


@pytest.mark.asyncio
async def test_pause_during_model_preserves_result_and_isolates_changes(tmp_path):
    """暂停中的模型结果不能发布，也不能在用户主动改要求后覆盖新结果。"""
    entered, release, finished = asyncio.Event(), asyncio.Event(), asyncio.Event()

    class SlowModel(ScriptedPlanner):
        async def decide(self, **kwargs):
            decision = await super().decide(**kwargs)
            if len(self.calls) == 1:
                entered.set()
                await release.wait()
                finished.set()
            return decision

    model = SlowModel(draft(tool="travel_references"), draft(valid=True, stage="final_confirmation"))
    service, sid = checkpoint(tmp_path, model)
    service.progress_interval_seconds = .005
    first = await service.add_message(sid, message="慢一点")
    await asyncio.wait_for(entered.wait(), 3)
    paused = service.pause_planning(sid, first.messages[-1].id)
    await asyncio.sleep(.02)
    release.set()
    await asyncio.wait_for(finished.wait(), 3)
    await asyncio.sleep(.02)
    assert service.get_session(sid).events[-1] == paused
    assert not service.context_builder.research_provider.targets
    await service.add_message(sid, message="这次改为快走")
    with pytest.raises(ValueError):
        service.resume_planning(sid, paused.data["token"])
    await asyncio.wait_for(service.wait_for_idle(), 3)
    assert not service.context_builder.research_provider.targets
    assert len(model.calls) == 2 and service.get_session(sid).result


def test_review_distinguishes_partial_update_from_invalid_day():
    assert draft_issues(draft()) == []
    proposal = draft(valid=True)
    assert draft_issues(proposal) == []
    proposal.meal_recommendations.append(MealRecommendation(
        day=2, meal_type="lunch", name="面馆", area="湖边", why_fit="顺路"))
    assert "用餐" in draft_issues(proposal)[0].action
    proposal.meal_recommendations.clear()
    proposal.itinerary.append(proposal.itinerary[0].model_copy(update={"day": 2}))
    assert "重复" in draft_issues(proposal)[0].action
    # 必须整天完全相同才要求复核，不误伤每天从同一住处出发的情况。
    proposal.itinerary[1].afternoon = "坐船"
    assert draft_issues(proposal) == []


@pytest.mark.asyncio
async def test_resume_reuses_finished_model_and_retries_failed_save(tmp_path, monkeypatch):
    """模型在暂停中返回，恢复写盘失败仍能重试原令牌，且只交付一次。"""
    entered, release, returned = asyncio.Event(), asyncio.Event(), asyncio.Event()

    class WaitingModel(ScriptedPlanner):
        async def decide(self, **kwargs):
            decision = await super().decide(**kwargs)
            entered.set()
            await release.wait()
            returned.set()
            return decision

    model = WaitingModel(draft(valid=True, stage="final_confirmation"))
    service, sid = checkpoint(tmp_path, model)
    first = await service.add_message(sid, message="慢一点")
    await asyncio.wait_for(entered.wait(), 3)
    start = next(e for e in service.get_session(sid).events if e.event == "agent.stage")
    paused = service.pause_planning(sid, first.messages[-1].id, start.data["control_id"])
    release.set()
    await asyncio.wait_for(returned.wait(), 3)
    await asyncio.sleep(.02)
    with monkeypatch.context() as patch:
        def broken_save(session):
            raise OSError("模拟临时写入失败")
        patch.setattr(service.plan_store, "save", broken_save)
        with pytest.raises(OSError):
            service.resume_planning(sid, paused.data["token"])
    assert service.get_session(sid).events[-1] == paused
    service.resume_planning(sid, paused.data["token"])
    with pytest.raises(ValueError):
        service.pause_planning(sid, first.messages[-1].id, start.data["control_id"])
    await asyncio.wait_for(service.wait_for_idle(), 3)
    saved = service.plan_store.get(sid).session
    assert len(model.calls) == 1 and saved.result and not saved.result.bookings
    assert [e.data["state"] for e in saved.events if e.event == "agent.control"] == ["paused", "running"]
    assert sum(e.event == "agent.completed" for e in saved.events) == 1
