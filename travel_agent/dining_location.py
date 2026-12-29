"""用高德核验点评门牌与游览点。只比较同坐标系的直线距离，不能据此推断车程或营业状态。"""
from __future__ import annotations

import asyncio
import os
import re

import httpx

from . import amap
from .deals.geo import straight_km
from .deals.nearby_stays import _coordinates
from .trip_references import ReferenceItem

Coordinates = tuple[float, float]


def named_poi(name: str, label: str, alias: str | None) -> bool:
    """统一括号与末尾的景区分类词，比较全名或正式别名。停车场、售票处等附属点不截断。"""
    def key(text: str) -> str:
        return re.sub("[（）() ]", "", text).removesuffix("景区")

    names = [label, *re.split(r"[;；|、]", alias if isinstance(alias, str) else "")]
    return bool(key(name)) and key(name) in {key(n) for n in names}


async def visit_city(place: str) -> str | None:
    """已选目的地恰是游览点时，核对唯一同名景点所属市县。只发送公开景点名。"""
    if not os.getenv("AMAP_WEB_SERVICE_KEY"):
        return None
    try:
        async with asyncio.timeout(5), httpx.AsyncClient(timeout=4, trust_env=False) as client:
            data = await amap._get(client, "v5/place/text", keywords=place, show_fields="business", page_size=10)
        regions = set()
        for row in data["pois"]:
            business = row.get("business") or {}
            alias = business.get("alias") if isinstance(business, dict) else None
            if not named_poi(place, row["name"], alias):
                continue
            city, district = row["cityname"], row["adname"]
            # 点评独立县站按县匹配，市辖区使用所在城市，避免把“中心区”当成城市。
            region = district if district.endswith("县") else city
            if re.fullmatch(r"[一-鿿]{2,12}[市县]", region):
                regions.add((city, region))
        return next(iter(regions))[1] if len(regions) == 1 else None
    except (TimeoutError, httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        return None


def same_address(address: str, other: str) -> bool:
    """同一路名且门牌相同。连续店面可匹配区间两端，不按包含关系猜测中间号或相似号码。"""
    if "自然村" in other:
        # 农庄地址可能省略“自然村”或在父村名称中省略“村”。只比完整村名与门牌，不用相同尾号猜店。
        village = re.search(r"([一-鿿]{2,16})自然村(\d+)号", other)
        if village:
            full = village[1].replace("村", "")
            prefix = re.split(r"街道|镇|乡|线", address)[-1]
            label = re.match(r"([一-鿿]{2,16})(\d+)号", prefix)
            if label and label[2] == village[2]:
                written = label[1].removesuffix("自然村").replace("村", "")
                if written == full or ("自然村" not in address and written.endswith(full) and len(written) > len(full)):
                    return True
    pattern = r"([一-鿿]{2,}?(?:路|街|巷|村|道))([0-9]+)(?:[-至、]([0-9]+))?"
    match = re.search(pattern, address)
    if not match:
        return False
    road = match[1]
    numbers = {n for n in match.groups()[1:] if n}
    found = re.search(re.escape(road) + r"([0-9]+)(?:[-至、]([0-9]+))?", other)
    return bool(found and numbers.intersection(found.groups()))


async def locate(city: str, name: str, address: str = "") -> Coordinates | None:
    """门店核对主店名与门牌。景点只认全名或地图明确给出的完整别名，拒绝同前缀的酒店、餐厅。"""
    try:
        async with asyncio.timeout(4), httpx.AsyncClient(timeout=3, trust_env=False) as client:
            response = await amap._get(client, "v5/place/text", keywords=name, region=city,
                                       city_limit="true", page_size=5, show_fields="business")
        matches = set()
        for row in response.get("pois", []):
            if city.rstrip("市县") not in [str(row.get(k, "")).rstrip("市县") for k in ("cityname", "adname")]:
                continue
            label = row.get("name", "")
            if address:
                area = city.rstrip("市县")
                main = re.split(r"[（(·]", label)[0]
                # 同城店名常在一个平台加上所在城市。只有完整主店名和门牌同时一致才可归并。
                same = main == name or (len(name) >= 3 and main == area + name)
                if (not same or re.search("停业|已关闭|歇业", label)
                        or not same_address(address, str(row.get("address", "")))):
                    continue
            else:
                business = row.get("business") or {}
                alias = business.get("alias") if isinstance(business, dict) else None
                if not named_poi(name, label, alias):
                    continue
            matches.add(_coordinates(row["location"]))
        return next(iter(matches)) if len(matches) == 1 else None
    except (TimeoutError, httpx.HTTPError, KeyError, TypeError, ValueError, AttributeError):
        return None


async def hotels(stays: list[ReferenceItem]) -> dict[str, Coordinates]:
    """只转换公开酒店点。GPS 转换失败时仍可按已定位的游览点推荐，不直接混用 GPS 和高德。"""
    result = {}
    for stay in stays:
        point = stay.point
        if not point:
            continue
        if point.system in ("AMAP", "GCJ02"):
            result[stay.name] = (point.lat, point.lng)
        elif point.system == "WGS84" and os.getenv("AMAP_WEB_SERVICE_KEY"):
            try:
                async with httpx.AsyncClient(timeout=3, trust_env=False) as client:
                    row = await amap._get(client, "v3/assistant/coordinate/convert",
                                          locations=f"{point.lng:.6f},{point.lat:.6f}", coordsys="gps")
                coords = _coordinates(row["locations"])
                if straight_km(point.lat, point.lng, *coords) <= 2:
                    result[stay.name] = coords
            except (TimeoutError, httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
                continue
    return result


async def positions(city: str, places: list[str], shops: list[ReferenceItem]) -> dict[str, Coordinates]:
    """同一天或多天路过同一门店只核对一次，分批查以免地图服务限流。"""
    if not shops or not os.getenv("AMAP_WEB_SERVICE_KEY"):
        return {}
    names = list(dict.fromkeys(places[:9]))
    queries = [(name, name, "") for name in names]
    queries.extend((s.name, re.split(r"[（(·]", s.name)[0], s.detail.split(" · ")[0]) for s in shops)
    result = {}
    for i in range(0, len(queries), 3):
        if i:
            await asyncio.sleep(0.8)
        batch = queries[i:i + 3]
        points = await asyncio.gather(*(locate(city, name, address) for _, name, address in batch))
        result.update({key: point for (key, _, _), point in zip(batch, points) if point})
    # 酒店和景点查询可能同时触发地图限流，只补查缺失的游览点，不放宽同名校验。
    for name in names:
        if name not in result:
            await asyncio.sleep(0.35)
            if point := await locate(city, name):
                result[name] = point
    return result


async def rank(city: str, places: list[str], shops: list[ReferenceItem]) -> list[ReferenceItem]:
    """兼容只查询一处的调用方。按餐次推荐复用同一套门牌核验。"""
    points = await positions(city, places, shops)
    ranked = []
    for shop in shops:
        if shop.name not in points:
            continue
        distances = [(straight_km(*points[shop.name], *points[p]), p) for p in places if p in points]
        if distances:
            km, spot = min(distances)
            text = f"距{spot}直线约 {km:.1f} 公里（高德）。{shop.detail}"
            ranked.append((km, shop.model_copy(update={"detail": text})))
    if not ranked:
        return shops[:2]
    return [item for km, item in sorted(ranked, key=lambda pair: pair[0]) if km <= 8][:2]


async def nearby_names(city: str, places: list[str]) -> list[str]:
    """从景点周边先找到可核门牌的正餐店名，再到点评找主页面。地图本身不能作为点评推荐。"""
    if not os.getenv("AMAP_WEB_SERVICE_KEY"):
        return []

    async def around(spot: str) -> list[str]:
        position = await locate(city, spot)
        if not position:
            return []
        try:
            async with httpx.AsyncClient(timeout=4, trust_env=False) as client:
                data = await amap._get(client, "v5/place/around",
                                       location=f"{position[1]:.6f},{position[0]:.6f}",
                                       types="050100|050200|050300|050700",
                                       radius=3000, sortrule="distance", page_size=25)
            names = []
            villages: list[str] = []
            for row in data.get("pois", []):
                address, name = row.get("address"), row.get("name")
                if not isinstance(address, str) or not isinstance(name, str):
                    continue
                # 乡村景点的点评商家常按村名而非场馆名收录，补一组周边公开地名检索，不发送门牌。
                village = re.match(r"^(?:[一-鿿]{2,6}(?:镇|街道|乡))?([一-鿿]{2,6}村)", address)
                if village and "自然村" not in village[1]:
                    villages.append(village[1] + " 农家菜")
                # 景区内和酒店内部可能限制入内，不纳入优先召回。拒绝将自由文本或任意地址转发给检索端。
                if re.search("景区内|酒店|度假村|自助餐|奶茶|冰淇淋|已关闭|停业", name + address):
                    continue
                if not re.fullmatch(r"[一-鿿a-zA-Z0-9·（）() ]{3,36}", name) or not same_address(address, address):
                    continue
                names.append(name)
            return list(dict.fromkeys([*villages[:1], *names]))[:3]
        except (TimeoutError, TypeError, KeyError, AttributeError, ValueError, httpx.HTTPError):
            return []

    groups = await asyncio.gather(*(around(s) for s in places[:3]))
    return list(dict.fromkeys(n for group in groups for n in group))[:6]


async def venue_aliases(city: str, place: str) -> tuple[str, ...]:
    """同一城市、唯一地图坐标且精确命中主名或别名，才能把同一景点的其他叫法交给票务核对。"""
    if not os.getenv("AMAP_WEB_SERVICE_KEY"):
        return ()
    try:
        async with httpx.AsyncClient(timeout=3, trust_env=False) as client:
            response = await amap._get(client, "v5/place/text", keywords=place, region=city,
                                       city_limit="true", page_size=5, show_fields="business")
        hits: dict[Coordinates, list[str]] = {}
        for row in response.get("pois", []):
            if city.rstrip("市县") not in [str(row.get(k, "")).rstrip("市县") for k in ("cityname", "adname")]:
                continue
            label = row["name"]
            business = row.get("business") or {}
            alias = business.get("alias") if isinstance(business, dict) else None
            if isinstance(alias, str) and named_poi(place, label, alias):
                names = [n for n in [label, *re.split(r"[;；|、]", alias)]
                         if n != place and re.fullmatch(r"[一-鿿a-zA-Z0-9（）()]{3,32}", n)]
                hits[_coordinates(row["location"])] = names
        if len(hits) == 1:
            return tuple(next(iter(hits.values()))[:2])
    except (TimeoutError, TypeError, ValueError, KeyError, AttributeError, httpx.HTTPError):
        pass
    return ()
