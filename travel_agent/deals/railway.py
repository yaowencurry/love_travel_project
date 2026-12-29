"""只读查询铁路 12306 公开售票页。仅解析无身份信息的车次、执行票价和席位。"""

import re
from datetime import UTC, datetime, timedelta
from time import monotonic

import httpx
from pydantic import BaseModel

from .client import QuoteUnavailable, SearchError
from .models import Offer, Results, Search
from .rail import station

BASE = "https://kyfw.12306.cn/otn/"
# 售票页价格段代码、余票字段下标、席别名称。未识别的新席别不猜价。
SEATS = {"O": (30, "二等座"), "M": (31, "一等座"), "9": (32, "商务座"), "1": (29, "硬座")}


class Schedule(BaseModel):
    result: list[str]
    map: dict[str, str]


def stations(script: str) -> tuple[dict[str, str], dict[str, str]]:
    """站名表是公开资源，只解析数据，禁止执行远端脚本。城市码允许同城多个车站。"""
    names, cities = {}, {}
    for item in script.split("@"):
        fields = item.split("|")
        if len(fields) >= 8 and re.fullmatch("[A-Z]{3}", fields[2]):
            names[fields[1]] = fields[2]
            cities[fields[2]] = fields[7]
    return names, cities


def ticket(raw: str, timetable: Schedule, cities: dict[str, str], q: Search) -> Offer | None:
    """票价每段十位，首位席别，随后五位以角计价。排除无座附加段和无票席别。"""
    a = raw.split("|")
    if len(a) < 40 or a[11] != "Y" or len(a[39]) % 10:
        return None
    for place, code in ((q.origin, a[6]), (q.destination, a[7])):
        actual = timetable.map.get(code)
        if not actual or (station(place.removesuffix("市")) != actual and
                          (place.endswith("站") or station(place.removesuffix("市")) != cities.get(code))):
            return None
    prices = {}
    for i in range(0, len(a[39]), 10):
        part = a[39][i:i+10]
        if part[0] not in SEATS or part[6] != "0" or not part[1:6].isdigit():
            continue
        index, seat = SEATS[part[0]]
        if a[index] == "有" or (a[index].isdigit() and int(a[index]) >= q.adults):
            if value := int(part[1:6]) * 10:
                prices[seat] = value
    if not prices:
        return None
    seat = min(prices, key=prices.get)
    leave = datetime.fromisoformat(f"{q.start}T{a[8]}")
    hours, minutes = map(int, a[10].split(":"))
    duration = hours * 60 + minutes
    reach = leave + timedelta(minutes=duration)
    if duration <= 0 or reach.strftime("%H:%M") != a[9]:
        return None
    return Offer(
        kind="train", id=f"rail-{a[3]}-{a[6]}-{a[7]}", title=a[3],
        departure=timetable.map[a[6]], arrival=timetable.map[a[7]],
        leave=leave.isoformat(timespec="minutes"), reach=reach.isoformat(timespec="minutes"),
        duration=duration, transfers=0, total=prices[seat], basis=f"成人单程 · {seat} / 人",
        seats=list(prices), labels=[f"{k} ¥{v/100:g}" for k, v in prices.items()],
        link=BASE + "leftTicket/init",
    )


# 站名资源更新较慢，仅缓存公开的车站字典，列车余票仍按每次查询重新获取。
_station_cache: tuple[float, tuple[dict[str, str], dict[str, str]]] | None = None


async def station_data(client: httpx.AsyncClient) -> tuple[dict[str, str], dict[str, str]]:
    global _station_cache
    if _station_cache and monotonic() - _station_cache[0] < 3600:
        return _station_cache[1]
    script = (await client.get("resources/js/framework/station_name.js")).raise_for_status()
    parsed = stations(script.text)
    if not parsed[0]:
        raise QuoteUnavailable("12306 站名表暂不可用，请稍后再试。")
    _station_cache = monotonic(), parsed
    return parsed


async def tickets(q: Search) -> Results:
    """先读取官方售票页公布的查询路径，仅允许同站点固定前缀。无售票数据不以公布价替代。"""
    if q.ages or (q.end and q.end != q.start):
        raise SearchError("12306 目前仅核对成人单日车票，请分别查询。")
    async with httpx.AsyncClient(base_url=BASE, trust_env=False, timeout=6) as client:
        page = (await client.get("leftTicket/init")).raise_for_status()
        path = re.search(r"""CLeftTicketUrl\s*=\s*['"](leftTicket/query[A-Z]?)['"]""", page.text)
        if not path:
            raise QuoteUnavailable("12306 查询暂不可用，请稍后再试。")
        names, cities = await station_data(client)
        try:
            start, end = [names[station(p.removesuffix("市"))] for p in (q.origin, q.destination)]
        except KeyError:
            raise SearchError("12306 未识别车站，请填写完整中文站名。") from None
        res = await client.get(path[1], params={
            "leftTicketDTO.train_date": str(q.start), "leftTicketDTO.from_station": start,
            "leftTicketDTO.to_station": end, "purpose_codes": "ADULT",
        })
        data = res.raise_for_status().json()
        if data.get("status") is not True or not data.get("data"):
            raise QuoteUnavailable("12306 未返回车次，请检查日期是否在预售期内。")
        schedule = Schedule.model_validate(data["data"])
    offers = []
    for row in schedule.result:
        try:
            if offer := ticket(row, schedule, cities, q):
                offers.append(offer)
        except (ValueError, OverflowError):
            continue
    if not offers:
        raise QuoteUnavailable("12306 未查到符合站点的在售座席价格，请核对车站和预售日期。")
    return Results(query=q, source="12306", checked=datetime.now(UTC), offers=offers[:20],
                   count=len(offers), notices=["按出发时间展示最多 20 班直达车，在售席别按成人单人计价，余票以 12306 为准。"])
