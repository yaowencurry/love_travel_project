"""按当前消息和有效候选重建依赖图，避免跨会话复用上次计算。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from graphlib import TopologicalSorter

from travel_agent.deals.models import Offer, Search

from .models import Check


def clock(value: str) -> datetime | None:
    """工具给当地时间，不擅自添加时区或使用服务器的日期。"""
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def show(value: datetime) -> str:
    return value.strftime("%m-%d %H:%M")


@dataclass(frozen=True)
class Task:
    title: str
    solve: Callable[[Planner], str]
    needs: tuple[str, ...]


@dataclass
class Planner:
    query: Search
    tasks: dict[str, Task] = field(default_factory=dict)
    rows: list[Offer] = field(default_factory=list)
    outputs: dict[str, str] = field(default_factory=dict)

    def add(self, key: str, title: str, solve: Callable[[Planner], str], needs: tuple[str, ...] = ()):
        """任务仅由注册过的本地函数创建，用户内容没有执行权限。"""
        self.tasks[key] = Task(title, solve, needs)

    def each(self, describe: Callable[[Offer], str]) -> str:
        """展示和提示共享一份有界的可追溯计算结果。"""
        return "；".join(f"{row.title} · {value}" for row in self.rows[:3] if (value := describe(row)))

    def run(self, rows: list[Offer]) -> list[Check]:
        """所有硬条件先应用。上游缺少数据时阻断相应分支，独立任务继续。"""
        from travel_agent.coach.context import current_hints

        hints = current_hints.get()
        self.outputs.clear()
        self.rows = [
            o
            for o in rows
            if not o.mismatch
            and o.total is not None
            and o.kind == self.query.kind
            and (not hints or o.title not in hints.avoid)
            and o.availability.upper() not in {"UNAVAILABLE", "SOLD_OUT", "售罄"}
            and (o.kind != "hotel" or o.availability in {"AVAILABLE", "QUOTED"})
        ]
        ordered = TopologicalSorter({k: t.needs for k, t in self.tasks.items()})
        reports = []
        for key in ordered.static_order():
            if key not in self.tasks:
                continue
            task = self.tasks[key]
            missing = any(not self.outputs.get(dep) for dep in task.needs)
            value = task.solve(self) if not missing and self.rows else ""
            self.outputs[key] = value
            detail = value or (
                "前一步缺少依据，暂缓该安排。" if missing else "缺少符合条件的来源，请核实后再安排。"
            )
            reports.append(
                Check(
                    key=key, title=task.title, detail=detail[:600], level="checked" if value else "notice"
                )
            )
        return reports
