"""在暂停点之后发布工具上下文，避免迟到事件改写新任务。"""
from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from . import plan_view
from .agent_models import AgentSession, AgentStage, DecisionCard, ModelDecision, PlanningTool
from .revision import Published, waiting_for
from .consultation import finish_week_advice
from .context_builder import AgentStageContext
from travel_agent.planning_control import pause_point

if TYPE_CHECKING:
    from .agent import AgentService


async def prepare_context(service: AgentService, session: AgentSession, stage: AgentStage,
                           user_message: str, pending_decision: DecisionCard | None, next_stage: AgentStage | None) -> AgentStageContext:
    """组装本轮工具上下文，通过暂停点后才同步需求、发布事件。"""
    stage_context = await service.context_builder.build(
        session=session,
        stage=stage,
        user_message=user_message,
        pending_decision=pending_decision,
        next_stage=next_stage,
    )
    await pause_point()
    # 已明确的天数、人数和总预算先于模型生效，复核暂停后仍可沿用；其他字段等待模型确认。
    if session.intent and stage_context.resolved_request:
        session.trip_request = stage_context.resolved_request
    elif resolved := stage_context.resolved_request:
        session.trip_request = (session.trip_request.model_copy(update={
            "days": resolved.days, "budget_cny": resolved.budget_cny, "travelers": resolved.travelers,
        }) if session.trip_request else resolved)
    service._emit_events(stage_context.events)
    if stage_context.payload.get("temporal_context") or stage_context.payload.get("holiday_context") or stage_context.payload.get("weather_context"):
        service._emit_block(session, plan_view.environment_block(stage, stage_context.payload))
    if stage_context.payload.get("destination_discovery"):
        service._emit_thinking(session, stage=stage, phase="context", title="比较目的地",
            summary="正在按出行要求比较玩法和限制。", evidence=["本轮要求"], status="running")
        return stage_context
    for block in plan_view.running_blocks_for_stage(stage):
        service._emit_block(session, block)
    service._emit_thinking(
        session,
        stage=stage,
        phase="context",
        title="整理可公开依据",
        summary="已解析目的地、时间天气、节假日风险和可用工具结果。",
        evidence=service.event_publisher.thinking_evidence_from_events(stage_context.events),
        status="completed",
    )
    return stage_context

async def requested_question(service: AgentService, session: AgentSession, stage: AgentStage,
                             message: str, pending: DecisionCard | None) -> ModelDecision | None:
    """在任何工具前读取用户的新输入。等待答复的轮次不会先启动搜索再撤回。"""
    if reader := getattr(service.model_client, "read_budget", None):
        from .semantic_context import prepare_turn
        # 意图读取完成且仍属当前用户消息时才发布分界。自动推进不会重复推送。
        before = session.destination_update
        await prepare_turn(session, pending, reader,
            progress=lambda tick: service._emit(session, "agent.progress", {
                "stage": stage, "status": "running", "message": "正在核对这次的行程要求和预算。", "tick": tick,
            }))
        if session.destination_update and session.destination_update is not before:
            service._emit(session, "agent.destination_changed", session.destination_update.model_dump(mode="json"))
            service._persist(session)
    return waiting_for(session.intent) if message else None


def finish_advice(session: AgentSession, message: str, decision: ModelDecision,
                  context: AgentStageContext, published: Published | None) -> None:
    """假设咨询不能覆盖交付事实。兼容旧版咨询时仍按实际天气覆盖情况作答。"""
    if not session.intent:
        payload = context.payload
        covered = bool((payload.get("temporal_context") or {}).get("forecast_range")
                       and (payload.get("weather_context") or {}).get("days"))
        decision.message = finish_week_advice(message, decision.message, covered)
    elif published and session.intent.mode == "advice" and not session.intent.reset:
        published.restore(session)


async def refine_plan(service: AgentService, session: AgentSession, stage: AgentStage,
                      stage_context: AgentStageContext, decision: ModelDecision) -> ModelDecision:
    """补查与复核只能发布当前任务的事实。取消或改排不允许旧任务提交新快照。"""
    async def observe(tool: PlanningTool) -> None:
        # 只接受本轮上下文解析出的行程。被用户新指令替换的任务不得再发布结果。
        if stage_context.resolved_request is None:
            raise RuntimeError("缺少查询所需的行程信息")
        events = await service.context_builder.observe(session, stage_context.resolved_request, tool, stage_context)
        if not asyncio.current_task().cancelling():
            service._emit_events(events)

    decision = await service.loop_refiner.refine(
        session=session, stage=stage, payload=stage_context.payload, decision=decision,
        decide=lambda payload: service._decide_with_progress(session, stage=stage, payload=payload),
        emit_thinking=service._emit_thinking, observe=observe, emit_block=service._emit_block)
    service.decision_policy.attach_payload_context(decision, stage_context.payload)
    return decision
