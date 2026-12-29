"""按官方工具的结构化字段解析。价格始终按服务端明确给出的单位，不猜测税费和余量。"""

import re
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from pydantic import ValidationError

from .client import SearchError, Structured
from .models import Offer, Point, Results, Search

# 坐标是公开的城市搜索参考点，用于初始检索，不能当作用户住址。
CENTERS = {
    "杭州": (30.25, 120.15),
    "北京": (39.9042, 116.4074),
    "上海": (31.2304, 121.4737),
    "广州": (23.1291, 113.2644),
    "深圳": (22.5431, 114.0579),
    "成都": (30.5728, 104.0668),
    "南京": (32.0603, 118.7969),
    "苏州": (31.2989, 120.5853),
    "西安": (34.3416, 108.9398),
    "重庆": (29.563, 106.5516),
    "安吉": (30.638, 119.68),
    "武汉": (30.5931, 114.3054),
    "厦门": (24.4798, 118.0894),
    "长沙": (28.2282, 112.9388),
    "三亚": (18.2528, 109.5119),
    "香港": (22.3193, 114.1694),
    "东京": (35.6812, 139.7671),
    "大阪": (34.6937, 135.5023),
    "新加坡": (1.3521, 103.8198),
    "伦敦": (51.5074, -0.1278),
    "巴黎": (48.8566, 2.3522),
}


# 公开地标的检索参考点，不代表酒店距离或用户位置。上海虹桥站坐标来自
# https://mapcarta.com/W70364443 。保留完整地名，不能把虹桥机场也当作火车站。
LANDMARKS = {
    "上海虹桥站": ("上海", (31.19603, 121.31620)),
    "上海虹桥火车站": ("上海", (31.19603, 121.31620)),
    # 同一乐园有两种常用地名。经纬度是园区参考点，不能据此断言到正门的车程。
    # https://mapcarta.com/W706599849
    "安吉HelloKitty乐园": ("安吉", (30.62364, 119.73577)),
    "杭州HelloKitty乐园": ("安吉", (30.62364, 119.73577)),
}


def landmark(name: str) -> str | None:
    """统一英文大小写及中英文空格，只匹配完整名称，不能误把另一座城市当目的地。"""
    label = "".join(name.split()).removesuffix("附近").casefold()
    return next((key for key in LANDMARKS if key.casefold() == label), None)


def hotel_area(destination: str) -> str:
    """统一酒店查询的区域描述。只去掉带城市名的“市中心”后缀，保留会展中心等具体地标。"""
    name = destination.strip().removesuffix("附近").strip()
    match = re.fullmatch(r"([一-鿿]{2,10})市中心", name)
    return match[1] if match else name


def hotel_center(q: Search) -> tuple[str, tuple[float, float]]:
    """两个供应商共用地名解析。地图选点优先，未知地标不退化为城市中心。"""
    place = hotel_area(q.destination).removesuffix("市")
    city, pair = LANDMARKS.get(landmark(place), (place, CENTERS.get(place)))
    if q.center:
        pair = (q.center.lat, q.center.lng)
    if not pair:
        raise SearchError("暂未定位该地点，请补充城市和地标全名，或在地图上选点。")
    return city, pair


def arguments(q: Search) -> dict[str, Any]:
    """酒店只能查一间房，儿童按实际年龄传递。目的地未知时要求地图选点。"""
    if q.kind == "flight":
        from .air import flight_arguments

        return flight_arguments(q)
    if q.kind == "train":
        from .rail import rail_arguments

        return rail_arguments(q)
    if q.kind != "hotel":
        raise SearchError("该类报价暂未开放。")
    if not q.end:
        raise SearchError("请补充离店日期。")
    city, pair = hotel_center(q)
    stay = {
        "checkIn": q.start.strftime("%Y%m%d"),
        "checkOut": q.end.strftime("%Y%m%d"),
        "adults": q.adults,
        "roomCount": 1,
    }
    if q.ages:
        stay["children"] = [{"age": age} for age in q.ages]
    return {
        "head": {
            "currency": "CNY",
            "locale": "zh-HK",
            "deviceType": "Desktop",
            "userCountryCode": "CN",
            "pos": "CN",
        },
        "destination": {"cityName": city, "latitude": pair[0], "longitude": pair[1]},
        "stay": stay,
        "filters": {"priceDisplay": "STAY_TOTAL_WITH_TAX"},
        "page": {"index": q.page, "size": 10},
    }


