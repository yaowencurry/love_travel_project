"""单项酒店咨询的双来源比价。只展示参考价，缺少硬条件依据时交回原有查价流程。"""
from __future__ import annotations

import asyncio
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from ..budget_intent import BudgetState
from ..planning_control import pause_point
from . import brek, hotel_fx, nearby_stays, trivago
from .adapters import CENTERS, landmark
from .client import SearchError
from .geo import straight_km
from .hotel_directory import DirectoryAnswer
from .hotel_rates import HotelRate, display_name
from .hotel_request import stay_summary
from .models import Search


@dataclass
class _Group:
    """同一门店的两种价格并列展示，绝不把不同币种排序、合计或视为同一个房型。"""
    first: HotelRate
    rates: list[HotelRate] = field(default_factory=list)

    def matches(self, row: HotelRate) -> bool:
        # 名称相同仍可能是不同分店。要求坐标也接近，有地图纠偏时不能拿偏移坐标并店。
        base = self.first
        return (row.name.casefold() == base.name.casefold() and row.place == base.place
                and straight_km(base.latitude, base.longitude, row.latitude, row.longitude) <= 0.2)

    def line(self, query: Search, fx: hotel_fx.Reference | None) -> str:
        """保留高德门店正文格式以复用现有地图入口，其他来源不生成外站链接。"""
        p = self.first.place
        name = f"{p.name}，{p.address}" if p else display_name(self.first.name)
        distance = self.first.meters(query)
        label = f"{distance} 米" if distance < 1000 else f"{distance / 1000:.2f} 公里"
        prefix = "高德" if p else ""
        return f"{name}，{prefix}直线约 {label}。" + "。".join(_price(r, fx) for r in self.rates) + "。"


# 只翻译语义明确的完整房型名称，不由人数上限推断床型、景观或亲子设施。
_ROOM_NAMES = {
    "Deluxe Quadruple Room": "豪华四人房",
    "Standard Quadruple Room (City View)": "标准城景四人房",
    "Standard Quadruple Room (Mountain View)": "标准山景四人房",
    "Standard Triple Family Room": "标准三人家庭房",
    "Family Room": "家庭房",
}


def _price(rate: HotelRate, fx: hotel_fx.Reference | None) -> str:
    """保留渠道原币全程价，人民币原价直接展示，折算只用于本条消息。"""
    if rate.source == "trivago":
        return f"trivago ¥{rate.total}（税费待核）"
    terms = [f"最多 {rate.capacity} 人", "含税费" if rate.tax_included else "税费待核"]
    if rate.breakfast is False:
        terms.append("不含早")
    if rate.refundable is False:
        terms.append("不可退款")
    room = _ROOM_NAMES.get(rate.room, rate.room)
    amount = f"¥{rate.total}"
    if rate.currency == "USD":
        original = f"US${rate.total}"
        amount = f"约 ¥{fx.yuan(rate.total)}（{original}）" if fx else original
    return f"Brek {amount}，{room}（{'，'.join(terms)}）"


def _lead(selected: list[_Group], query: Search, fx: hotel_fx.Reference | None) -> str:
    """只在两个房型的币种和税费口径相同时比较总价，不将跨平台列表价当成房型差价。"""
    first = selected[0].first
    name = first.place.name.split("(")[0] if first.place else display_name(first.name)
    if first.capacity:
        others = [g.first for g in selected[1:] if g.first.capacity and g.first.currency == first.currency
                  and g.first.tax_included and first.tax_included and g.first.total < first.total
                  and g.first.meters(query) > first.meters(query)]
        if others:
            cheaper = min(others, key=lambda r: r.total)
            alternative = cheaper.place.name.split("(")[0] if cheaper.place else display_name(cheaper.name)
            # 用两项展示价相减，避免直接折算美元差额引入一分钱的舍入差异。
            difference = first.total - cheaper.total
            saving = f"可省 ¥{difference}"
            if first.currency == "USD":
                saving = (f"约省 ¥{fx.yuan(first.total) - fx.yuan(cheaper.total)}（US${difference}）"
                          if fx else f"可省 {difference} 美元")
            return (f"想住得近，先看{name}。{alternative}稍远，"
                    f"但按 Brek 的含税房价，全程{saving}。")
        return f"先看{name}，房型标注最多可住 {first.capacity} 人。"
    return f"先看{name}，在查到报价的酒店里距离较近。"


