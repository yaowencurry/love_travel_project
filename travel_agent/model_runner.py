from __future__ import annotations

import asyncio
from uuid import uuid4
from collections.abc import Callable

from travel_agent.agent_models import AgentSession, AgentStage, ModelDecision
from travel_agent.reasoning_stream import ReasoningDelta, publish_reasoning
from travel_agent.planning_control import pause_point
from .run_metrics import phase


class ModelDecisionTimeoutError(TimeoutError):
    pass


class ModelRunner:
    def __init__(self, *, model_client, timeout_seconds: float, progress_interval_seconds: float) -> None:
        self.retry_windows: dict[str, tuple[str, asyncio.Event]] = {}
        self.model_client = model_client
        self.timeout_seconds = timeout_seconds
        self.progress_interval_seconds = progress_interval_seconds

    async def decide(
        self,
        *,
        session: AgentSession,
        stage: AgentStage,
        payload: dict,
        emit: Callable[[AgentSession, str, dict], None],
        emit_thinking: Callable[..., None],
    ) -> ModelDecision:
        def send_chunk(delta: ReasoningDelta) -> None:
            # 与已有进度事件共用会话订阅和回放；独立事件避免心跳覆盖思考内容。
            emit(session, "agent.reasoning", {"stage": stage, **delta.model_dump()})

        # 每次模型步骤最多执行初次请求和一次手动重试。复用同一份上下文，不重跑工具。
        for attempt in range(2):
            started_at = asyncio.get_running_loop().time()

            async def run_step() -> ModelDecision:
                # 同一步的正文、校验修复和独立审核共享一个时限，不能另给审核完整一轮时间。
                with phase("model_step", until=started_at + self.timeout_seconds):
                    return await self.model_client.decide(stage=stage, payload=payload)

            with publish_reasoning(send_chunk):
                task = asyncio.create_task(run_step())
            tick = 0
            try:
                while not task.done():
                    remaining = self.timeout_seconds - (asyncio.get_running_loop().time() - started_at)
                    done, _ = await asyncio.wait((task,), timeout=min(self.progress_interval_seconds, max(0, remaining)))
                    if done:
                        return await task
                    tick += 1
                    if asyncio.get_running_loop().time() - started_at >= self.timeout_seconds:
                        break
                    emit(session, "agent.progress", self._progress_payload(stage, tick))
                if task.done():
                    return await task
            finally:
                if not task.done():
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
            # 原请求超时也不能在暂停期间自动开启备用调用或重试。
            await pause_point()
            if attempt:
                raise ModelDecisionTimeoutError("重试后仍未收到模型回复，请稍后再试。")
            result = await self._fallback_or_raise(session=session, stage=stage, payload=payload,
                                                   emit_thinking=emit_thinking, emit=emit)
            if result is not None:
                return result

    async def _fallback_or_raise(
        self,
        *,
        session: AgentSession,
        stage: AgentStage,
        payload: dict,
        emit_thinking: Callable[..., None],
        emit: Callable[..., None],
    ) -> ModelDecision | None:
        # 包装客户端可能实现了备用方法却没有配置备用服务，此时不发布虚假的切换进度。
        if not hasattr(self.model_client, "decide_fallback") or not getattr(self.model_client, "has_fallback", True):
            raise ModelDecisionTimeoutError("模型调用超时，请稍后重试或缩短输入。")
        emit_thinking(
            session,
            stage=stage,
            phase="model_fallback",
            title="切换备用模型",
            summary="主模型超时，已把当前阶段上下文、已确认时间和工具结果转交备用模型。",
            evidence=["当前 payload", "历史消息", "已回答决策", "工具结果"],
            status="degraded",
        )
        # 备用调用也有独立截止时间。超时或手动重试后释放令牌，避免旧页面重复唤起。
        token, retry = uuid4().hex, asyncio.Event()
        self.retry_windows[session.id] = (token, retry)
        emit(session, "agent.progress", {**self._progress_payload(stage, 0), "retry_id": token,
             "message": "模型响应超时，正在等待备用模型。已有草案可继续查看。"})
        fallback = asyncio.create_task(self.model_client.decide_fallback(stage=stage, payload=payload))
        signal = asyncio.create_task(retry.wait())
        try:
            done, _ = await asyncio.wait((signal, fallback), timeout=self.timeout_seconds,
                                         return_when=asyncio.FIRST_COMPLETED)
            if not done:
                raise ModelDecisionTimeoutError("备用模型也已超时，请稍后再试。")
            if fallback in done:
                return await fallback
            fallback.cancel()
            emit(session, "agent.progress", {**self._progress_payload(stage, 0), "message": "正在重试当前模型步骤。"})
            return None
        finally:
            if self.retry_windows.get(session.id) == (token, retry):
                self.retry_windows.pop(session.id)
            fallback.cancel()
            signal.cancel()
            await asyncio.gather(fallback, signal, return_exceptions=True)

    def retry(self, session_id: str, token: str) -> bool:
        """一次性令牌隔离过期页面和连续点击，不允许上一阶段的按钮重启下一阶段。"""
        window = self.retry_windows.get(session_id)
        if not window or window[0] != token or window[1].is_set():
            return False
        window[1].set()
        return True

    @staticmethod
    def _progress_payload(stage: AgentStage, tick: int) -> dict:
        return {
            "stage": stage,
            "status": "running",
            "message": "模型正在生成结构化方案，完成后会继续推送结果。",
            "tick": tick,
        }