def cents(value: Any) -> int | None:
    """源站金额可能为数字或字符串。缺值、负数和非有限值不参与预算。"""
    if isinstance(value, dict):
        value = value.get("amount")
    try:
        amount = Decimal(str(value))
        if amount.is_finite() and 0 <= amount <= 10**9:
            return int((amount * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    except (ValueError, InvalidOperation):
        pass
    return None


def hotel(row: dict[str, Any], q: Search) -> Offer:
    """忽略纯文字的每晚税前价格，取入住全程含税价。无法校验晚数的条目不报总价。"""
    prices = row.get("prices") or {}
    rooms = row.get("availability") or {}
    loc = row.get("location") or {}
    coords = loc.get("coordinate") or {}
    rating = row.get("rating") or {}
    labels = [
        item["text"]
        for item in row.get("labels") or []
        if item.get("text") and item.get("kind") != "INCENTIVE"
    ]
    point = None
    if coords.get("latitude") is not None and coords.get("longitude") is not None:
        point = Point(
            lat=coords["latitude"],
            lng=coords["longitude"],
            system=coords.get("coordinateSystem") or "未知",
        )
    distance = re.search(
        r"([0-9.]+)\s*(公里|km|米|m)",
        str((loc.get("poiInfo") or {}).get("poiName", "")),
        re.IGNORECASE,
    )
    known = (
        prices.get("currency") == "CNY"
        and q.end
        and prices.get("dayCount") == (q.end - q.start).days
    )
    link = (
        ((row.get("actions") or {}).get("targetLink") or {}).get("online")
        or row.get("bookUrl")
        or ""
    )
    return Offer(
        id=f"h{row['hotelId']}",
        kind="hotel",
        title=row["name"]["display"],
        total=cents(prices.get("stayTotalWithTax")) if known else None,
        nightly=cents(prices.get("nightlyWithTax")) if known else None,
        pretax=cents(prices.get("stayTotalBeforeTax")) if known else None,
        tax=cents((prices.get("taxes") or {}).get("stayTotal")) if known else None,
        nights=prices.get("dayCount"),
        score=rating.get("score") if rating.get("fullScore") == 5 else None,
        grades=(row.get("star") or {}).get("value"),
        reviews=rating.get("reviewCount"),
        subs={
            v["type"]: v["score"]
            for v in rating.get("subScores") or []
            if v.get("score") is not None
        },
        address=loc.get("address") or "",
        city=loc.get("cityName") or "",
        location=point,
        link=link,
        distance=float(distance[1]) / (1000 if distance[2] in ("米", "m") else 1)
        if distance
        else None,
        labels=labels[:20],
        availability=rooms.get("status") or "未知",
        remaining=rooms.get("remainingRooms"),
    )


def normalize(q: Search, response: Structured) -> Results:
    """逐项容错。结构全部失效与明确空结果是两种不同状态。"""
    data = response.data or {}
    from .air import flight
    from .rail import train

    parse, field = {
        "hotel": (hotel, "hotels"),
        "train": (train, "offers"),
        "flight": (flight, "deals"),
    }[q.kind]
    rows = data.get(field)
    if not isinstance(rows, list):
        raise SearchError("返回格式变化，暂时无法核实报价。")
    offers = {}
    for row in rows[:20]:
        try:
            item = parse(row, q)
            if item.title and item.link:
                offers.setdefault(item.id, item)
        except (KeyError, ValueError, TypeError, AttributeError, ValidationError):
            continue
    if rows and not offers:
        raise SearchError("缺少可验证的商品链接，请稍后再查。")
    notes = []
    if len(offers) < len(rows):
        notes.append("部分重复或缺少依据的商品已隐藏。")
    if any(o.mismatch for o in offers.values()):
        notes.append("含不同站点的备选，已标出并放到最后，请核对出发和到达站。")
    if not rows:
        notes.append("没有匹配的报价，不能据此判断售罄。")
    return Results(
        query=q,
        checked=datetime.now(UTC),
        offers=sorted(offers.values(), key=lambda o: o.mismatch),
        notices=notes,
        count=(data.get("pagination") or {}).get("totalCount"),
    )
