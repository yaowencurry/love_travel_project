"""航班只读取缓存报价。城市与机场代码分开处理，不能把上海市误锁定为虹桥机场。"""

import re
from typing import Any

from .client import SearchError
from .models import Offer, Search

CODES = {
    "上海": "SHA",
    "北京": "BJS",
    "杭州": "HGH",
    "广州": "CAN",
    "成都": "CTU",
    "深圳": "SZX",
    "南京": "NKG",
    "武汉": "WUH",
    "西安": "SIA",
    "重庆": "CKG",
    "三亚": "SYX",
    "厦门": "XMN",
    "香港": "HKG",
    "东京": "TYO",
    "伦敦": "LON",
    "大阪": "OSA",
    "纽约": "NYC",
    "新加坡": "SIN",
    "首尔": "SEL",
    "曼谷": "BKK",
    "巴黎": "PAR",
}
AIRPORT = {
    "浦东机场": "PVG",
    "上海浦东机场": "PVG",
    "虹桥机场": "SHA",
    "上海虹桥机场": "SHA",
    "大兴机场": "PKX",
    "北京大兴机场": "PKX",
    "首都机场": "PEK",
    "北京首都机场": "PEK",
    "成田机场": "NRT",
    "羽田机场": "HND",
}


def code(text: str) -> tuple[str, str]:
    """仅识别有依据的三字码与城市名，未知城市需用户确认。"""
    if text in AIRPORT:
        return AIRPORT[text], "AIRPORT"
    city = text.removesuffix("市")
    out = CODES.get(city, city.upper())
    if not re.fullmatch("[A-Z]{3}", out):
        raise SearchError("请使用已知城市或三字代码，例如上海 SHA、北京 BJS。")
    return (
        out,
        # 直接输入 SHA 指定虹桥，输入上海仍允许同城其他机场。
        "AIRPORT" if out in AIRPORT.values() and city.upper() == out else "CITY",
    )


def flight_arguments(q: Search) -> dict[str, Any]:
    src, src_kind = code(q.origin)
    dst, dst_kind = code(q.destination)
    if src == dst:
        raise SearchError("请检查航空出发地和目的地。")
    last = q.end or q.start
    if not 0 <= (last - q.start).days < 7:
        raise SearchError("机票查询日期范围为连续一至七天。")
    infants = sum(a < 2 for a in q.ages)
    if infants > q.adults:
        raise SearchError("婴儿数超过同行成人数，请核实。")
    return {
        "head": {"locale": "en-US", "language": "en", "currency": "CNY"},
        "route": {
            "departureCity": src,
            "arrivalCity": dst,
            "departureType": src_kind,
            "arrivalType": dst_kind,
        },
        "dates": {"departureStart": str(q.start), "departureEnd": str(last)},
        "tripType": "OW",
        "cabin": q.cabin,
        "passengers": {
            "adults": q.adults + sum(a >= 12 for a in q.ages),
            "children": sum(2 <= a < 12 for a in q.ages),
            "infants": infants,
        },
        "limit": 10,
        "filters": {"nonstopOnly": q.nonstop},
    }


def flight(row: dict[str, Any], q: Search) -> Offer:
    """校验去程日期和机场。单个成人的缓存价不能乘人数冒充多人实付总额。"""
    from .adapters import cents

    journey = row["journeys"][0]
    departure = journey["departure"]
    arrival = journey["arrival"]
    leave = journey["departureTime"]
    reach = journey["arrivalTime"]
    if not str(q.start) <= leave[:10] <= str(q.end or q.start):
        raise ValueError("航班日期不符")
    changes = journey.get("connectionCount")
    if q.nonstop and (
        changes != 0 or any(s.get("stopCount", 0) for s in journey["segments"])
    ):
        raise ValueError("不符合直飞")
    src, dst = departure["airportCode"], arrival["airportCode"]
    mismatch = any(
        code(text)[1] == "AIRPORT" and code(text)[0] != actual
        for text, actual in [(q.origin, src), (q.destination, dst)]
    )
    legs = journey["segments"]
    title = " / ".join(s["flightNumber"] for s in legs)
    amount = (
        cents(row.get("currentPrice"))
        if row.get("currency") == "CNY" and row.get("priceBasis") == "ADULT_UNIT_PRICE"
        else None
    )
    return Offer(
        id=f"f{leave[:10]}-{title}-{src}-{dst}",
        kind="flight",
        title=title,
        departure=src,
        arrival=dst,
        total=amount,
        basis="单成人缓存参考价，需重新核实",
        leave=leave,
        reach=reach,
        carrier=legs[0].get("airline", ""),
        transfers=changes,
        duration=journey.get("flightDurationMinutes"),
        mismatch=mismatch,
        link=row["bookingLinks"]["online"],
        labels=[row.get("cabinLabel") or "舱位未知"],
        terminal=departure.get("terminal") or "",
        arrival_terminal=arrival.get("terminal") or "",
        baggage=(row.get("baggageDescription") or "")[:480],
    )
