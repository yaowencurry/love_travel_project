"""核对两次模型给出的查价条件；代码不根据用户措辞增删查询渠道、品类或候选。"""
from __future__ import annotations

import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from ..harness.restore import Restore
from ..harness.routing import Work
from ..turn_intent import TurnIntent
from .client import SearchError, provider
from .adapters import LANDMARKS
from .models import Results, Search
from .parallel import Pair, two_modes
from .planning import Intent


def restore(intent: TurnIntent, archive: list[Results]) -> Restore:
    """只允许从当前会话按序恢复，保留价格时间、币种、库存和来源。"""
    state = Restore("", archive)
    p = intent.pricing
    if p.action == "history" and p.history_index <= len(archive) and not intent.reset:
        state.take("restore_quotes", "沿用历史报价", archive[-p.history_index], "已取出指定的历史报价")
    return state


def verified_query(text: str, intent: TurnIntent, query: Intent) -> Search:
    """查询授权必须来自本条消息，规划器不能擅自扩展第二个目的地、旅客、日期或供应商。"""
    p = intent.pricing
    if not (intent.access.prices and p.action == "search" and p.evidence.strip() and p.evidence in text):
        raise SearchError("本轮未授权实时查价，未发送查询。")
    if not p.supported or query.kind not in p.kinds or not query.adults or not query.start:
        raise SearchError("请明确单程交通或一间酒店的查价条件、日期和成人数。")
    if query.start < datetime.now(ZoneInfo("Asia/Shanghai")).date() or (query.kind != "hotel" and query.end):
        raise SearchError("请核对查询日期，交通只支持单程。")
    places = [query.destination] + ([query.origin] if query.kind != "hotel" else [])
    if any(not place.strip() or place.casefold() not in text.casefold() for place in places):
        raise SearchError("请在本轮明确写出查询城市、车站或机场。")
    if (query.start, query.end, query.adults) != (p.start, p.end, p.adults):
        raise SearchError("两次核对的日期或成人数不一致，本轮没有查询。")
    try:
        # 模型有时只提取了城市或简写站名。仅当原文有唯一匹配的完整地标才细化中心。
        if query.kind == "hotel":
            anchors = [key for key in LANDMARKS if key in text and query.destination in key]
            if len(anchors) == 1:
                query = query.model_copy(update={"destination": anchors[0]})
        return Search.model_validate(query.model_dump(exclude={"origin"} if query.kind == "hotel" else set()))
    except ValidationError:
        raise SearchError("请核对城市、日期和成人数。") from None


async def search(text: str, intent: TurnIntent, query: Intent) -> Pair:
    """只读查询，双渠道必须都通过校验才并行发送，旧的关键词比较策略不参与。"""
    first = verified_query(text, intent, query)
    only = intent.pricing.trip_only
    if set(intent.pricing.kinds) != {"train", "flight"}:
        return Pair("", primary=await provider.search(first, trip_only=only))
    second = verified_query(text, intent, query.model_copy(update={
        "kind":"flight" if first.kind == "train" else "train", "cabin":"Y", "nonstop":False,
    }))

    async def one(q: Search):
        try:
            return await provider.search(q, trip_only=only)
        except SearchError:
            return None

    a, b = await asyncio.gather(one(first), one(second))
    if not a and not b:
        raise SearchError("两种交通方式均未取得可核实报价。")
    return Pair("", primary=a or b, other=b if a else None)


def filtered(intent: TurnIntent, result: Results, avoid: tuple[str, ...]) -> Work:
    """筛选只处理报价副本，金额单位为分，缺少明确时长或中转证据时不推断满足硬约束。"""
    p = intent.pricing
    work = Work("", result, plan=intent.mode == "plan")
    excluded = set(avoid) | set(p.sold_out)
    if excluded:
        work.select("avoid", "已排除不适用候选", "按本轮反馈排除", lambda o: o.title not in excluded)
    if p.max_cny:
        work.select("cap", "价格上限", "按报价原口径筛选", lambda o: o.total is not None and o.total <= p.max_cny * 100)
    if p.max_minutes:
        work.select("duration", "时长上限", "按已核实时长筛选", lambda o: o.duration is not None and o.duration <= p.max_minutes)
    if p.direct:
        work.select("direct", "只看直达", "按中转次数筛选", lambda o: o.transfers == 0)
    if p.sort != "original":
        work.rows.sort(key=lambda o: (o.total if p.sort == "price" else o.duration) or float("inf"))
    return work
