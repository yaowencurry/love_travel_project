"""铁路搜索与逐车站名核验。用户写了具体站名时不把同城其他站混入默认结果。"""

from datetime import datetime
from typing import Any

from .models import Offer, Search


def station(text: str) -> str:
    """规范常见繁简、空格和铁路站后缀，不删除东南西北方向。"""
    return (
        text.translate(
            str.maketrans(
                "臺東廣車橋蘇寧鄭長慶陽華漢陸龍門", "台东广车桥苏宁郑长庆阳华汉陆龙门"
            )
        )
        .replace(" ", "")
        .removesuffix("站")
        .lower()
    )


def rail_arguments(q: Search) -> dict[str, Any]:
    """只查询单程，逐个传入儿童年龄，出发日期为车站当地日。"""
    return {
        "head": {"locale": "zh-HK", "currency": "CNY"},
        "departureLocation": {"name": q.origin},
        "arrivalLocation": {"name": q.destination},
        "departureDate": str(q.start),
        "limit": 10,
        "passengers": [{"type": 2} for _ in range(q.adults)]
        + [{"type": 1, "age": n} for n in q.ages],
        "preference": {"directOnly": q.nonstop},
    }


def train(row: dict[str, Any], q: Search) -> Offer:
    """以每条车次实际出发到达信息为准。同一候选可能含多段，不能把起价当作每段票价。"""
    from .adapters import cents

    start, end = row["departure"]["name"], row["arrival"]["name"]
    leave, reach = row["departureDateTime"], row["arrivalDateTime"]
    duration = int(
        (datetime.fromisoformat(reach) - datetime.fromisoformat(leave)).total_seconds()
        / 60
    )
    parts = row["trainNumbers"]
    price = row.get("cheapestPrice") or {}
    transfers = row.get("transferCount", max(0, len(parts) - 1))
    if not parts or duration <= 0 or leave[:10] != str(q.start):
        raise ValueError("车次日期不符")
    if q.nonstop and transfers:
        raise ValueError("非直达")
    from .adapters import CENTERS

    def matches(request: str, actual: str) -> bool:
        expected = station(request.removesuffix("市"))
        return expected == station(actual) or (
            expected in CENTERS and station(actual).startswith(expected)
        )

    mismatch = not matches(q.origin, start) or not matches(q.destination, end)
    seat_sets = [
        {f["fareClass"] for f in seg.get("fares", []) if f.get("fareClass")}
        for seg in row.get("segments", [])
    ]
    return Offer(
        id="r" + str(row["offerId"]),
        kind="train",
        title=" / ".join(parts),
        total=cents(price) if price.get("currency") == "CNY" else None,
        departure=start,
        arrival=end,
        leave=leave,
        reach=reach,
        transfers=transfers,
        duration=duration,
        link=row["bookingLinks"]["online"],
        mismatch=mismatch,
        availability=row.get("availability") or "未知",
        seats=sorted(set.intersection(*seat_sets)) if seat_sets else [],
        basis="最低参考票价，人数及席别以商品页为准",
    )
