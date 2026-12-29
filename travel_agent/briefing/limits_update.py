"""预算与人数修订。只采用明确的全团或每人预算，不把酒店房价和票价当作全程限额。"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..models import TripRequest
from .core import Context, normalize


@dataclass(frozen=True)
class CostLimit:
    value: int
    per_person: bool

    def total(self, people: int) -> int:
        return self.value * (people if self.per_person else 1)


# 以元为单位，拒绝截断小数或大额单位。改为单人预算后按最新同行人数重算。
LIMIT = re.compile(
    r"(?P<type>人均|每人|全团|总)预算\s*(?:改成|改为|调整为|提高到|降到|控制在|是|为|:)?\s*"
    r"(?P<amount>[1-9]\d{0,6})\s*(?:元|块)(?![每/])"
)


def latest_limit(c: Context) -> CostLimit | None:
    for message in reversed(c.messages):
        matches = list(LIMIT.finditer(message))
        if not matches:
            if re.search(r"预算(?:改成|改为|调整为|提高到|降到|控制在)", message):
                return None
            continue
        # 旧金额是比较基准，不应盖过“改为”的新口径。
        revised = [m for m in matches if re.search(r"改成|改为|调整为|提高到|降到|控制在", m[0])]
        if revised:
            matches = revised
        # 同一句同时给两种口径，保留总额，并交给冲突检测展示差异。
        selected = next((m for m in reversed(matches) if m["type"] in ("总", "全团")), matches[-1])
        return CostLimit(int(selected["amount"]), selected["type"] in ("人均", "每人"))
    return None


def total_limit(c: Context) -> int | None:
    """历史总额被人均修改取代后，不能继续用旧总额计算剩余预算。"""
    limit = latest_limit(c)
    if not limit:
        return None
    if limit.per_person:
        return limit.total(c.people) if c.people else None
    return limit.value


def revised_people(request: TripRequest, history: list[str]) -> int:
    """人数可独立变更，不让旧预算解析覆盖模型已经理解的总额。"""
    c = normalize(history)
    # 仅预算上下文、明确人数变更或出行人数可更新订单核算人数，忽略景区容纳人数。
    size = None
    for message in reversed(c.messages):
        current = Context((message,))
        explicit = current.number(r"(?:人数改为|同行改为|改成|共)(\d{1,2})人(?:出行|同行|[。,. ]|$)")
        if explicit or (
            current.people and (LIMIT.search(message) or re.search(r"人(?:出行|同行|出游)", message))
        ):
            size = explicit or current.people
            break
    if not size or not 1 <= size <= 20:
        size = request.travelers
    return size


def revise(request: TripRequest, history: list[str]) -> TripRequest:
    """独立预览的确定性计算，不参与在线对话的金额决策。"""
    size = revised_people(request, history)
    limit = latest_limit(normalize(history))
    amount = limit.total(size) if limit else request.budget_cny
    return request.model_copy(update={"travelers": size, "budget_cny": amount})
