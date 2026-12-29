"""展示和决策共享的类型。金额以人民币分保存，缺报价保留空值。"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator, model_validator

Kind = Literal["hotel", "train", "flight"]
Name = Annotated[str, Field(max_length=100)]
Money = Annotated[int, Field(ge=0, le=10**11)]


class Point(BaseModel):
    """地图点必须成对提供。高德和国际坐标不直接混用。"""

    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    system: str = "AMAP"


class Search(BaseModel):
    """不接受自由文本、地址簿、身份信息或请求头，只保留查询所需字段。"""

    kind: Kind = "hotel"
    destination: Name
    start: date
    end: date | None = None
    origin: Name = ""
    adults: int = Field(default=1, ge=1, le=8)
    ages: list[Annotated[int, Field(ge=0, le=17)]] = Field(
        default_factory=list, max_length=3
    )
    center: Point | None = None
    # 地标检索半径属于本次查询，同地标不同距离要求不能共用缓存。
    radius_km: float | None = Field(default=None, gt=0, le=500)
    rooms: int = Field(default=1, ge=1, le=20)
    page: int = Field(default=1, ge=1, le=10)
    nonstop: bool = False
    cabin: Literal["Y", "W", "C", "F"] = "Y"

    @field_validator("destination", "origin")
    @classmethod
    def place(cls, v: str) -> str:
        """只把城市、车站、机场名传给搜索服务，拒绝联系方式和 URL。"""
        if v and not re.fullmatch(
            r"[A-Za-z\u00c0-\u02af\u3040-\u9fff ·.'’()（）-]{1,60}", v.strip()
        ):
            raise ValueError("请只填城市、机场或车站名称。")
        return v.strip()

    @model_validator(mode="after")
    def validate_dates(self):
        if not self.destination:
            raise ValueError("请填写目的地。")
        if self.kind == "hotel":
            if not self.end or not 1 <= (self.end - self.start).days <= 30:
                raise ValueError("请选择入住和离店日期，支持 1 到 30 晚。")
            if self.rooms != 1:
                raise ValueError("目前只能查一间房，不能推算多间库存。")
        elif not self.origin or self.origin == self.destination:
            raise ValueError("请分别填写不同的出发地和目的地。")
        return self


class Offer(BaseModel):
    """规范化后的报价。报价标识只用于选中商品，链接不放进模型提示。"""

    id: Name
    kind: Kind
    title: Name
    total: Money | None = None
    nightly: Money | None = None
    tax: Money | None = None
    pretax: Money | None = None
    nights: int | None = None
    score: float | None = None
    reviews: int | None = None
    grades: int | None = None
    subs: dict[str, float] = Field(default_factory=dict, max_length=12)
    address: Name = ""
    city: Name = ""
    location: Point | None = None
    distance: float | None = None
    labels: list[Name] = Field(default_factory=list, max_length=20)
    availability: Name = ""
    remaining: int | None = None
    link: str = Field(default="", max_length=4096)
    departure: Name = ""
    arrival: Name = ""
    leave: Name = ""
    reach: Name = ""
    duration: int | None = None
    transfers: int | None = None
    terminal: Name = ""
    arrival_terminal: Name = ""
    baggage: str = Field(default="", max_length=480)
    carrier: Name = ""
    seats: list[Name] = Field(default_factory=list, max_length=24)
    mismatch: bool = False
    basis: Name = "一间全程含税参考价"

    @field_validator("link")
    @classmethod
    def booking(cls, v: str) -> str:
        """只接受白名单来源。备用链接只允许固定查询页或商品路径，不接受通用跳转。"""
        try:
            u = urlsplit(v)
            host = u.hostname or ""
            if (
                u.scheme == "https"
                and not u.username
                and not u.password
                and u.port in (443, None)
                and (
                    host == "trip.com" or host.endswith(".trip.com")
                    or v == "https://kyfw.12306.cn/otn/leftTicket/init"
                    or re.fullmatch(r"https://routeanyday\.com/go/[A-Za-z0-9_-]+(?:\?ch=[A-Za-z0-9_-]+)?", v)
                )
                and not re.search(r"[\\\s\x00-\x1f]", v)
            ):
                return v
        except ValueError:
            pass
        return ""


class Results(BaseModel):
    # 旧归档全部来自 Trip.com。来源与缓存标记随原报价保存，不能由模型补写。
    source: Literal["Trip.com", "12306", "RouteAnyDay"] = "Trip.com"
    query: Search
    checked: datetime
    offers: list[Offer] = Field(default_factory=list, max_length=20)
    notices: list[Name] = Field(default_factory=list, max_length=12)
    count: int | None = None
    cached: bool = False
