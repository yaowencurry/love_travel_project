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
from . import brek, hotel_fx, hotel_region, hotel_reviews, hotel_value, nearby_stays, trivago
from .adapters import landmark
from .client import SearchError
from .geo import straight_km
from .hotel_directory import DirectoryAnswer
from .hotel_discovery import ReviewLink
from .hotel_rates import HotelRate, display_name
from .hotel_request import stay_summary
from .models import Search


@dataclass
class _Group:
    """同店跨渠道只合并展示，不把不同来源的餐食、税费和房型互相补全。"""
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
        lines = [f"{name}，{prefix}直线约 {label}。"]
        for base in self.rates:
            # 房型和平台分别成行，保持手机窄屏下每个金额与其条款相邻。
            lines.extend(_price(r, fx) + "。" for r in hotel_value.choices(base))
            if base.rating:
                lines.append(f"{base.source} 住客评分 {base.rating.score}/10（{base.rating.count} 条）。")
        return "\n".join(lines)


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
    terms = []
    if rate.capacity:
        terms.extend([f"最多 {rate.capacity} 人", "含税费" if rate.tax_included else "税费待核"])
    if rate.breakfast is not None:
        terms.append("含早" if rate.breakfast else "不含早")
    if rate.refundable is not None:
        terms.append("可退，期限待核" if rate.refundable else "不可退款")
    if rate.pay_on_site:
        terms.append("到店付款")
    if rate.extra_due:
        terms.append("另有到店费用待核")
    amount = hotel_value.money(rate.total, rate, fx)
    if rate.source == "trivago":
        info = "，".join(([rate.advertiser] if rate.advertiser else []) + terms)
        return f"trivago {amount}（税费待核）" + (f"，{info}" if info else "")
    room = _ROOM_NAMES.get(rate.room, rate.room)
    return f"Brek {amount}，{room}（{'，'.join(terms)}）" + hotel_value.discount(rate, fx)


