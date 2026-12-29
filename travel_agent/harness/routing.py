"""共享的只读报价工作区。工具先在候选副本上执行，再把筛选结果提供给模型和页面。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from travel_agent.deals.models import Offer, Results
from travel_agent.harness.models import Check

from .planner import Planner


@dataclass
class Work:
    text: str
    source: Results
    checks: list[Check] = field(default_factory=list)
    plan: bool = False
    planner: Planner = field(init=False)
    rows: list[Offer] = field(init=False)

    def __post_init__(self):
        self.planner = Planner(self.source.query)
        self.rows = self.source.offers[:]

    def note(self, key: str, title: str, detail: str):
        self.checks.append(Check(key=key, title=title, detail=detail[:600], level="checked"))

    def select(self, key: str, title: str, detail: str, predicate: Callable[[Offer], bool]):
        """显式硬条件不能因无匹配而被自动放宽。"""
        previous = len(self.rows)
        self.rows = [o for o in self.rows if predicate(o)]
        self.note(key, title, f"{detail}，保留 {len(self.rows)}/{previous} 项。")

    def result(self) -> Results:
        return self.source.model_copy(update={"offers": self.rows})


Action = Callable[[Work], None]


def route(text: str, source: Results) -> Work:
    """同一份原始工具结果按声明顺序执行，无二次联网。不将用户原文作为工具参数。"""
    from .catalog import actions

    work = Work(text, source)
    for action in actions:
        action(work)
    work.checks.extend(work.planner.run(work.rows))
    return work
