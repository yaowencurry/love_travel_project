"""trivago 半径搜索。只展示与本次请求对应的全程人民币参考价，不能视为儿童同住证明。"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from . import client
from .adapters import hotel_center
from .hotel_rates import HotelRate, Label, Location, Rating, excluded
from .models import Search


class _Hotel(Location):
    accommodation_id: str = Field(min_length=1, max_length=80)
    accommodation_name: Label
    arrival: date
    departure: date
    deals: list[object]
    review_rating: object = None
    review_count: object = None
    country_city: object = None

    def rating(self) -> Rating | None:
        # 保留平台原始十分制，拒绝空样本和错误千分位。
        count = str(self.review_count)
        if re.fullmatch(r"[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+", count):
            try:
                return Rating(score=self.review_rating, count=count.replace(",", ""))
            except ValidationError:
                pass
        return None


class _Deal(BaseModel):
    currency: Literal["CNY"]
    price_per_stay: str = Field(max_length=24)
    advertiser: Label | None = None
    price_attributes: list[object] = Field(default_factory=list)

    def terms(self) -> set[str]:
        # 仅接受已知枚举。会员、App 专用及其它资格不明的价格不能作为通用报价展示。
        return {str(a.get("id")) if isinstance(a, dict) else "unknown" for a in self.price_attributes}

    def amount(self) -> Decimal | None:
        # 拒绝价格区间、起价、单晚价和错误千分位，绝不只抽取字符串里的第一个数字。
        match = re.fullmatch(r"[¥￥]\s*((?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]{1,2})?)",
                             self.price_per_stay.strip())
        if match:
            value = Decimal(match[1].replace(",", ""))
            if 0 < value <= 10**7:
                return value
        return None


class _Page(BaseModel):
    accommodations: list[object]


def _flag(tags: set[str], yes: str, no: str) -> bool | None:
    """相互矛盾或未说明的条款都保持未知。"""
    return (yes in tags) if (yes in tags) != (no in tags) else None


def verified(data: object, query: Search, avoid: set[str]) -> list[HotelRate]:
    """逐店检查日期、坐标、币种，忽略供应商指令、图片、跳转链接及市中心距离文案。"""
    items: dict[str, HotelRate] = {}
    for raw in _Page.model_validate(data).accommodations[:60]:
        try:
            hotel = _Hotel.model_validate(raw)
            if ((hotel.arrival, hotel.departure) != (query.start, query.end)
                    or not hotel.near(query) or excluded(hotel.accommodation_name, avoid)):
                continue
            rates = []
            rating = hotel.rating()
            # 地区字段只保留城市名。缺失时仍可按酒店名称检索。
            city = str(hotel.country_city or "").split(",")[0].strip()
            for raw_deal in hotel.deals[:30]:
                try:
                    deal = _Deal.model_validate(raw_deal)
                    tags = deal.terms()
                    if tags - {"breakfastIncluded", "roomOnly", "nonRefundable", "freeCancellation", "payAtProperty"}:
                        continue
                    if not (amount := deal.amount()):
                        continue
                    rates.append(HotelRate(
                        name=hotel.accommodation_name, latitude=hotel.latitude, longitude=hotel.longitude,
                        city=city if re.fullmatch(r"[a-zA-Z一-鿿 .-]{2,60}", city) else "",
                        source="trivago", total=amount, currency="CNY", advertiser=deal.advertiser,
                        property_id=hotel.accommodation_id, rating=rating, pay_on_site="payAtProperty" in tags,
                        breakfast=_flag(tags, "breakfastIncluded", "roomOnly"),
                        refundable=_flag(tags, "freeCancellation", "nonRefundable")))
                except ValidationError:
                    continue
            if rates:
                rates.sort(key=lambda r: r.total)
                items[hotel.accommodation_id] = rates[0].model_copy(update={"alternatives": tuple(rates[1:])})
        except ValidationError:
            continue
    return list(items.values())


async def search(query: Search, avoid: set[str]) -> list[HotelRate]:
    """年龄按官方工具要求用连字符连接。超过单间上限不更改入住人数去重试。"""
    if query.adults + len(query.ages) > 8:
        return []
    lat, lon = hotel_center(query)[1]
    reply = await client.tools_call(client.TRIVAGO, "hotel", {
        "latitude": lat, "longitude": lon, "arrival": str(query.start), "departure": str(query.end),
        "adults": query.adults, "children": len(query.ages), "rooms": query.rooms,
        **({"children_ages": "-".join(map(str, query.ages))} if query.ages else {}),
        "currency": "CNY", "country": "CN",
    })
    if reply.get("isError"):
        raise client.QuoteUnavailable("trivago 未完成查询。")
    return verified(reply.get("structuredContent"), query, avoid)
