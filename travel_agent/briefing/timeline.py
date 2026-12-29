"""统一解析本地简易路线，保留用户给定的顺序与时长，不默认已获得地图路线。"""

import re
from dataclasses import dataclass

from .core import Context, clock, minute


@dataclass(frozen=True)
class Visit:
    name: str
    duration: int


@dataclass(frozen=True)
class Segment:
    visit: Visit
    start: int
    end: int


@dataclass(frozen=True)
class Route:
    origin: int
    stops: tuple[Visit, ...]
    gaps: tuple[int, ...]

    def schedule(self) -> tuple[Segment, ...]:
        """移动耗时只计算相邻两站之间，末站不添加虚构的返程。"""
        cursor = self.origin
        result = []
        for index, stop in enumerate(self.stops):
            end = cursor + stop.duration
            result.append(Segment(stop, cursor, end))
            cursor = end + (self.gaps[index] if index < len(self.gaps) else 0)
        return tuple(result)

    @property
    def end(self) -> int:
        return self.schedule()[-1].end

    def explain(self) -> str:
        return (
            " → ".join(f"{clock(s.start)} {s.visit.name}" for s in self.schedule())
            + f"，{clock(self.end)} 结束"
        )


def parse_route(c: Context) -> Route | None:
    """识别一行路线，缺省时长不猜测，转场只有用户提供时才计入。"""
    match = c.last(r"(?:路线|行程)\s*[: ]\s*(\d{1,2}:\d\d)\s*([^,。;\n]{1,260})")
    if not match:
        return None
    start, raw = match
    parts = re.split(r"\s*(?:→|->|、|再去)\s*", raw.strip())
    if not 2 <= len(parts) <= 12:
        return None
    stops = []
    for part in parts:
        item = re.fullmatch(r"([一-龥A-Za-z·]{1,16})\s*\(?([1-9]\d{0,2})分钟\)?", part)
        if not item:
            return None
        stops.append(Visit(item[1], int(item[2])))
    typical = c.number(r"(?<!打车)(?:每段|站间|转场)(\d{1,3})分钟") or 0
    gaps = [typical] * (len(stops) - 1)
    custom = c.last(r"各段交通([0-9、]+)分钟")
    if custom:
        gaps = [int(t) for t in custom[0].split("、")]
        if len(gaps) != len(stops) - 1:
            return None
    return Route(minute(start), tuple(stops), tuple(gaps))
