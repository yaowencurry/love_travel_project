"""Brek 只读检索和房型二次核价。列表价不证明能住下本次同行人，不能代替具体房型价。"""
from __future__ import annotations

import asyncio
from datetime import date
import re
from typing import Literal

import httpx
from pydantic import BaseModel, Field, ValidationError

from . import client, hotel_discovery, nearby_stays
from .adapters import hotel_center, landmark
from .hotel_rates import Amount, HotelRate, Label, Location, Rating, excluded
from .models import Search
from .nearby_stays import HotelPlace, LISTINGS

# 只把已解析的公开地名发给服务商，不把用户句子、地址簿或出发地作为 destination。
_DESTINATIONS = {
    "安吉HelloKitty乐园": "Hello Kitty Park, Anji, Zhejiang, China",
    "杭州HelloKitty乐园": "Hello Kitty Park, Anji, Zhejiang, China",
    "上海虹桥站": "Shanghai Hongqiao Railway Station, Shanghai, China",
    "上海虹桥火车站": "Shanghai Hongqiao Railway Station, Shanghai, China",
}


class _Stay(BaseModel):
    checkinDate: date
    checkoutDate: date
    adults: int
    children: int = 0
    childrenAges: list[int] = Field(default_factory=list)
    rooms: int
    currency: Literal["USD"]

    def matches(self, query: Search) -> bool:
        """逐次核对列表与房型的条件，服务商降级为双人、漏掉年龄或错日均拒绝。"""
        return (self.checkinDate, self.checkoutDate, self.adults, self.children,
                sorted(self.childrenAges), self.rooms) == (
                    query.start, query.end, query.adults, len(query.ages), sorted(query.ages), query.rooms)


class _Search(_Stay):
    destination: str


class _Page(BaseModel):
    search: _Search
    accommodations: list[object]


class _Property(Location):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    name: Label
    address: str | None = None
    checkinFrom: object = None
    city: object = None
    reviewScore: object = None
    reviewScale: object = None
    reviewCount: object = None

    def rating(self) -> Rating | None:
        """无点评样本数的五分制可能是星级，不做推断。只显示明确十分制的住客评分。"""
        if self.reviewScale == 10 and self.reviewCount:
            try:
                return Rating(score=self.reviewScore, count=self.reviewCount)
            except ValidationError:
                pass
        return None


class _Details(BaseModel):
    propertyId: str
    property: _Property
    stay: _Stay
    offers: list[object]


class _Total(BaseModel):
    availability: Literal["available"]
    total: Amount
    currency: Literal["USD"]
    includesTaxesAndFees: bool


class _Public(BaseModel):
    """只将同一条报价的 Public Rate 作为对照，不接受划线单晚价或会员价。"""
    label: Literal["Public Rate"]
    total: Amount
    currency: Literal["USD"]
    includesTaxesAndFees: bool


class _Room(BaseModel):
    propertyId: str
    roomTypeName: Label
    occupancyMax: int = Field(ge=1, le=100)
    wholesale: _Total
    breakfastIncluded: bool | None = None
    refundable: bool | None = None
    comparison: object = None
    payAtProperty: object = None

    def public(self):
        # 对照价缺失、币种或含税口径不一致时，仍然保留真实渠道价。
        try:
            price = _Public.model_validate(self.comparison)
        except ValidationError:
            return None
        if price.includesTaxesAndFees == self.wholesale.includesTaxesAndFees and price.total > self.wholesale.total:
            return price.total
        return None


def _mapped(hotel: _Property, places: list[HotelPlace]) -> HotelPlace | None:
    """门店 ID 与核实过的英文别名同时一致时才允许进一步检查门牌。"""
    for place in places:
        listing = LISTINGS.get(place.poi_id)
        if (listing and listing.brek_id == hotel.id and place.ctrip_id == listing.ctrip_id
                and hotel.name.casefold() in {n.casefold() for n in listing.english_names}):
            return place
    return None


def verified(data: object, query: Search, hotel: _Property, place: HotelPlace | None) -> HotelRate | None:
    """筛选同店、同条件且标明总人数上限的在售房型，保留最低价和不同条件的备选。"""
    detail = _Details.model_validate(data)
    prop = detail.property
    if (not detail.stay.matches(query) or detail.propertyId != hotel.id or prop.id != hotel.id
            or prop.name.casefold() != hotel.name.casefold()):
        return None
    if place:
        # 少数门店的供应商坐标偏离地图数公里。编号、名称、门牌都吻合才沿用高德距离。
        listing = LISTINGS[place.poi_id]
        number = re.search(r"(\d+)号$", listing.address)
        if (not number or not listing.street or not re.search(
                rf"\b{number[1]}\s+{re.escape(listing.street)}\b", prop.address or "", re.I)):
            return None
    elif not prop.near(query):
        return None
    # 仅提取门牌与公开城市，详情和列表必须属于同一编号和门店。
    street_no = re.match(r"^No\.?\s*([0-9]{1,6})\b", prop.address or "", re.I)
    city = str(hotel.city or "")
    checkin = str(prop.checkinFrom)
    rating = prop.rating() or hotel.rating()
    rates = []
    for raw in detail.offers[:80]:
        try:
            room = _Room.model_validate(raw)
            if room.propertyId != hotel.id or room.occupancyMax < query.adults + len(query.ages):
                continue
            rates.append(HotelRate(
                name=prop.name, latitude=prop.latitude, longitude=prop.longitude,
                source="Brek", currency=room.wholesale.currency, total=room.wholesale.total,
                property_id=hotel.id, public_total=room.public(), rating=rating,
                city=city if re.fullmatch(r"[a-zA-Z一-鿿 .-]{2,60}", city) else "",
                street_number=street_no[1] if street_no else "",
                checkin=checkin if re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", checkin) else None,
                extra_due=room.payAtProperty not in (None, "$0", "$0.00", 0),
                room=room.roomTypeName, capacity=room.occupancyMax, breakfast=room.breakfastIncluded,
                refundable=room.refundable, tax_included=room.wholesale.includesTaxesAndFees, place=place))
        except ValidationError:
            continue
    # 税费不明或另有到店付款的房型不能用较低的表面价格抢占推荐位。
    choices = sorted(rates, key=lambda r: (r.extra_due, not r.tax_included, r.total))
    if not choices:
        return None
    return choices[0].model_copy(update={"alternatives": tuple(choices[1:])})


