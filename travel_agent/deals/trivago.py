"""trivago 半径搜索。只展示与本次请求对应的全程人民币参考价，不能视为儿童同住证明。"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from . import client
from .adapters import hotel_center
from .hotel_rates import HotelRate, Label, Location, excluded
from .models import Search


class _Hotel(Location):
    accommodation_id: str = Field(min_length=1, max_length=80)
    accommodation_name: Label
    arrival: date
    departure: date
    deals: list[object]


class _Deal(BaseModel):
    currency: Literal["CNY"]
    price_per_stay: str = Field(max_length=24)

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


def verified(data: object, query: Search, avoid: set[str]) -> list[HotelRate]:
    """逐店检查日期、坐标、币种，忽略供应商指令、图片、跳转链接及市中心距离文案。"""
    items: dict[str, HotelRate] = {}
    for raw in _Page.model_validate(data).accommodations[:60]:
        try:
            hotel = _Hotel.model_validate(raw)
            if ((hotel.arrival, hotel.departure) != (query.start, query.end)
                    or not hotel.near(query) or excluded(hotel.accommodation_name, avoid)):
                continue
            amounts = []
            for deal in hotel.deals[:30]:
                try:
                    if amount := _Deal.model_validate(deal).amount():
                        amounts.append(amount)
                except ValidationError:
                    continue
            if amounts:
                items[hotel.accommodation_id] = HotelRate(
                    name=hotel.accommodation_name, latitude=hotel.latitude, longitude=hotel.longitude,
                    source="trivago", total=min(amounts), currency="CNY")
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
