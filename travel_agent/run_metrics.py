"""只在本地评测启用。记录耗时和固定原因码，绝不采集对话、凭据、模型输出或工具正文。"""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from time import monotonic


@dataclass
class Measurements:
    """每个任务一份，子协程继承上下文，互不串写。"""
    start: float = field(default_factory=monotonic)
    phases: list[dict[str, str | float]] = field(default_factory=list)
    rules: dict[str, int] = field(default_factory=dict)
    first_answer: float | None = None


current: ContextVar[Measurements | None] = ContextVar("eval_metrics", default=None)
deadline: ContextVar[float | None] = ContextVar("model_deadline", default=None)


def count(key: str) -> None:
    """键来自服务代码，不能把模型给出的任意文本作为统计维度。"""
    metrics = current.get()
    if metrics is not None:
        metrics.rules[key] = metrics.rules.get(key, 0) + 1


def answer_published() -> None:
    """记录服务发出第一条助手消息的耗时，和页面收到、展示时间分开。"""
    metrics = current.get()
    if metrics and metrics.first_answer is None:
        metrics.first_answer = round(monotonic() - metrics.start, 3)


@contextmanager
def phase(name: str, *, until: float | None = None):
    """规划、结构纠错和证据复核共用实际截止时间，取消时也记录已经耗费的时间。"""
    start = monotonic()
    token = deadline.set(until) if until is not None else None
    status = "ok"
    try:
        yield
    except BaseException as exc:
        status = type(exc).__name__
        raise
    finally:
        if token is not None:
            deadline.reset(token)
        if metrics := current.get():
            metrics.phases.append({"phase": name, "seconds": round(monotonic() - start, 3), "status": status})


def remaining() -> float | None:
    """使用与 asyncio.timeout_at 相同的单调时钟。无共享时限的调用不虚构可用秒数。"""
    limit = deadline.get()
    return None if limit is None else round(max(0, limit - asyncio.get_running_loop().time()), 3)
