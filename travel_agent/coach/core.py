"""操作描述和持久化指令集中定义。提交前由 Pydantic 二次校验，防止半写入。"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from .models import Command, Profile, Result, Trip


class Spec(BaseModel):
    key: str
    area: str
    title: str
    goal: str
    sample: str


@dataclass(frozen=True)
class Action:
    spec: Spec
    apply: Callable[[Command], Result]


def result(
    c: Command,
    message: str,
    action: Literal[
        "save", "create", "switch", "delete", "close", "rename", "read"
    ] = "save",
) -> Result:
    return Result(
        message=message,
        profile=Profile.model_validate(c.profile.model_dump()),
        trip=Trip.model_validate(c.trip.model_dump()),
        action=action,
    )


def require(c: Command) -> Profile:
    if not c.profile.name:
        raise ValueError("请先创建本机档案，或打开已有档案。")
    return c.profile


def split(text: str, count: int = 1) -> list[str]:
    """示例采用竖线分栏，允许手机输入的全角符号。"""
    values = [v.strip() for v in re.split(r"[|｜]", text)]
    if len(values) < count or any(not v or len(v) > 180 for v in values):
        raise ValueError("请按输入示例补齐内容，每栏不超过 180 字。")
    return values


def terms(value: str) -> list[str]:
    return list(
        dict.fromkeys(x.strip() for x in re.split(r"[,，、;；]", value) if x.strip())
    )


def name(c: Command) -> str:
    text = c.value.strip()
    if not re.fullmatch(r"[\w一-龥· -]{1,24}", text):
        raise ValueError("档案名限 1 至 24 个文字、数字或短横线。")
    return text