def _lead(selected: list[_Group], query: Search, fx: hotel_fx.Reference | None) -> str:
    """只在两个房型的币种和税费口径相同时比较总价，不将跨平台列表价当成房型差价。"""
    first = selected[0].first
    name = first.place.name.split("(")[0] if first.place else display_name(first.name)
    if first.capacity:
        others = [g.first for g in selected[1:] if g.first.capacity and g.first.currency == first.currency
                  and g.first.tax_included and first.tax_included and g.first.total < first.total
                  and not (first.extra_due or g.first.extra_due)
                  and (g.first.breakfast, g.first.refundable) == (first.breakfast, first.refundable)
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


def _groups(query: Search, rows: list[HotelRate], price_first: bool = False) -> list[_Group]:
    """先按房型证据和距离选三家，再检索对应评价。检索结果不反过来改变原始排序。"""
    groups: list[_Group] = []
    def priority(r: HotelRate):
        if price_first:
            # 单独排列同币种、同类证据的全程价，列表价不抢占已核房型的推荐位。
            return r.capacity is None, not r.tax_included or r.extra_due, r.currency, r.total, r.meters(query)
        return r.capacity is None, r.meters(query), r.currency, r.total

    for row in sorted(rows, key=priority):
        group = next((g for g in groups if g.matches(row)), None)
        if not group:
            group = _Group(row)
            groups.append(group)
        if all(rate.source != row.source for rate in group.rates):
            group.rates.append(row)
    return groups[:3]


def _answer(query: Search, rows: list[HotelRate], fx: hotel_fx.Reference | None = None,
            reviews: dict[hotel_reviews.Property, hotel_reviews.Feedback] | None = None,
            state: BudgetState | None = None) -> DirectoryAnswer:
    """以可核对人数的房型优先，其次按距离，最多三家。房型上限不等于儿童免费政策。"""
    price_first = bool(state and state.intent and state.intent.pricing.sort == "price")
    selected = _groups(query, rows, price_first)
    links = []
    lead = ("优先看已核实人数的房型，同一币种和税费口径按全程价从低到高排列。"
            if price_first else _lead(selected, query, fx))
    lines = [lead, f"以下是距{query.destination}的直线距离和一间房全程参考价。"
             if landmark(query.destination) else "以下是距市中心参考点的直线距离和一间房全程参考价。"]
    plans = []
    for group in selected:
        rate = group.first
        page = hotel_reviews.property_for(rate)
        feedback = reviews.get(page) if reviews and page else None
        lines.append(group.line(query, fx))
        if feedback:
            name = feedback.local_name or (rate.place.name if rate.place else display_name(rate.name))
            lines.append(f"{name} · {feedback.summary(bool(query.ages))}")
            links.append(ReviewLink(name=name, slug=feedback.slug))
        if not feedback or not feedback.comments:
            lines.append("未核实到这家店的近期评论正文。")
        if plan := hotel_value.breakfast_plan(rate, feedback, query, fx):
            plans.append(plan)
            lines.append(plan.details + "。")
    cost = hotel_value.comparison(plans, query, state)
    if cost:
        lines.insert(1, cost)
    if query.ages and any(f.height_based for f in (reviews or {}).values()):
        lines.append("儿童早餐按身高分档，不能只按年龄估价。")
    if reviews and any(f.comments for f in reviews.values()):
        lines.append("住客自述中的套餐和优惠不代表本次权益，未核实历史实付价。")
    elif not reviews and not any(r.rating for g in selected for r in g.rates):
        lines.append("暂无可核实的住客反馈。")
    if any(r.source == "Brek" for g in selected for r in g.rates):
        lines.append("Brek 为渠道参考价，资格和结算价以平台复核为准。")
    checkins = {g.first.checkin for g in selected if g.first.capacity}
    if len(checkins) == 1 and (start := next(iter(checkins))):
        tip = f"Brek 标注 {start} 起入住。"
        if start > "12:00" and query.ages:
            tip += "若要中午回房休息，请先确认能否提前入住。"
        lines.insert(1, tip)
    if any(r.currency == "USD" for g in selected for r in g.rates):
        lines.append(f"按{fx.source} {fx.day} 参考汇率折算，1 美元约合 {fx.cny_per_usd} 元。"
                     if fx else "暂未取得有效汇率，美元报价保留原价。")
    stamp = datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%m月%d日 %H:%M")
    lines.append(f"{stay_summary(query)}（北京时间 {stamp} 查询）。")
    if any(r.source == "trivago" for g in selected for r in g.rates) and query.ages:
        lines.append("trivago 未回显儿童年龄，报价需再确认。")
    lines.append("预订前请确认房态、儿童同住及加收费用。" if query.ages else "预订前请确认房态和最终费用。")
    return DirectoryAnswer("\n".join(lines), [g.first.place for g in selected if g.first.place], links)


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
    if intent.pricing.sort not in ("original", "price") or intent.pricing.direct or any(
            e.category == "lodging" and e.purpose == "cap" for e in state.expenses):
        return None
    # 确认授权、渠道和硬条件后才允许补充城市坐标；不能将用户私有地图选点转发出去。
    if not (os.getenv("TRAVEL_TRIVAGO_ENABLED", "1") == "1" or os.getenv("TRAVEL_BREK_ENABLED", "1") == "1"):
        return None
    resolved = await hotel_region.locate(query)
    if not resolved:
        return None
    query = resolved
    blocked = set(avoid) | set(intent.pricing.sold_out)
    await pause_point()
    rows = await reference_rates(query, blocked, nearby_stays.allowed(intent, query), progress)
    # 只有取得美元报价才需要汇率。整段回答共用一次查询结果，历史消息不随汇率变化。
    if intent.pricing.require_breakfast or intent.pricing.require_refund:
        rows = hotel_value.eligible(rows, intent.pricing)
        if not rows:
            # 不能回退到未核实餐食和取消条件的列表价。
            return DirectoryAnswer("没有核实到满足本次早餐或退改要求的房型，未用其他价格替代。", [])
    if not rows:
        return None
    # 只查当前授权范围内匹配到的门店，评价与汇率并发。页面失效不能抹掉供应商价格。
    async def reference() -> hotel_fx.Reference | None:
        return await hotel_fx.rates.current() if any(r.currency == "USD" for r in rows) else None

    targets = [g.first for g in _groups(query, rows, intent.pricing.sort == "price")]
    progress("核对住客反馈和优惠", "正在核对门店、公开评价和早餐收费。", "running")
    fx, reviews = await asyncio.gather(reference(), hotel_reviews.fetch(targets))
    await pause_point()
    count = sum(bool(f.comments) for f in reviews.values())
    progress("核对住客反馈和优惠", f"展示 {len(targets)} 家酒店，核实到 {count} 家的近期评论正文。",
             "completed" if count else "degraded")
    return _answer(query, rows, fx, reviews, state)


async def reference_rates(query: Search, blocked: set[str], use_map: bool,
                          progress: Callable[[str, str, str], None] | None = None) -> list[HotelRate]:
    """共享已经授权的只读比价动作。调用方各自检查授权、房型硬条件和展示方式。"""
    tasks = {}
    if os.getenv("TRAVEL_TRIVAGO_ENABLED", "1") == "1" and query.adults + len(query.ages) <= 8:
        tasks["trivago"] = _fetch(trivago.search(query, blocked), 15)
    if os.getenv("TRAVEL_BREK_ENABLED", "1") == "1":
        tasks["Brek"] = _fetch(brek.search(query, blocked, use_map), 24)
    if not tasks:
        return []
    if progress:
        progress("核对酒店参考价", f"正在用{'、'.join(tasks)}核对全程房价。", "running")
    batches = await asyncio.gather(*tasks.values())
    await pause_point()
    rows = [r for batch in batches for r in batch]
    summary = "，".join(f"{name} 核实到 {len(batch)} 条参考价" for name, batch in zip(tasks, batches))
    if progress:
        progress("核对酒店参考价", summary + ("。" if rows else "，继续查其他来源。"),
             "completed" if rows else "degraded")
    return rows
