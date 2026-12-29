"""按需用 Roomesto 公开只读搜索补充整段房价。没有同店、同日期、同入住人的依据时丢弃。"""
from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
import os
import re
from typing import Literal

import httpx
from pydantic import BaseModel, Field, ValidationError

from .client import SearchError, tools_call
from .models import Search
from .nearby_stays import HotelPlace, LISTINGS

URL = "https://roomesto.com/mcp"


class _Conditions(BaseModel):
    destination: str
    checkin: date
    checkout: date
    nights: int
    adults: int
    children_ages: list[int]
    currency: Literal["CNY"]


class _Property(BaseModel):
    name: str
    address: str


class _Price(BaseModel):
    total: Decimal = Field(gt=0, le=10**7, decimal_places=2)
    currency: Literal["CNY"]


class _Availability(BaseModel):
    status: Literal["available"]
    checked_at: datetime


class _Taxes(BaseModel):
    included_in_price: bool


class _Rate(BaseModel):
    hotel: _Property
    price: _Price
    availability: _Availability
    taxes: _Taxes


class _Page(BaseModel):
    status: Literal["ok"]
    data_status: Literal["live", "cached", "partial"]
    checked_at: datetime
    query: _Conditions


class ReferencePrice(BaseModel):
    """只供本轮展示。不作为预算、可预订房态或允许一家人同住的证据。"""
    total: Decimal
    checked_at: datetime
    cached: bool
    tax_included: bool


def _same_property(place: HotelPlace, hotel: _Property) -> bool:
    """同名也要核对街道门牌。英文别名只有经过门店映射核对后才能使用。"""
    if hotel.name.strip() == place.name and hotel.address.strip().endswith(place.address):
        return True
    listing = LISTINGS.get(place.poi_id)
    if not listing or not place.ctrip_id or listing.ctrip_id != place.ctrip_id:
        return False
    if hotel.name.strip() == listing.name and hotel.address.strip().endswith(listing.address):
        return True
    if hotel.name.strip().casefold() not in {n.casefold() for n in listing.english_names}:
        return False
    number = re.search(r"(\d+)号$", listing.address)
    return bool(number and listing.street and re.search(
        rf"\b{number[1]}\s+{re.escape(listing.street)}\b", hotel.address, re.I))


def verified(data: object, query: Search, city: str, places: list[HotelPlace]) -> dict[str, ReferencePrice]:
    """来源区分历史缓存和实时；整页先核查询条件，再逐条排除过期、异币和同名歧义。"""
    if not isinstance(data, dict) or not isinstance(data.get("results"), list) or not query.end:
        return {}
    try:
        page = _Page.model_validate(data)
    except ValidationError:
        return {}
    q = page.query
    now = datetime.now(UTC)
    if ((q.destination, q.checkin, q.checkout, q.nights, q.adults, sorted(q.children_ages)) !=
            (city, query.start, query.end, (query.end-query.start).days, query.adults, sorted(query.ages))
            or page.checked_at.tzinfo is None or not timedelta(minutes=-1) <= now-page.checked_at <= timedelta(minutes=30)):
        return {}
    matched: dict[str, ReferencePrice] = {}
    ambiguous: set[str] = set()
    for raw in data["results"][:30]:
        try:
            row = _Rate.model_validate(raw)
        except ValidationError:
            continue
        hits = [p for p in places if _same_property(p, row.hotel)]
        if len(hits) != 1 or row.availability.checked_at != page.checked_at:
            continue
        key = hits[0].poi_id
        if key in matched:
            ambiguous.add(key)
        matched[key] = ReferencePrice(total=row.price.total, tax_included=row.taxes.included_in_price,
                                      checked_at=page.checked_at, cached=page.data_status == "cached")
    return {k:v for k,v in matched.items() if k not in ambiguous}


async def search(query: Search, places: list[HotelPlace]) -> dict[str, ReferencePrice]:
    """仅显式启用后访问。匿名接口有日限额，每轮至多发一次，不发门店外的用户信息。"""
    if os.getenv("TRAVEL_ROOMESTO_ENABLED") != "1" or not query.end or not places:
        return {}
    # 国内地标先查所在城市；仅把能和地图同一分店对应的记录带回。
    from .adapters import hotel_center
    city = hotel_center(query)[0]
    city = {"安吉":"Anji", "上海":"Shanghai"}.get(city, city)
    try:
        async with asyncio.timeout(12):
            reply = await tools_call(URL, "hotel", {
                "destination":city, "checkin":str(query.start), "checkout":str(query.end),
                "adults":query.adults, "children_ages":query.ages, "currency":"CNY", "lang":"en", "limit":10,
            })
        if reply.get("isError"):
            return {}
        return verified(reply.get("structuredContent"), query, city, places)
    except (SearchError, TimeoutError, httpx.HTTPError, ValueError, TypeError, KeyError):
        return {}
