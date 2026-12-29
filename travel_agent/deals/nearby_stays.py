"""单独核实地标周边的住宿地点。地图地点不能转换成房态、房型或可预订的报价。"""
from __future__ import annotations

import asyncio
import os
import re

import httpx
from pydantic import BaseModel, Field

from .. import amap
from ..turn_intent import TurnIntent
from .adapters import LANDMARKS, landmark
from .geo import straight_km
from .models import Search


class HotelPlace(BaseModel):
    """消息只保存可见地点事实及平台编号。外链由页面在固定域名上构造。"""
    name: str = Field(min_length=2, max_length=90, pattern=r"^[^<>\r\n\x00-\x1f]+$")
    address: str = Field(min_length=2, max_length=120, pattern=r"^[^<>\r\n\x00-\x1f]+$")
    poi_id: str = Field(pattern=r"^B[A-Z0-9]{9}$")
    meters: int = Field(ge=0, le=3000)
    ctrip_id: str | None = Field(default=None, pattern=r"^[1-9][0-9]{2,11}$")


class Listing(BaseModel, frozen=True):
    """人工核对过的公开门店标识。名称和地址只做匹配，不能在没有地图回包时填充候选。"""
    name: str
    address: str
    ctrip_id: str
    english_names: tuple[str, ...] = ()
    street: str = ""
    # 只用于匹配本次实际返回的门店，仍须在房型详情独立核对门牌。
    brek_id: str = ""


# 2026-12-25 对照高德 POI 与 https://hotels.ctrip.com/hotels/{编号}.html 详情。
# 仅在本轮 POI 编号、酒店名、街道门牌一致时启用；失配只提供高德入口。
LISTINGS = {
    "B0HB2PT3A3": Listing(name="银润小镇嘉廷酒店", address="天使大道3号", ctrip_id="4498199",
                          english_names=("Yinrun Town King Hotel Anji", "Yinrun Town King Hotel"), street="Tianshi Avenue"),
    "B0FFFSJIHT": Listing(name="安吉银润锦江城堡酒店", address="天使大道8号", ctrip_id="1634853",
                          english_names=("Yinrun Jinjiang Castle Hotel", "Anji Yinrun Jinjiang Castle Hotel",
                                         "Yin Run Jin Jiang Castle Hotel"),
                          street="Tianshi Avenue", brek_id="6ab72029c848fe0030e18614"),
    "B0LGGAU9SD": Listing(name="安吉隐沫度假酒店", address="凯蒂路186号", ctrip_id="127901752"),
}


class _Poi(BaseModel):
    """只接收酒店类别和坐标，地图人均消费、评分等即使出现也不参与房价判断。"""
    id: str
    name: str
    address: str
    typecode: str = Field(pattern=r"^1001[0-9]{2}$")
    location: str


def _coordinates(pair: str) -> tuple[float, float]:
    """高德经度在前。超界、缺失和非有限数值一律丢弃，避免错误定位。"""
    lon, lat = map(float, pair.split(","))
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("无有效坐标")
    return lat, lon


def _place(poi: _Poi, center: tuple[float, float], radius: int) -> HotelPlace | None:
    """只比较同一坐标系的直线距离，不将地图标注解释成实际步行路径。"""
    meters = straight_km(*center, *_coordinates(poi.location)) * 1000
    if meters > radius or re.search(r"停车场|餐厅|售票处|前台|已关停|暂停营业", poi.name):
        return None
    place = HotelPlace(name=poi.name.strip(), address=poi.address.strip(), poi_id=poi.id, meters=round(meters))
    listing = LISTINGS.get(poi.id)
    if (listing and re.split(r"[（(]", place.name)[0].strip() == listing.name
            and place.address.endswith(listing.address)):
        place.ctrip_id = listing.ctrip_id
    return place


async def _around(query: Search) -> list[HotelPlace]:
    """高德只收到公开地标坐标和住宿分类，不传日期、家庭构成、聊天或用户标识。"""
    anchor = landmark(query.destination)
    if not anchor or query.center:
        return []
    lat, lon = LANDMARKS[anchor][1]
    radius = min(3000, int((query.radius_km or 3) * 1000))
    if radius < 1:
        return []
    async with httpx.AsyncClient(timeout=4, trust_env=False) as client:
        converted = await amap._get(client, "v3/assistant/coordinate/convert",
                                    locations=f"{lon},{lat}", coordsys="gps")
        point = converted["locations"]
        center = _coordinates(point)
        # GCJ-02 偏移不应跨越数公里。定位异常时不退化成全市搜索。
        if straight_km(lat, lon, *center) > 2:
            return []
        data = await amap._get(client, "v5/place/around", location=point, types="100100",
                               radius=radius, sortrule="distance", page_size=20)
    places = []
    for raw in (data.get("pois") or [])[:20]:
        try:
            if place := _place(_Poi.model_validate(raw), center, radius):
                places.append(place)
        except ValueError:
            continue
    # 优先有独立门店页可核对的地点，再按距离。多次返回同址同店只展示一次。
    selected: list[HotelPlace] = []
    for place in sorted(places, key=lambda p: (not p.ctrip_id, p.meters)):
        if not any(place.poi_id == p.poi_id or place.name == p.name or place.address == p.address for p in selected):
            selected.append(place)
    return selected


def allow_references(intent: TurnIntent, query: Search) -> bool:
    """参考价和位置共用授权及硬条件检查。用户地图选点不转发给补查平台。"""
    p = intent.pricing
    return bool(query.kind == "hotel" and not query.center
                and intent.mode == "advice" and intent.access.prices and intent.access.web
                and p.action == "search" and p.kinds == ["hotel"] and not p.trip_only
                and not intent.hotel_required and not p.max_cny and not p.max_minutes)


def allowed(intent: TurnIntent, query: Search) -> bool:
    """地图位置补查还需要能定位的地标和高德凭据。"""
    return bool(allow_references(intent, query) and landmark(query.destination)
                and os.environ.get("AMAP_WEB_SERVICE_KEY", "").strip())


async def find_places(query: Search, excluded: set[str]) -> list[HotelPlace]:
    """超时、无权限和格式错误均保留原查价结论，不记录含密钥的 HTTP 请求。"""
    try:
        async with asyncio.timeout(6):
            places = await _around(query)
    except (TimeoutError, httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
        return []
    return [p for p in places if p.name not in excluded and re.split(r"[（(]",p.name)[0] not in excluded][:3]
