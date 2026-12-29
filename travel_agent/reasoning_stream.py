"""把 DeepSeek 显式返回的思考字段转成有界的 SSE 增量，和最终决策 JSON 分开。"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from time import monotonic
from typing import TYPE_CHECKING, Literal
from uuid import uuid4

from pydantic import BaseModel

if TYPE_CHECKING:
    from openai import AsyncStream
    from openai.types.chat import ChatCompletionChunk


class ReasoningDelta(BaseModel):
    """一次请求一个 ID，修正重试和同一阶段的多轮规划分别展示。"""

    run_id: str
    text: str
    state: Literal["streaming", "finished", "truncated"]


# 客户端由多个会话共享。任务创建时复制上下文，避免在共享客户端上保存当前用户的回调。
_sink: ContextVar[Callable[[ReasoningDelta], None] | None] = ContextVar("reasoning_sink", default=None)


@contextmanager
def publish_reasoning(callback: Callable[[ReasoningDelta], None]) -> Iterator[None]:
    """只在本次规划任务中启用推送，退出后恢复上层任务的上下文。"""
    token = _sink.set(callback)
    try:
        yield
    finally:
        _sink.reset(token)


async def read_decision_stream(stream: AsyncStream[ChatCompletionChunk]) -> str:
    """合并最终答案；思考内容首段立即展示，后续批量发送，避免每个 token 触发渲染。"""
    callback = _sink.get()
    run_id = uuid4().hex
    remaining = 12000
    last_emit = 0.0
    pending: list[str] = []
    answer: list[str] = []
    finished = False

    def flush(state: Literal["streaming", "finished", "truncated"]) -> None:
        nonlocal last_emit, finished
        task = asyncio.current_task()
        if finished or callback is None or (task and task.cancelling()):
            return
        callback(ReasoningDelta(run_id=run_id, text="".join(pending), state=state))
        pending.clear()
        last_emit = monotonic()
        finished = state != "streaming"

    # SDK 的异步上下文负责在超时、用户修改要求或解析异常时释放流连接。
    async with stream:
        async for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            # 只读提供方公开的扩展字段。绝不把最终 JSON、请求正文或整个响应拼进展示文本。
            text = getattr(delta, "reasoning_content", None)
            if callback and not finished and isinstance(text, str) and text:
                pending.append(text[:remaining])
                remaining -= len(pending[-1])
                if not remaining:
                    flush("truncated")
                elif not last_emit or monotonic() - last_emit >= 0.2:
                    flush("streaming")
            if delta.content:
                if pending or last_emit:
                    flush("finished")
                answer.append(delta.content)
    if pending or last_emit:
        flush("finished")
    return "".join(answer)
