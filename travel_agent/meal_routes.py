"""自驾餐厅的路网复核。直线距离只负责缩小检索范围，不用来证明顺路或估算行车时间。"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import math
import os
import re

import httpx

from . import amap
from .activity_semantics import reaches
from .models import DayPlan
from .deals.geo import straight_km
from .deals.nearby_stays import _coordinates
from .dining_location import Coordinates
from .map_models import DriveLeg, Place
from .meal_planning import Match, Window, distinct_shops
from .planning_control import pause_point
from .trip_references import ReferenceItem

# 门店离任一当地落点要足够近，或同时满足两个绕行上限。未知路况时不把远店说成顺路。
NEAR_KM, NEAR_MIN = 3.0, 10
ON_WAY_KM, ON_WAY_MIN = 2.0, 6
MAX_EXTRA_KM, MAX_EXTRA_MIN = 4.0, 10
MAX_LOCAL_KM, MAX_LOCAL_MIN = 9.0, 16


@dataclass(frozen=True)
class Stop:
    name: str
    point: Coordinates
    city_center: bool = False

    def place(self) -> Place:
        return Place(name=self.name, lat=self.point[0], lon=self.point[1], crs="GCJ02")


@dataclass(frozen=True)
class Journey:
    start: Stop | None
    end: Stop | None


def driving_requested(interests: list[str], days: list[str]) -> bool:
    """仅在用户交通偏好或实际日程明确自驾时启用，拒绝把否定句当作授权。"""
    drive = r"(?:自驾|开车|驾车|租车自驾)"
    for texts in (interests, days):
        if any(re.search(r"(?:不想|不要|不再|不打算|不|避免|放弃|取消|无需)" + drive, t) for t in texts):
            return False
        if any(re.search(drive, text) for text in texts):
            return True
    return False


def returns_home(day: DayPlan, origin: str | None) -> bool:
    """原路返程才使用出发城市，不把异地结束、继续游览或取消返程解释成回家。"""
    if not origin:
        return False
    for clause in re.split(r"[，,。；;]", "。".join((day.title, day.afternoon, day.evening))):
        if re.search(r"(?:不|取消|暂缓|如果|若|改为|备用|备选).{0,6}(?:返|回)", clause):
            continue
        if reaches(origin, clause) or re.search(r"返程(?!票|车票|机票)|回家|返家|返(?!程|回)[一-鿿](?:后|休息|$)", clause):
            return True
    return False


async def city_center(origin: str | None) -> Stop | None:
    """只接受唯一市县行政中心，不发送住址、定位、聊天原文、家庭信息或住宿请求。"""
    if (not origin or not re.fullmatch(r"[一-鿿]{2,10}", origin)
            or re.search("小区|街道|地址|酒店|车站|家里|公司|学校|公寓|门牌|号楼|路口", origin)
            or not os.getenv("AMAP_WEB_SERVICE_KEY")):
        return None
    try:
        async with httpx.AsyncClient(timeout=4, trust_env=False) as client:
            data = await amap._get(client, "v3/config/district", keywords=origin, subdistrict=0)
        rows = [r for r in data["districts"] if r["name"] in {origin, origin+"市", origin+"县"}
                and r["level"] in {"city", "district"}]
        if len(rows) == 1:
            return Stop(rows[0]["name"]+"中心参考点", _coordinates(rows[0]["center"]), True)
    except (TimeoutError, ValueError, KeyError, TypeError, AttributeError, httpx.HTTPError):
        pass
    return None


def journey(slot: Window, points: dict[str, Coordinates], hotel: Stop | None,
            outbound: Stop | None, returning: Stop | None) -> Journey:
    """餐前最后一站到餐后第一站。未知景点不能用酒店冒充；最后一天退房后不再返回酒店。"""
    start = Stop(slot.before, points[slot.before]) if slot.before in points else None
    end = Stop(slot.after, points[slot.after]) if slot.after in points else None
    if not slot.before:
        # 到达后有午休和入住安排，以候选住处为当地起点。没有住宿时才用出发城市参考点。
        start = hotel or (outbound if slot.day == 1 and slot.meal == "lunch" and end else None)
    if not slot.after:
        end = returning or hotel
    if start and end and start.point == end.point:
        end = None
    return Journey(start, end)


class RoadBook:
    """会话内相同方向只请求一次。反向路段独立查，保留单行道和出入口导致的差别。"""
    def __init__(self):
        self.cache: dict[tuple[Coordinates, Coordinates], DriveLeg | None] = {}
        self.lock = asyncio.Lock()
        self.next_request = 0.0

    async def get(self, a: Stop, b: Stop) -> DriveLeg | None:
        key = (a.point, b.point)
        if key in self.cache:
            return self.cache[key]
        # 同一次行程中的出发和返程查路共用节奏。地图短暂限流时只补这一段，其余路线照常复用。
        loop = asyncio.get_running_loop()
        for attempt in range(2):
            async with self.lock:
                if key in self.cache:
                    return self.cache[key]
                await asyncio.sleep(max(0, self.next_request - loop.time()))
                self.next_request = loop.time() + 0.38
            try:
                async with asyncio.timeout(4):
                    leg = await amap.route(a.place(), b.place())
            except (ValueError, httpx.HTTPError, TimeoutError):
                if attempt == 0:
                    await asyncio.sleep(0.65)
                    continue
                break
            except (ArithmeticError, KeyError, TypeError, AttributeError):
                break
            if (leg.provider == "amap" and math.isfinite(leg.km) and leg.minutes >= 0 and leg.km >= 0
                    and leg.km + 0.5 >= straight_km(*a.point, *b.point)):
                self.cache[key] = leg
                return leg
            break
        self.cache[key] = None
        return None


def evaluate(shop: ReferenceItem, trip: Journey, first: DriveLeg | None, second: DriveLeg | None,
             direct: DriveLeg | None) -> Match | None:
    """比较 A→店→B 和 A→B。必须有本地一段，跨城大路段不能掩盖进店所需时间。"""
    local = []
    parts = []
    if first and trip.start and not trip.start.city_center:
        local.append(first)
        parts.append(f"从{trip.start.name}到店约 {first.km:g} 公里、{first.minutes} 分钟")
    if second and trip.end and not trip.end.city_center:
        local.append(second)
        parts.append(f"饭后去{trip.end.name}约 {second.km:g} 公里、{second.minutes} 分钟")
    if not local:
        return None
    closest = min(local, key=lambda leg: leg.minutes + leg.km)
    near = any(leg.km <= NEAR_KM and leg.minutes <= NEAR_MIN for leg in local)
    if not any(leg.km <= MAX_LOCAL_KM and leg.minutes <= MAX_LOCAL_MIN for leg in local):
        return None
    if trip.start and trip.end and first and second and direct:
        extra = max(0, first.minutes + second.minutes - direct.minutes)
        km = max(0.0, round(first.km + second.km - direct.km, 1))
        if extra > MAX_EXTRA_MIN or km > MAX_EXTRA_KM:
            return None
        if not near and (extra > ON_WAY_MIN or km > ON_WAY_KM):
            return None
        # 返程不推断用户家址，清楚注明比较终点；两段之和偶尔比直达更短，不宣称节省时间。
        for stop in (trip.start, trip.end):
            if stop.city_center:
                parts.append(("按出发地" if stop == trip.start else "按返程至") + stop.name + "估算")
        parts.append(f"比直达多约 {km:g} 公里、{extra} 分钟")
        score = extra + 1.5 * km + 0.35 * closest.minutes + 0.5 * closest.km
    elif near:
        if trip.start and trip.end:
            parts.append("全程绕行待核")
        score = closest.minutes + closest.km + (6 if trip.start and trip.end else 0)
    else:
        return None
    return Match(shop, score, "，".join(parts))


def shortlist(slot: Window, shops: list[ReferenceItem], points: dict[str, Coordinates],
              hotels: dict[str, Coordinates], outbound: Stop | None, returning: Stop | None
              ) -> list[tuple[ReferenceItem, Stop, Journey]]:
    """优先查靠近落点或位于两端之间的店。候选酒店未选定时只作明确标注的参考。"""
    ranked = []
    for shop in shops:
        if shop.name not in points:
            continue
        stop = Stop(shop.name, points[shop.name])
        stay = None
        if hotels and (slot.lodging or (slot.day > 1 and slot.meal == "lunch" and not slot.before)):
            name = min(hotels, key=lambda h: straight_km(*hotels[h], *stop.point))
            stay = Stop("候选住宿 " + name, hotels[name])
        trip = journey(slot, points, stay, outbound, returning)
        ends = [s for s in (trip.start, trip.end) if s]
        local = [straight_km(*s.point, *stop.point) for s in ends if not s.city_center]
        if not local or min(local) > MAX_LOCAL_KM:
            continue
        delta = 0.0
        if len(ends) == 2:
            delta = (sum(straight_km(*s.point, *stop.point) for s in ends)
                     - straight_km(*ends[0].point, *ends[1].point))
        ranked.append((min(local) + delta, shop, stop, trip))
    return [(s, p, t) for _, s, p, t in sorted(ranked, key=lambda row: row[0])[:8]]


async def road_pools(slots: list[Window], shops: list[ReferenceItem], points: dict[str, Coordinates],
                     hotels: dict[str, Coordinates], home: Stop | None, return_day: int | None
                     ) -> list[list[Match]]:
    """轮流核对每个餐次，限制全程请求总量和并发。超时仍返回已核实的选择。"""
    shops = distinct_shops(shops, points)
    choices = [slot for slot in slots if not slot.skip and slot.day == return_day]
    lists = [shortlist(slot, shops, points, hotels, home, home if choices and slot == choices[-1] else None)
             if not slot.skip else [] for slot in slots]
    pools: list[list[Match]] = [[] for _ in slots]
    book = RoadBook()
    try:
        async with asyncio.timeout(29):
            for index in range(8):
                await pause_point()
                for pool, candidates in zip(pools, lists):
                    if index >= len(candidates) or len(book.cache) >= 52:
                        continue
                    shop, stop, trip = candidates[index]
                    a, b = trip.start, trip.end
                    direct = await book.get(a, b) if a and b else None
                    first, second = await asyncio.gather(
                        book.get(a, stop) if a else asyncio.sleep(0, result=None),
                        book.get(stop, b) if b else asyncio.sleep(0, result=None))
                    if match := evaluate(shop, trip, first, second, direct):
                        pool.append(match)
    except TimeoutError:
        pass
    return pools
