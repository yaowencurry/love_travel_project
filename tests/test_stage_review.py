"""覆盖无需复核、真实缺口、草案先于复核以及一次性重试。"""
import asyncio

import pytest

from travel_agent.agent_loop import AgentLoopRefiner
from travel_agent.agent_models import AgentSession, ModelDecision
from travel_agent.model_runner import ModelRunner
from travel_agent.models import DayPlan, NoteCitation


@pytest.mark.asyncio
async def test_checked_draft_is_available_before_refinement():
    day = DayPlan(day=1, title="余村", morning="游览", afternoon="返杭", evening="")
    decision = ModelDecision(stage="plan_draft", summary="一日游", message="草案", itinerary=[day])
    policy = AgentLoopRefiner()
    payload = {"resolved_request": {"days": 1}, "candidate_plans": [{"id": "a"}]}
    assert not policy.review_issues("plan_draft", payload, decision)
    day.citations = [NoteCitation(note_id="unknown", quote="未经核对")]
    blocks = []
    async def review(review_payload):
        assert blocks and not blocks[0].payload["itinerary"][0].get("citations")
        assert "笔记引文" in review_payload["agent_loop"]["instruction"]
        return decision
    await policy.refine(session=AgentSession(), stage="plan_draft", payload=payload, decision=decision,
                        decide=review, emit_thinking=lambda *a, **k: None, emit_block=lambda _, b: blocks.append(b))


@pytest.mark.asyncio
async def test_retry_only_replaces_timed_out_model_step():
    fallback_started = asyncio.Event()
    calls = []
    payload = {"note_sources": ["已读笔记"]}
    class Model:
        async def decide(self, **args):
            calls.append(args["payload"])
            if len(calls) == 1:
                await asyncio.Event().wait()
            return ModelDecision(stage="plan_draft", summary="恢复", message="完成")
        async def decide_fallback(self, **args):
            fallback_started.set()
            await asyncio.Event().wait()
    session = AgentSession()
    runner = ModelRunner(model_client=Model(), timeout_seconds=.02, progress_interval_seconds=.01)
    task = asyncio.create_task(runner.decide(session=session, stage="plan_draft", payload=payload,
                                             emit=lambda *a: None, emit_thinking=lambda *a, **k: None))
    await asyncio.wait_for(fallback_started.wait(), 1)
    key = runner.retry_windows[session.id][0]
    assert not runner.retry("other", key) and runner.retry(session.id, key)
    assert not runner.retry(session.id, key)
    assert (await asyncio.wait_for(task, 1)).summary == "恢复"
    assert calls == [payload, payload] and not runner.retry(session.id, key)
