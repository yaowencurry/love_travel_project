"""当主报价渠道没有可用记录时，分别说明可核实的住宿地点与房价。"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo

from ..budget_intent import BudgetState
from ..planning_control import pause_point
from . import nearby_stays, roomesto
from .hotel_request import stay_summary
from .models import Search
from .hotel_discovery import ReviewLink
from .nearby_stays import HotelPlace


@dataclass
class DirectoryAnswer:
    message: str
    hotels: list[HotelPlace]
    review_links: list[ReviewLink] = field(default_factory=list)


def _line(p: HotelPlace, price: roomesto.ReferencePrice | None) -> str:
    """相邻价格与地址来自同一家酒店。没有链接时不引导点击预订。"""
    text = f"{p.name}，{p.address}，约 {p.meters} 米。"
    if price:
        tax = "含税" if price.tax_included else "税费另核"
        checked = price.checked_at.astimezone(ZoneInfo("Asia/Shanghai")).strftime("%m月%d日 %H:%M")
        label = "缓存参考价" if price.cached else "参考价"
        text += f"Roomesto 全程{label} ¥{price.total}（{tax}，北京时间 {checked}）。"
    return text


async def lookup(query: Search, state: BudgetState, avoid: tuple[str, ...],
                 progress: Callable[[str, str, str], None]) -> DirectoryAnswer | None:
    """价格缺失时仍可回答地理问题。禁网、限来源、设施或预算硬条件沿用原拒答。"""
    intent = state.intent
    if not intent or not nearby_stays.allowed(intent, query):
        return None
    if any(e.category == "lodging" and e.purpose == "cap" for e in state.expenses):
        return None
    await pause_point()
    progress("查找附近酒店", "正在用高德地图核对地标附近的酒店和距离。", "running")
    hotels = await nearby_stays.find_places(query, set(avoid) | set(intent.pricing.sold_out))
    if not hotels:
        progress("查找附近酒店", "没有取得可核实的周边酒店位置。", "degraded")
        return None
    await pause_point()
    rates = await roomesto.search(query, hotels)
    await pause_point()
    progress("核对周边酒店", f"高德地图核对了 {len(hotels)} 家酒店的位置，匹配到 {len(rates)} 家参考价。", "completed")
    # 只是按位置帮助用户比较，不用未核实的房价、车程、床型或儿童政策做推荐。
    hotels.sort(key=lambda p: (p.poi_id not in rates, p.meters))
    first = hotels[0]
    lead = "按距离先看" if not rates else "有匹配报价的酒店中，先看"
    title = f"{lead}{first.name.split('(')[0].split('（')[0]}。下列距离为高德地图上距{query.destination}的直线距离。"
    details = [_line(p, rates.get(p.poi_id)) for p in hotels]
    result = "未标价的酒店尚无同条件报价。" if rates else "暂未核实这几家的房价，不代表没房。"
    if len(rates) == len(hotels):
        result = "价格和房态以酒店确认为准。"
    reminder = "预订前请确认儿童能否同住及是否另收费。" if query.ages else "预订前请确认房型和入住条件。"
    tail = f"{result}{reminder}\n核价条件为{stay_summary(query)}。"
    return DirectoryAnswer("\n".join([title, *details, tail]), hotels)
