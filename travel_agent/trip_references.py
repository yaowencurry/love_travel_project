"""本轮只读查询授权和已核实的公开信息。模型没有写入这些字段的入口。"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from .deals.models import Point

# public 只检索公开地点；rates 还允许用本次入住条件查价。授权只随本次异步任务传递。
ResearchScope = Literal["public", "rates"]
scope: ContextVar[ResearchScope | None] = ContextVar("trip_reference_scope", default=None)


@contextmanager
def with_research(value: ResearchScope | None):
    """系统推进可继承本轮授权。请求结束、换会话或用户重新发消息不沿用。"""
    token = scope.set(value)
    try:
        yield
    finally:
        scope.reset(token)


class ReferenceItem(BaseModel, frozen=True):
    """价格文案保留平台、单位、税费和适用范围，不作为已选报价或预算支出。"""
    name: str = Field(min_length=1, max_length=120)
    detail: str = Field(min_length=1, max_length=700)
    source: str = Field(min_length=1, max_length=48)
    # 坐标与人均金额只在本次服务端排序使用，不随行程归档，也不从展示文案倒推。
    point: Point | None = Field(default=None, exclude=True)
    per_person: int | None = Field(default=None, exclude=True, gt=0)
    reason: str = ""
    url: str | None = Field(default=None, pattern=(
        r"^https://(www\.dianping\.com/shop/[A-Za-z0-9_-]+(/photos/album)?|"
        r"touch\.piao\.qunar\.com/touch/detail_[0-9]+\.html|"
        r"uri\.amap\.com/marker\?poiid=B[A-Z0-9]{9}|gs\.ctrip\.com/html5/you/sight/[A-Za-z0-9]+/[0-9]+\.html)$"
    ))


class MealReference(BaseModel):
    """按日分配的用餐建议。晚餐已离开当地或没有合格门店时只保留说明。"""
    day: int = Field(ge=1, le=30)
    meal: Literal["lunch", "dinner"]
    context: str
    options: list[ReferenceItem] = Field(default_factory=list, max_length=3)


class VisitReference(BaseModel):
    """景点只关联实际游览的那一天；用户改排时不沿用旧活动的票价。"""
    day: int = Field(ge=1, le=30)
    place: str
    offer: ReferenceItem | None = None


class TravelReferences(BaseModel):
    """独立保留查询时间及缺口，避免把人均价、儿童票与酒店全程价混算。"""
    checked: datetime
    stays: list[ReferenceItem] = Field(default_factory=list, max_length=3)
    dining: list[ReferenceItem] = Field(default_factory=list, max_length=3)
    meals: list[MealReference] = Field(default_factory=list, max_length=60)
    tickets: list[VisitReference] = Field(default_factory=list, max_length=30)
    stay_note: str = ""
    dining_note: str = ""
    ticket_note: str = ""
