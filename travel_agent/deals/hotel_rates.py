"""跨平台的只读住宿参考价。分离币种、房型和位置证据，避免进入人民币预算或订单。"""
from __future__ import annotations

import re
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator

from .adapters import hotel_center, landmark
from .geo import straight_km
from .models import Search
from .nearby_stays import HotelPlace

# 外部名称仅作单行显示，不接受链接、控制字符、Markdown 指令或任意长文。
Label = Annotated[str, Field(min_length=2, max_length=100, pattern=r"^[\p{L}\p{M}\p{N} .·‘’'&(),（）/–—-]+$")]
Amount = Annotated[Decimal, Field(gt=0, le=10**7, decimal_places=2)]


class Location(BaseModel):
    """两家国际来源的地理坐标单独计算距离，不能拿高德坐标直接相减。"""
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)

    def distance(self, query: Search) -> float:
        return straight_km(*hotel_center(query)[1], self.latitude, self.longitude)

    def near(self, query: Search) -> bool:
        # 地标默认看三公里内，城市看市中心十公里内；用户指定的半径按原值收紧或扩大。
        radius = query.radius_km or (3 if landmark(query.destination) else 10)
        return self.distance(query) <= radius


class Rating(BaseModel, frozen=True):
    """评价数为空时无法区分星级与住客分数，不使用该评分。"""
    score: Decimal = Field(gt=0, le=10, decimal_places=2)
    count: int = Field(gt=0, le=100_000_000)


class HotelRate(Location):
    """仅在内存内比较。本轮显示的金额均为一间房全程价，单晚价不参与换算。"""
    name: Label
    source: Literal["trivago", "Brek"]
    total: Amount
    currency: Literal["CNY", "USD"]
    room: Label | None = None
    capacity: int | None = None
    breakfast: bool | None = None
    refundable: bool | None = None
    tax_included: bool = False
    place: HotelPlace | None = None
    # 同一房价中的公开对照价不参与合计。不同早餐/退改条款是互斥选项，不是附加费用。
    public_total: Amount | None = None
    advertiser: Label | None = None
    rating: Rating | None = None
    property_id: str = ""
    # 公开城市与门牌用于关联住客评价，整段地址不透传搜索引擎。
    city: str = ""
    street_number: str = ""
    checkin: str | None = None
    alternatives: tuple[HotelRate, ...] = ()
    pay_on_site: bool = False
    extra_due: bool = False

    @field_validator("name", "room", "advertiser")
    @classmethod
    def plain_text(cls, value: str | None) -> str | None:
        if value and (not value.strip() or re.search(r"www\.|https?[/]|\.com/", value, re.I)):
            raise ValueError("无效的酒店或房型名称")
        return value.strip() if value else value

    def meters(self, query: Search) -> int:
        # 只有编号、门牌和别名全部核实的酒店才能采用地图位置。
        return self.place.meters if self.place else round(self.distance(query) * 1000)


# 公开酒店中英文名，仅用于翻译展示和排除已拒绝的店，不生成报价、坐标或跨店关联。
# https://www.ihg.com/voco/hotels/cn/zh/huzhou/hghtr/hoteldetail
# https://www.marriott.com/en-us/hotels/hghaj-jw-marriott-hotel-zhejiang-anji/overview/
# https://www.banyantree.com/cn/china/anji
_NAMES = {
    "voco anji treasure island park by ihg": "安吉金银岛乐园 voco 酒店",
    "jw marriott hotel zhejiang anji": "浙江安吉 JW 万豪酒店",
    "banyan tree anji": "安吉悦榕庄",
}


def display_name(name: str) -> str:
    return _NAMES.get(name.casefold(), name)


def excluded(name: str, avoid: set[str]) -> bool:
    """兼容平台原名、中文展示名、门店带括号的分店后缀及用户省略的空格。"""
    def key(text: str) -> str:
        return "".join(re.split(r"[（(]", text)[0].casefold().split())
    return bool({key(name), key(display_name(name))} & {key(item) for item in avoid})
