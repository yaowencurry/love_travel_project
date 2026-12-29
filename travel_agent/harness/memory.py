"""分离归档原文与模型当前所需信息，每次按当前会话重建，不写全局缓存。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from pydantic import BaseModel

from travel_agent.agent_models import ChatMessage

from .models import Check


class Fact(BaseModel):
    """依据只包含允许传入本次请求的文本和来源序号，不能指定工具或授权预订。"""

    key: str
    value: str
    turn: int


@dataclass
class Brief:
    text: str
    messages: list[ChatMessage]
    facts: list[Fact] = field(default_factory=list)
    checks: list[Check] = field(default_factory=list)
    history: list[ChatMessage] = field(init=False)

    def __post_init__(self):
        self.history = self.messages.copy()

    @property
    def users(self) -> list[str]:
        return [m.content for m in self.messages if m.role == "user"]

    def remember(self, key: str, title: str, value: str, turn: int = 0, public: str = ""):
        """核对区仅展示必要结论；不公开档案原文。"""
        if value:
            self.facts.append(Fact(key=key, value=value[:360], turn=turn or len(self.users)))
            self.checks.append(Check(key=key, title=title, detail=(public or value)[:360], level="checked"))

    def saw(self, key: str) -> bool:
        """只从近三条助手消息中获取服务端签发的核对项，不从用户原话猜测历史结果。"""
        import re

        seen = 0
        for message in reversed(self.messages):
            if message.role == "user" and re.search(
                "另开一趟|忽略之前|重新开始旅行|清空上下文|忘掉之前", message.content
            ):
                return False
            if message.role != "assistant":
                continue
            if any(item.key == key for item in message.checks):
                return True
            seen += 1
            if seen >= 3:
                break
        return False

    def latest(self, pattern: str):
        """按用户发言逆序找最后一次明确陈述，排除助手给出的示例。"""
        import re

        for idx, line in reversed(list(enumerate(self.users, 1))):
            matches = list(re.finditer(pattern, line))
            if matches:
                return idx, matches[-1]
        return None

    def limit(self):
        """近端优先，原文仍保留在网页，当前指令另由 user_message 完整传入。"""
        if (
            sum(len(m.content) for m in self.history) <= 4200
            and len(self.history) <= 12
            and all(len(m.content) <= 1600 for m in self.history)
        ):
            return
        rest = 4200
        rows = []
        for message in reversed(self.history[-12:]):
            if not rest:
                break
            size = min(rest, 1600)
            s = message.content
            if len(s) > size:
                if size < 60:
                    break
                s = s[: size // 2] + " … " + s[-(size - size // 2 - 3) :]
            rows.append(message.model_copy(update={"content": s}))
            rest -= len(s)
        self.history = rows[::-1]
        self.remember(
            "history_budget",
            "长对话已压缩",
            f"向模型提供最近 {len(rows)} 条消息的摘要或原文，本次输入完整保留。",
        )


Recall = Callable[[Brief], None]


def compile_brief(text: str, messages: list[ChatMessage]) -> Brief:
    """各项记忆策略仅作用于当前模型输入，不修改归档或浏览器档案。"""
    from .catalog import recalls

    brief = Brief(text, messages)
    for recall in recalls:
        recall(brief)
    return brief
