"""给原有城市坐标表之外的国内城市补充行政区参考点。不向外发送聊天、入住条件或选点。"""
from __future__ import annotations

import asyncio
import os
import re

import httpx

from .. import amap
from .adapters import CENTERS, hotel_area, landmark
from .geo import straight_km
from .models import Point, Search
from .nearby_stays import _coordinates


async def locate(query: Search) -> Search | None:
    """仅接受唯一、同名且明确为市县的公开行政区。歧义、地址、未知地标继续走原流程。"""
    name = hotel_area(query.destination)
    if query.center:
        return None
    if landmark(name) or name.removesuffix("市") in CENTERS:
        return query
    if not os.getenv("AMAP_WEB_SERVICE_KEY") or not re.fullmatch(r"[一-鿿]{2,10}", name):
        return None
    if re.search("小区|酒店|公寓|地址|街道|电话|家里|公司|门牌|学校|机场|车站", name):
        return None
    try:
        async with asyncio.timeout(6), httpx.AsyncClient(timeout=4, trust_env=False) as client:
            result = await amap._get(client, "v3/config/district", keywords=name, subdistrict=0)
            rows = [d for d in result["districts"] if d["name"] in {name, name+"市", name+"县"}
                    and d["level"] in ("city", "district")]
            if len(rows) != 1:
                return None
            lat, lon = _coordinates(rows[0]["center"])
            # 高德行政区参考点为 GCJ-02，供应商检索使用 WGS84。用官方正向转换估计局部偏移，
            # 再正向复算确认误差。未通过验证不发送坐标，也不把行政区中心当作用户实际位置。
            gps_lat, gps_lon = lat, lon
            for _ in range(2):
                converted = await amap._get(client, "v3/assistant/coordinate/convert",
                                            locations=f"{gps_lon:.6f},{gps_lat:.6f}", coordsys="gps")
                y, x = _coordinates(converted["locations"])
                error = straight_km(lat, lon, y, x)
                if error > 2:
                    return None
                if error < 0.025:
                    return query.model_copy(update={"center": Point(lat=gps_lat, lng=gps_lon, system="WGS84")})
                gps_lat, gps_lon = gps_lat + lat-y, gps_lon + lon-x
    except (ValueError, TypeError, KeyError, AttributeError, TimeoutError, httpx.HTTPError):
        return None
    return None
