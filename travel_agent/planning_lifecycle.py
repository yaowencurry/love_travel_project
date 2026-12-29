"""规划中断与恢复。只处理当前服务进程拥有的任务，不把浏览器重新连接当作执行授权。"""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterable

from travel_agent.review_questions import RESUME
from travel_agent.agent_loop import PlanningPaused
from travel_agent.agent_models import AgentEvent, AgentSession, DecisionCard


def check_message(session: AgentSession, message_id: str) -> None:
    """旧标签页不能暂停用户刚提交的新要求。任务版本另外由运行中的阶段校验。"""
    latest = next((m.id for m in reversed(session.messages) if m.role == "user"), None)
    if latest != message_id:
        raise ValueError("规划已更新，请查看当前步骤")


def interrupted(session: AgentSession, tasks: Iterable[asyncio.Task]) -> bool:
    """冷启动时只为没有任务、结果或待确认卡的进行中会话提供恢复入口。"""
    return (session.pending_decision is None and session.stage not in {"completed", "error"}
            and session.result is None and any(m.role == "user" for m in session.messages)
            and not any(not task.done() for task in tasks))


def hold_card(session: AgentSession, reason: str) -> DecisionCard:
    """最终确认中断必须退回草案，恢复操作本身不具有订单确认语义。"""
    stage = "plan_draft" if session.stage == "final_confirmation" else session.stage
    pause = PlanningPaused([RESUME])
    return pause.card(stage).model_copy(update={"title": reason})


async def subscribe_events(session: AgentSession,
                           subscribers: list[asyncio.Queue[AgentEvent]]) -> AsyncIterator[AgentEvent]:
    """先注册队列再回放已有事件，保证中途加入的订阅不会丢失新进度。"""
    queue: asyncio.Queue[AgentEvent] = asyncio.Queue()
    subscribers.append(queue)
    try:
        for event in session.events:
            queue.put_nowait(event)
        while True:
            yield await queue.get()
    finally:
        subscribers.remove(queue)
