"""比价工作台。服务端只执行白名单策略，客户端只能提交本次结果与用户输入，不能执行表达式。"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from pydantic import BaseModel, Field

from travel_agent.map_models import DriveLeg

from .models import Kind, Name, Offer, Results


class Spec(BaseModel):
    key: str
    title: str
    group: str
    hint: str
    example: str = ""
    kinds: list[Kind]


class Step(BaseModel):
    key: Name
    value: str = Field(default="", max_length=320)


class Journey(BaseModel):
    """每条记录只包含同一酒店出发的路线。"""

    id: Name
    legs: list[DriveLeg] = Field(min_length=1, max_length=4)


class Review(BaseModel):
    journeys: list[Journey] = Field(default_factory=list, max_length=3)
    source: Results
    steps: list[Step] = Field(min_length=1, max_length=15)
    related: list[Results] = Field(default_factory=list, max_length=4)
    chosen: list[Name] = Field(default_factory=list, max_length=20)
    preferences: list[Name] = Field(default_factory=list, max_length=20)
    rejected: list[Name] = Field(default_factory=list, max_length=30)


class Line(BaseModel):
    id: str
    notes: list[str] = Field(default_factory=list)


class View(BaseModel):
    lines: list[Line]
    summary: list[str]
    draft: str = ""


@dataclass
class Rule:
    spec: Spec
    apply: Callable[["Board"], None]


def registry(group: str, kinds: list[Kind]):
    """同组的适用产品与名称共享。每条规则只维护一次函数绑定，防止条件名和处理器错位。"""

    def bind(
        key: str, title: str, hint: str, example: str, apply: Callable[["Board"], None]
    ) -> Rule:
        return Rule(
            Spec(
                key=key,
                title=title,
                hint=hint,
                example=example,
                group=group,
                kinds=kinds,
            ),
            apply,
        )

    return bind


def number(text: str, lo: float = 0, hi: float = 10000000) -> float:
    """数值输入统一限制范围并拒绝 NaN、无穷大及科学计数法。"""
    if (
        not re.fullmatch(r"-?\d{1,9}(?:\.\d{1,6})?", text.strip())
        or not lo <= float(text) <= hi
    ):
        raise ValueError(f"请输入 {lo} 至 {hi} 之间的数字。")
    return float(text)


def money(n: float | None) -> str:
    """内部以分运算，人民币金额只在展示时格式化。"""
    return "待核实" if n is None else "¥" + f"{n / 100:.2f}".rstrip("0").rstrip(".")


def minutes(v: int | None) -> str:
    return "时长待核实" if v is None else f"{v // 60}小时{v % 60}分"


def amount(text: str) -> int:
    number(text)
    if "." in text and len(text.split(".")[1]) > 2:
        raise ValueError("金额最多保留两位小数。")
    return int(Decimal(text) * 100)


def words(v: str) -> list[str]:
    return list(
        dict.fromkeys(s.strip() for s in re.split("[，,、；;]", v) if s.strip())
    )


class Board:
    """每次从原始报价重算，撤销条件不反向修改报价。筛选、排序和逐项注释可以组合。"""

    def __init__(self, r: Review):
        self.r = r
        self.q = r.source.query
        self.all = r.source.offers
        self.rows = self.all[:]
        self.notes = {o.id: [] for o in self.all}
        self.messages: list[str] = []
        self.v = ""
        self.draft = ""

    def note(self, o: Offer, s: str):
        if s:
            self.notes[o.id].append(s)

    def say(self, text: str):
        self.messages.append(text)

    def show(self, formatter: Callable[[Offer], str]):
        for item in self.rows:
            self.note(item, formatter(item))

    def keep(self, predicate: Callable[[Offer], bool]):
        self.rows = [item for item in self.rows if predicate(item)]

    def priced(self) -> list[Offer]:
        return [
            o
            for o in self.rows
            if o.total is not None
            and not o.mismatch
            and o.availability not in {"UNAVAILABLE", "SOLD_OUT", "售罄"}
        ]

    def rank(self, key: Callable[[Offer], float | None], reverse: bool = False):
        """未知值稳定放到最后，不以缺价充当免费。"""
        self.rows.sort(
            key=lambda o: (key(o) is None, (key(o) or 0) * (-1 if reverse else 1))
        )

    def selected(self) -> list[Offer]:
        return [o for o in self.rows if o.id in self.r.chosen]

    def fields(self, n: int) -> list[str]:
        values = [v.strip() for v in re.split("[|｜]", self.v)]
        if len(values) != n or not all(values):
            raise ValueError("请按示例填写，用竖线分隔。")
        return values

    def run(self, rules: list[Rule]) -> View:
        available = {r.spec.key: r for r in rules if self.q.kind in r.spec.kinds}
        for step in self.r.steps:
            rule = available.get(step.key)
            if not rule:
                raise ValueError("条件已变更，请重新选择。")
            self.v = step.value.strip()
            if rule.spec.example and not self.v:
                raise ValueError("请补充条件。")
            rule.apply(self)
        return View(
            lines=[Line(id=o.id, notes=self.notes[o.id]) for o in self.rows],
            summary=self.messages,
            draft=self.draft,
        )
