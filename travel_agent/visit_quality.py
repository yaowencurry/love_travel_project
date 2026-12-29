"""校验游览计划中的实际落点。只看当天活动，不能拿标题、路过地点或天气城市凑数。"""
from __future__ import annotations

import re

from .activity_semantics import scheduled
from .agent_models import ModelDecision
from .destination_intent import is_area
from .models import DayPlan

# 老适配器没有标注。只拦截明确留给用户自行找地点的空安排，不能因此要求纯休息日硬塞景点。
_PLACEHOLDER = re.compile(
    r"(?:一个|安排|选择|找个|挑个|进行)(?:合适的|主要|轻松的?|短时|亲子|轻量?|室内|户外|附近的?)*"
    r"(?:活动点|活动地点|活动|游览点|景点|地方)|(?:轻活动|景点待定|自行选择景点|就近游玩|"
    r"附近.{0,12}(?:散步|短走|逛逛)|自行安排游览|自行游览|自由游玩)"
)
_GENERIC = re.compile(
    r"^(?:当地|附近|就近|周边|室内|市区|酒店|住处|户外|亲子|一个|主要|随便|某|儿童|附近的)*"
    r"(?:景点|区域|活动点?|地点|游乐场|公园|博物馆|场馆|乐园|游览|休息|散步|自由活动|酒店|餐厅|住宿|返程|市区|步道|景区)$"
)
# 仅给未支持标注的旧回复识别具体名称。新选址任务必须用同一时段可核对的标注。
_NAMED = re.compile(r"[\u3400-\u9fffA-Za-z]{2,18}(?:公园|古镇|景区|博物馆|纪念馆|博物院|动物园|美术馆|乐园|植物园|老街|湿地)")


def empty_outline(days: list[DayPlan]) -> bool:
    """纯占位草稿不能被旧快照继承。关联的活动有专名时交由新协议继续逐条核对。"""
    text = "。".join(v for d in days for v in (d.morning, d.afternoon, d.evening))
    return bool(_PLACEHOLDER.search(text) and not _NAMED.search(text))


def needs_visits(decision: ModelDecision, *, sightseeing: bool, destination: str | None) -> bool:
    """游览行程至少有一个能对应时段的去处，其他日不能只留占位语，纯交通日无需打卡。"""
    if not decision.itinerary:
        return False
    visits = set()
    for mark in decision.activity_marks:
        if mark.kind != "visit" or is_area(mark.place) or _GENERIC.fullmatch(mark.place):
            continue
        if mark.place == destination and not _NAMED.fullmatch(mark.place) and not mark.place.endswith(("湖","山","岛","寺","谷","园","塔","宫","城墙","广场","海滩","峡","瀑布")):
            continue
        day = next((d for d in decision.itinerary if d.day == mark.day), None)
        slot = getattr(day, mark.period) if day else ""
        if mark.quote in slot and mark.place in mark.quote and scheduled(mark.place, slot) and scheduled(mark.place, mark.quote):
            visits.add(mark.day)
    if not visits:
        return sightseeing or empty_outline(decision.itinerary)
    return sightseeing and any(d.day not in visits and _PLACEHOLDER.search("。".join(
        (d.morning, d.afternoon, d.evening))) for d in decision.itinerary)