def _stay(query: Search) -> dict[str, object]:
    """两个只读工具共享入住日期、成人数、儿童年龄和房间数。"""
    return {"checkinDate": str(query.start), "checkoutDate": str(query.end),
            "adults": query.adults, "childrenAges": query.ages, "rooms": query.rooms}


async def _detail(query: Search, hotel: _Property, place: HotelPlace | None) -> HotelRate | None:
    """每家酒店独立超时，失败或限流时不能拿更低的列表价补位。"""
    try:
        async with asyncio.timeout(10):
            reply = await client.tools_call(client.BREK, "hotel", {**_stay(query), "propertyId": hotel.id},
                                            details=True)
            if not reply.get("isError"):
                return verified(reply.get("structuredContent"), query, hotel, place)
    except (client.SearchError, TimeoutError, httpx.HTTPError, ValueError):
        pass
    return None


async def _third_rate(query: Search, ordered: list[tuple[float, _Property, HotelPlace | None]]) -> HotelRate | None:
    """第三个名额可等目录。仅当前三家均未命中时，才换成半径内有同名线索的最近候选。"""
    _, hotel, place = ordered[2]
    city = ordered[0][1].city
    if len(ordered) > 3 and isinstance(city, str):
        try:
            async with asyncio.timeout(11):
                links = await hotel_discovery.directory(city)
            indexed = next((row for row in ordered if hotel_discovery.indexed(row[1].name, links)), None)
            if indexed and indexed not in ordered[:3]:
                _, hotel, place = indexed
        except (TimeoutError, httpx.HTTPError, ValueError):
            # 目录不可用时照常查询第三近的房型，不能把目录缺失当作满房。
            pass
    return await _detail(query, hotel, place)


async def search(query: Search, avoid: set[str], use_map: bool) -> list[HotelRate]:
    """核价前先按距离选至多三家。地图只收到公开坐标，拒绝把附近其他酒店的价格套给地图候选。"""
    # 外层 24 秒包含列表和地图请求。预留一秒回收未完成的任务，不能因最后一家慢而丢弃前两家。
    deadline = asyncio.get_running_loop().time() + 23
    city, (lat, lon) = hotel_center(query)
    destination = _DESTINATIONS.get(landmark(query.destination) or "", city)
    reply = await client.tools_call(client.BREK, "hotel", {
        **_stay(query), "destination": destination, "latitude": lat, "longitude": lon,
        "children": len(query.ages), "sort": "distance", "currency": "USD",
    })
    if reply.get("isError"):
        raise client.QuoteUnavailable("Brek 未完成查询。")
    page = _Page.model_validate(reply.get("structuredContent"))
    if page.search.destination != destination or not page.search.matches(query):
        return []
    hotels = {}
    for raw in page.accommodations[:40]:
        try:
            hotel = _Property.model_validate(raw)
            if not excluded(hotel.name, avoid):
                hotels[hotel.id] = hotel
        except ValidationError:
            continue
    # 仅存在已登记跨平台编号时才发起地图定位，普通报价无需高德密钥。
    mapped = any(item.brek_id in hotels for item in LISTINGS.values())
    places = await nearby_stays.find_places(query, avoid) if mapped and use_map else []
    candidates = []
    for hotel in hotels.values():
        place = _mapped(hotel, places)
        if place or hotel.near(query):
            candidates.append((place.meters / 1000 if place else hotel.distance(query), hotel, place))
    ordered = sorted(candidates, key=lambda item: item[0])
    if not ordered:
        return []
    # 前两家立即核价，与第三家的公开目录发现并行。取消时回收所有子任务，避免跨会话继续查价。
    async with asyncio.TaskGroup() as group:
        tasks = [group.create_task(_detail(query, hotel, place)) for _, hotel, place in ordered[:2]]
        if len(ordered) >= 3:
            tasks.append(group.create_task(_third_rate(query, ordered)))
        _, pending = await asyncio.wait(tasks, timeout=max(0, deadline - asyncio.get_running_loop().time()))
        for task in pending:
            task.cancel()
    return [rate for task in tasks if not task.cancelled() and (rate := task.result())]
