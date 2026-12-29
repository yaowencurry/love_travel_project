"""规划依据由预览、模型上下文共用。每项有可供用户复核的结论，不包含内部推理或工具凭据。"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field


class Signal(BaseModel):
    section: str
    title: str
    detail: str
    kind: Literal["constraint", "warning", "suggestion", "source"] = "constraint"


class PlanBasis(BaseModel):
    signals: list[Signal] = Field(default_factory=list)


class PreviewInput(BaseModel):
    text: str = Field(min_length=1, max_length=24000)


@dataclass(frozen=True)
class Context:
    """只接收用户发言。跨轮检索优先采用最后一次匹配，明确修改可替换较早信息。"""

    messages: tuple[str, ...]

    @property
    def text(self) -> str:
        return "\n".join(self.messages)

    def last(self, pattern: str) -> tuple[str, ...] | None:
        for message in reversed(self.messages):
            matches = list(re.finditer(pattern, message, re.I))
            if matches:
                # 只判断出现与否的表达式没有捕获组，保留整段命中以区分未匹配。
                return matches[-1].groups("") or (matches[-1].group(),)
        return None

    def number(self, pattern: str) -> int | None:
        found = self.last(pattern)
        return int(found[0]) if found else None

    @property
    def people(self) -> int | None:
        found = self.last(
            r"(?<!\d)(\d{1,2}|[一二两三四五六七八九十])\s*(?:个?人(?!均)|位(?:旅客|成人|同伴|同行))"
        )
        if not found:
            return None
        s = found[0].replace("两", "二")
        count = int(s) if s.isdecimal() else "零一二三四五六七八九十".index(s)
        return count if 1 <= count <= 20 else None


def normalize(messages: list[str]) -> Context:
    """保留换行，移除本地采纳的标记行，避免把工具推算当成新事实再次展开。"""
    chunks = []
    for raw in messages:
        clean = "\n".join(line for line in raw.splitlines() if not line.lstrip().startswith("【规划依据·"))
        if clean.strip():
            chunks.append(unicodedata.normalize("NFKC", clean[-24000:]))
    return Context(tuple(chunks[-16:]))


@dataclass(frozen=True)
class Rule:
    title: str
    fn: Callable[[Context], str | None]
    kind: Literal["constraint", "warning", "suggestion", "source"] = "constraint"
    sample: str = ""


@dataclass(frozen=True)
class Area:
    label: str
    rules: tuple[Rule, ...]


def clock(value: int) -> str:
    """同一当地时区排程，日期跨越显式显示。"""
    shift, t = divmod(value, 1440)
    prefix = f"后{shift}天 " if shift > 0 else f"前{-shift}天 " if shift < 0 else ""
    return prefix + f"{t // 60:02}:{t % 60:02}"


def minute(value: str) -> int:
    h, m = map(int, value.split(":"))
    if not 0 <= h <= 23 or not 0 <= m < 60:
        raise ValueError("时间须为当地 00:00 到 23:59")
    return h * 60 + m