def _answer(query: Search, rows: list[HotelRate], fx: hotel_fx.Reference | None = None) -> DirectoryAnswer:
    """以可核对人数的房型优先，其次按距离，最多三家。房型上限不等于儿童免费政策。"""
    groups: list[_Group] = []
    for row in sorted(rows, key=lambda r: (r.capacity is None, r.meters(query), r.currency, r.total)):
        group = next((g for g in groups if g.matches(row)), None)
        if not group:
            group = _Group(row)
            groups.append(group)
        if all(rate.source != row.source for rate in group.rates):
            group.rates.append(row)
    selected = groups[:3]
    lines = [_lead(selected, query, fx), f"以下是距{query.destination}的直线距离和一间房全程参考价。"
             if landmark(query.destination) else "以下是距市中心参考点的直线距离和一间房全程参考价。"]
    lines.extend(g.line(query, fx) for g in selected)
    if any(r.currency == "USD" for g in selected for r in g.rates):
        lines.append(f"按{fx.source} {fx.day} 参考汇率折算，1 美元约合 {fx.cny_per_usd} 元。"
                     if fx else "暂未取得有效汇率，美元报价保留原价。")
    stamp = datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%m月%d日 %H:%M")
    lines.append(f"{stay_summary(query)}（北京时间 {stamp} 查询）。")
    if any(r.source == "trivago" for g in selected for r in g.rates) and query.ages:
        lines.append("trivago 未回显儿童年龄，报价需再确认。")
    lines.append("预订前请确认房态、儿童同住及加收费用。" if query.ages else "预订前请确认房态和最终费用。")
    return DirectoryAnswer("\n".join(lines), [g.first.place for g in selected if g.first.place])


async def _fetch(request: Awaitable[list[HotelRate]], seconds: int) -> list[HotelRate]:
    """两个来源独立计时。取消向上传递，单个接口出错不丢掉另一个已完成的报价。"""
    try:
        async with asyncio.timeout(seconds):
            return await request
    except (SearchError, TimeoutError, httpx.HTTPError, ValueError, ArithmeticError):
        return []


async def lookup(query: Search, state: BudgetState, avoid: tuple[str, ...],
                 progress: Callable[[str, str, str], None]) -> DirectoryAnswer | None:
    """仅在 hotel_search 验过本轮授权后进入。历史、单平台、硬条件及行程编排保持原有路径。"""
    intent = state.intent
    if not intent or not nearby_stays.allow_references(intent, query):
        return None
    if not landmark(query.destination) and query.destination.removesuffix("市") not in CENTERS:
        return None
    if intent.pricing.sort != "original" or intent.pricing.direct or any(
            e.category == "lodging" and e.purpose == "cap" for e in state.expenses):
        return None
    blocked = set(avoid) | set(intent.pricing.sold_out)
    await pause_point()
    tasks = {}
    if os.getenv("TRAVEL_TRIVAGO_ENABLED", "1") == "1" and query.adults + len(query.ages) <= 8:
        tasks["trivago"] = _fetch(trivago.search(query, blocked), 15)
    if os.getenv("TRAVEL_BREK_ENABLED", "1") == "1":
        tasks["Brek"] = _fetch(brek.search(query, blocked, nearby_stays.allowed(intent, query)), 24)
    if not tasks:
        return None
    progress("核对酒店参考价", f"正在用{'、'.join(tasks)}核对全程房价。", "running")
    batches = await asyncio.gather(*tasks.values())
    await pause_point()
    rows = [r for batch in batches for r in batch]
    summary = "，".join(f"{name} 核实到 {len(batch)} 条参考价" for name, batch in zip(tasks, batches))
    progress("核对酒店参考价", summary + ("。" if rows else "，继续查其他来源。"),
             "completed" if rows else "degraded")
    # 只有取得美元报价才需要汇率。整段回答共用一次查询结果，历史消息不随汇率变化。
    fx = await hotel_fx.rates.current() if any(r.currency == "USD" for r in rows) else None
    await pause_point()
    return _answer(query, rows, fx) if rows else None
