"""只复用同一会话、同一查询下的公开攻略与笔记。天气、价格、用户身份及商户证据不缓存。"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
from time import monotonic

from .agent_models import XhsNoteExample
from .research import TravelReference
from .turn_intent import TurnIntent


@dataclass
class Research:
    key: tuple
    through: str
    created: float = field(default_factory=monotonic)
    # None 为尚未查过，空列表为已查无结果。同轮自动推进不反复查询失败的渠道。
    web: list[TravelReference] | None = None
    notes: list[XhsNoteExample] | None = None
    explanation: str = ""


class ResearchCache:
    """短期、限量、仅进程内。改期、换城、撤权、另起行程时整条作废。"""
    def __init__(self) -> None:
        self._entries: OrderedDict[str, Research] = OrderedDict()

    def for_turn(self, sid: str, through: str, intent: TurnIntent, note: str = "") -> Research:
        f = intent.facts
        # 未选目的地的不同搜索范围不能共享同一个空目的地缓存。
        region = intent.destination_choice.region if intent.destination_choice else None
        key = (region, f.destination, f.city, f.days, f.start, f.end, tuple(f.route), intent.note_topic,
               note, intent.access.web, intent.access.notes)
        existing = self._entries.pop(sid, None)
        if not existing or existing.key != key or monotonic() - existing.created > 90:
            existing = Research(key, through)
        elif existing.through != through:
            # 新要求允许沿用相同的成功检索；上一次未查到的资料允许重新尝试。
            existing = Research(key, through) if intent.reset else Research(
                key, through, existing.created, existing.web or None, existing.notes or None,
                existing.explanation if existing.notes else "")
        self._entries[sid] = existing
        if len(self._entries) > 24:
            self._entries.popitem(last=False)
        return existing
