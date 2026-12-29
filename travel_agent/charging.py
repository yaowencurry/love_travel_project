"""沿实际道路采样，分别计算进站和离站路线，避免把直线距离当作绕行成本。"""
import math
import httpx
from travel_agent import amap
from travel_agent.map_models import ChargingStop, DriveRequest, Place


def sample_locations(steps):
    """累计近似道路长度，在三分之一、三分之二处插值，避免顶点密集区偏置。"""
    points, distances = [], []
    length = 0.
    for step in steps:
        for pair in step.get("polyline", "").split(";"):
            if not pair:
                continue
            lon, lat = map(float, pair.split(","))
            if points:
                x, y = points[-1]
                distance = math.hypot((lon-x)*math.cos(math.radians((lat+y)/2)), lat-y)
                if distance == 0:
                    continue
                length += distance
            points.append((lon, lat))
            distances.append(length)
    if not length:
        raise ValueError("高德未返回可用于沿途搜索的道路轨迹。")
    for fraction in (1/3, 2/3):
        target = length*fraction
        i = next(i for i,d in enumerate(distances) if d >= target)
        ratio = (target-distances[i-1])/(distances[i]-distances[i-1])
        x,y = points[i-1]
        lon,lat = points[i]
        yield Place(name="路线采样点", lon=x+(lon-x)*ratio, lat=y+(lat-y)*ratio, crs="GCJ02")


async def compare(req: DriveRequest) -> list[ChargingStop]:
    path = await amap.driving_path(req.start, req.end, geometry=True)
    direct = amap.leg_from_path(req.start, req.end, path)
    seen = {req.start.poi_id, req.end.poi_id}
    options = []
    failures = 0
    # 每个采样点最多核算两个不同站点。只有两段车程都可用才给出绕行量。
    for center in sample_locations(path.get("steps", [])):
        hits = await amap.nearby(center, "充电站")
        checked = 0
        for station in hits:
            if not station.poi_id or station.poi_id in seen:
                continue
            seen.add(station.poi_id)
            checked += 1
            try:
                arrival = await amap.route(req.start, station)
                onward = await amap.route(station, req.end)
                options.append(ChargingStop(direct=direct, arrival=arrival, onward=onward))
            except (ValueError, KeyError, httpx.HTTPError):
                failures += 1
            if checked == 2:
                break
    if failures and not options:
        raise ValueError("已找到充电站，但高德暂时未能核算经停车程，请重试。")
    return sorted(options, key=lambda item: (item.extra_minutes, item.extra_km))
