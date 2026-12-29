"""归档恢复只使用本次会话已经交付的只读结果，沿用原日期和人数。"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from ..deals.models import Results
from .models import Check


@dataclass
class Restore:
    text: str
    archive: list[Results]
    result: Results | None = None
    checks: list[Check] = field(default_factory=list)

    def take(self, key: str, title: str, source: Results, detail: str):
        """不允许旧价获得新时戳。复制后才可筛选；绝不写回归档原件。"""
        if self.result is not None:
            return
        self.result = source.model_copy(deep=True, update={"cached": True})
        self.checks.append(
            Check(key=key, title=title, detail=(detail + "。未重新查价，价格和库存仍需核实。")[:600])
        )


def restore_quotes(state: Restore):
    """只有明确恢复指令才采用原查询，普通修改走新规划。"""
    if re.search("从上次报价继续|接着上次查价|恢复上次报价", state.text):
        state.take("restore_quotes", "从上次报价继续", state.archive[-1], "已恢复本会话最近一次查询")


RestoreRule = Callable[[Restore], None]


def recover(text: str, archive: list[Results]) -> Restore:
    from .catalog import recoveries

    state = Restore(text, archive)
    if not archive or re.search(
        r"改期|重新查|换城市|改成|更改日期|不(?:要|用)?恢复|忽略之前|更新价格", text
    ):
        return state
    for rule in recoveries:
        rule(state)
    return state
