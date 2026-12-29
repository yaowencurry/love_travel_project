"""只在用户明确提出同路线对比时查询另一交通方式。两个请求共用限速，不将两个票价合并。"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from dataclasses import dataclass, field

from ..harness.models import Check
from .compare import money
from .models import Offer, Results
from .planning import Intent, SearchError, lookup


@dataclass
class Pair:
    text: str
    primary: Results | None = None
    other: Results | None = None
    errors: list[str] = field(default_factory=list)
    checks: list[Check] = field(default_factory=list)

    def note(self, key: str, title: str, detail: str):
        self.checks.append(Check(key=key, title=title, detail=detail[:600], level="notice"))

    @property
    def rows(self) -> list[Offer]:
        """仅比较相同路线、成人、查询日期且公开有价的商品。"""
        return [
            o
            for group in (self.primary, self.other)
            if group
            for o in group.offers
            if o.kind == group.query.kind
            and o.total is not None
            and not o.mismatch
            and o.availability.upper() not in {"UNAVAILABLE", "SOLD_OUT", "售罄"}
        ]

    def compare(self):
        from ..harness.catalog import comparisons

        for rule in comparisons:
            rule(self)

    def summary(self) -> str:
        parts = []
        for kind, label in (("train", "列车"), ("flight", "航班")):
            rows = [o for o in self.rows if o.kind == kind]
            if rows:
                row = min(rows, key=lambda o: o.total)
                parts.append(f"{label} {row.title} {money(row.total)}（{row.basis}）")
        return "；".join(parts)


Comparison = Callable[[Pair], None]


def two_modes(p: Pair):
    """仅按各组可核实的最低参考价展示，说明未计入的交通段。"""
    if p.primary and p.other and p.summary():
        p.note("two_modes", "火车与飞机分别核价", p.summary() + "，分别比较，不含市内接驳。")


async def compare_modes(text: str, intent: Intent) -> Pair | None:
    """每次由用户当轮原话重新授权两条查询，不能由模型补充未提及的线路。"""
    if intent.kind == "hotel" or not re.search(
        r"(?:比较|对比|同时查)(?:火车|列车|高铁)(?:和|与|及)(?:飞机|航班|机票)", text
    ):
        return None
    if re.search(r"别|不要|不用|不想|仅查|只查|不查|无需查|禁止", text):
        raise SearchError("出行方式存在限制，请明确要查询的单一交通方式。")
    # 两种方式必须都满足原始授权条件。请求的句子中“飞机”与“火车”均是明确品类。
    main = intent
    alt = intent.model_copy(
        update={"kind": "train" if intent.kind == "flight" else "flight", "cabin": "Y", "nonstop": False}
    )

    async def read(q: Intent) -> Results | None:
        try:
            return await lookup(text, q)
        except SearchError:
            return None

    a, b = await asyncio.gather(read(main), read(alt))
    # 联合查询与单独查询遵循同一份本次偏好，已排除的候选不能从另一交通方式回流。
    from ..coach.context import current_hints

    hints = current_hints.get()

    def eligible(value: Results | None) -> Results | None:
        if not value or not hints:
            return value
        return value.model_copy(update={"offers": [o for o in value.offers if o.title not in hints.avoid]})

    pair = Pair(
        text, eligible(a), eligible(b), [q.kind for q, result in ((main, a), (alt, b)) if result is None]
    )
    pair.compare()
    if not pair.primary:
        raise SearchError("未取得主方案报价，请分开核实。")
    return pair
