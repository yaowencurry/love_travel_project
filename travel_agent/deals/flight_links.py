"""当站内机票工具不可用时，生成用户可主动打开的单程查询。此处不发起请求、不生成价格。"""

from base64 import urlsafe_b64encode
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel

from .air import code
from .models import Search

# 城市搜索保留同城机场。明确写出机场名或机场三字码时只查该机场。
# 与现有城市解析共用 code，避免把中文城市名直接作为 URL 参数传出。
_CITY_AIRPORTS = {
    "SHA": ("SHA", "PVG"), "BJS": ("PEK", "PKX"), "CTU": ("CTU", "TFU"),
    "SIA": ("XIY",), "TYO": ("HND", "NRT"), "OSA": ("KIX", "ITM", "UKB"),
    "LON": ("LHR", "LGW", "STN", "LTN", "LCY", "SEN"), "NYC": ("JFK", "LGA", "EWR"),
    "SEL": ("ICN", "GMP"), "BKK": ("BKK", "DMK"), "PAR": ("CDG", "ORY", "BVA"),
}
_CABINS = {"Y": 1, "W": 2, "C": 3, "F": 4}


class FlightLink(BaseModel):
    day: date
    url: str


class FlightAlternative(BaseModel):
    """独立于 Results，防止外站搜索入口进入比价、收藏或预算计算。"""

    status: Literal["external_search"] = "external_search"
    message: str
    links: list[FlightLink]


def _field(tag: int, value: bytes) -> bytes:
    """公开机票搜索链接的长度字段。机场、日期和单程段都小于 128 字节。"""
    if len(value) >= 128:
        raise ValueError("航线过长，无法生成单程查询。")
    return bytes((tag, len(value))) + value


def _airports(tag: int, place: str) -> bytes:
    airport, kind = code(place)
    # SHA 同时是城市码和虹桥机场码。直接填写三字码时尊重指定机场。
    explicit = kind == "AIRPORT" or (place.upper() == airport and airport in {"SHA", "CTU", "BKK"})
    codes = (airport,) if explicit else _CITY_AIRPORTS.get(airport, (airport,))
    return b"".join(_field(tag, b"\x08\x01" + _field(18, item.encode("ascii"))) for item in codes)


def flight_alternative(q: Search, message: str) -> FlightAlternative:
    """仅处理已校验的单程查价。逐日提供链接，避免把最晚出发日误用作返程。"""
    route = _airports(106, q.origin) + _airports(114, q.destination)
    # 乘机人类型仅区分成人、儿童和怀抱婴儿。链接不包含姓名、原始年龄或行程文本。
    people = b"\x40\x01" * q.adults + b"".join(
        bytes((64, 1 if age >= 12 else 2 if age >= 2 else 4)) for age in q.ages
    )
    links = []
    for offset in range(((q.end or q.start) - q.start).days + 1):
        day = q.start + timedelta(days=offset)
        # 搜索段只包含出发日、可选的零次中转限制和两端机场。
        leg = _field(18, day.isoformat().encode("ascii")) + (b"\x28\x00" if q.nonstop else b"") + route
        search = (
            b"\x08\x1c\x10\x02" + _field(26, leg) + people
            + bytes((72, _CABINS[q.cabin])) + b"\x70\x01\x98\x01\x02"
        )
        token = urlsafe_b64encode(search).decode("ascii").rstrip("=")
        links.append(FlightLink(day=day, url="https://www.google.com/travel/flights/search?hl=zh-CN&curr=CNY&tfs=" + token))
    return FlightAlternative(message=message, links=links)
