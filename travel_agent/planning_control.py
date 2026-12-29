"""同一服务进程内挂起原规划协程。只归档控制事件，任务和模型凭据始终留在进程内。"""
from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from contextvars import ContextVar, copy_context
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel

from .agent_models import AgentEvent, AgentSession


class ControlState(BaseModel):
    """每次切换都换令牌，防止旧标签页把新的一次暂停误恢复。"""

    state: Literal["paused", "running"]
    token: str


_current: ContextVar[PlanningRun | None] = ContextVar("planning_run", default=None)


async def pause_point() -> None:
    """在两步之间等待。正在执行的工具保留返回值，等待时间不占用下一步的超时额度。"""
    run = _current.get()
    if run is None:
        return
    # Event.set 唤醒到协程真正获得调度之间可能再次暂停，必须重新检查。
    while not run.ready.is_set():
        await run.ready.wait()
    if run.task.cancelling():
        raise asyncio.CancelledError


class PlanningRun:
    """一次阶段任务持有自己的开关。子任务继承当前开关，不与别的行程共享。"""

    def __init__(self, coroutine: Coroutine[object, object, None]):
        self.ready = asyncio.Event()
        self.ready.set()
        self.token = uuid4().hex
        self.buffer: list[AgentEvent] = []
        # 保留用户本次请求的模型及旅行上下文，同时避免污染创建任务的 HTTP 协程。
        context = copy_context()
        context.run(_current.set, self)
        self.task = asyncio.create_task(coroutine, context=context)

    @staticmethod
    def defer(event: AgentEvent) -> bool:
        """暂停时允许原请求收完数据，只积存实际输出。取消后的迟到数据直接丢弃。"""
        run = _current.get()
        if run is None:
            return False
        if run.task.cancelling() or run.task.done():
            return True
        if run.ready.is_set():
            return False
        if event.event != "agent.progress":
            run.buffer.append(event)
        return True

    def change(self, session: AgentSession, *, pause: bool, token: str | None,
               save: Callable[[AgentSession], None], subscribers: list[asyncio.Queue[AgentEvent]]) -> AgentEvent:
        """同一个事件循环内先校验与落盘，再通知订阅者、唤醒任务。写入失败仍能用原令牌重试。"""
        if (self.task.done() or self.task.cancelling() or session.pending_decision
                or self.ready.is_set() != pause or (token is not None and token != self.token)):
            raise ValueError("规划已更新，请查看当前步骤")
        change = ControlState(state="paused" if pause else "running", token=uuid4().hex)
        event = AgentEvent(session_id=session.id, event="agent.control", data=change.model_dump())
        # 先发布暂停期间收到的片段，再切换为运行态。新输出只可能排在恢复事件之后。
        batch = [*self.buffer, event]
        previous = session.updated_at
        session.events.extend(batch)
        session.updated_at = event.created_at
        try:
            save(session)
        except Exception:
            del session.events[-len(batch):]
            session.updated_at = previous
            raise
        self.token = change.token
        self.buffer.clear()
        for item in batch:
            for queue in subscribers:
                queue.put_nowait(item)
        if pause:
            self.ready.clear()
        else:
            self.ready.set()
        return event


class PlanningTasks:
    """仅当前阶段能被暂停。旧阶段可能正在清理，所以等待和取消仍覆盖本会话的全部任务。"""

    def __init__(self) -> None:
        self.current: dict[str, PlanningRun] = {}
        self.tasks: dict[str, set[asyncio.Task[None]]] = {}

    def cancel(self, session: AgentSession) -> None:
        # 同一会话只保留最新要求对应的规划任务。取消与新任务登记之间不 await，
        # 连续两次修改也能按接收顺序替换，其他会话的工具调用不受影响。
        for task in self.tasks.get(session.id, ()):
            if not task.done():
                task.cancel()

    def schedule(self, session: AgentSession, coroutine: Coroutine[object, object, None]) -> None:
        run = self.current[session.id] = PlanningRun(coroutine)
        task = run.task
        tasks = self.tasks.setdefault(session.id, set())
        tasks.add(task)

        def cleanup(done: asyncio.Task[None]) -> None:
            # 自动进入下一阶段或用户改要求时，旧回调不能移除新阶段的暂停开关。
            tasks.discard(done)
            if self.current.get(session.id) is run:
                self.current.pop(session.id)

        task.add_done_callback(cleanup)
