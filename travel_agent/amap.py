"""高德 Web 服务适配。密钥仅传给固定的高德 HTTPS 域名，错误信息不包含请求 URL。"""
import math
import os
import httpx


async def _get(client, path, **params):
    """高德有时用 HTTP 200 返回鉴权或配额错误，同时检查业务状态。"""
    key = os.environ.get("AMAP_WEB_SERVICE_KEY", "").strip()
    if not key:
        raise ValueError("高德服务尚未配置 Web 服务 Key。")
    response = await client.get("https://restapi.amap.com/" + path, params={**params, "key": key})
    if not response.is_success:
        raise ValueError(f"高德接口返回 HTTP {response.status_code}。")
    result = response.json()
    if result.get("status") != "1":
        code = str(result.get("infocode", ""))
        raise ValueError("高德请求失败，请核对权限或配额。错误码 " + (code if code.isdigit() else "未知"))
    return result


async def search(query):
    async with httpx.AsyncClient(timeout=15) as client:
        result = await _get(client, "v5/place/text", keywords=query, page_size=5)
    return _places(result)


async def nearby(center, category):
    """围绕用户已确认的目的地查 3 公里内的设施；结果仅表示地点存在。"""
    async with httpx.AsyncClient(timeout=15) as client:
        location = await _location(client, center)
        result = await _get(client, "v5/place/around", location=location,
                            keywords=category, radius=3000, sortrule="distance", page_size=5)
    return _places(result)


def _places(result):
    from travel_agent.plan_adjustments import Place
    places = []
    for poi in result.get("pois", []):
        # 返回同名地点的行政区和地址，用户确认后携带 POI ID 精确算路。
        if not poi.get("name") or not poi.get("location"):
            continue
        lon, lat = map(float, poi["location"].split(","))
        label = " · ".join(dict.fromkeys(v for v in (poi["name"], poi.get("cityname"), poi.get("address"))
                                         if isinstance(v, str) and v))
        places.append(Place(name=label[:240], lon=lon, lat=lat, crs="GCJ02", poi_id=poi.get("id") or ""))
    return places


async def _location(client, place):
    """历史和手输地点默认为 WGS84；高德 POI 已经是 GCJ-02，直接使用。"""
    coords = f"{place.lon:.6f},{place.lat:.6f}"
    if place.crs == "GCJ02":
        return coords
    result = await _get(client, "v3/assistant/coordinate/convert", locations=coords, coordsys="gps")
    return result["locations"]


async def driving_path(start, end, *, geometry=False):
    """仅沿途搜索额外请求道路折线，普通算路维持原请求字段。"""
    async with httpx.AsyncClient(timeout=20) as client:
        params = {"origin": await _location(client, start), "destination": await _location(client, end),
                  "show_fields": "cost,polyline" if geometry else "cost"}
        if start.poi_id:
            params["origin_id"] = start.poi_id
        if end.poi_id:
            params["destination_id"] = end.poi_id
        result = await _get(client, "v5/direction/driving", **params)
    paths = result.get("route", {}).get("paths", [])
    if not paths:
        raise ValueError("高德未找到可用驾车路线。")
    return paths[0]


async def route(start, end):
    return leg_from_path(start, end, await driving_path(start, end))


def leg_from_path(start, end, path):
    from travel_agent.map_models import DriveLeg
    # 高德可能省略收费字段或返回空数组，此时仍保留可用的车程。
    try:
        tolls = float(path["cost"]["tolls"])
        if not math.isfinite(tolls) or tolls < 0:
            tolls = None
    except (KeyError, TypeError, ValueError):
        tolls = None
    return DriveLeg(tolls_cny=tolls, start=start, end=end, km=round(float(path["distance"])/1000, 1),
                    minutes=round(float(path["cost"]["duration"])/60), provider="amap")
