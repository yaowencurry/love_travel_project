"""方案评估。规则仅在有相应输入证据时参与规划。"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .core import Area, Context, Rule, clock, minute


@dataclass(frozen=True)
class Option:
    title: str
    cost: int
    minutes: int


def options(c: Context) -> list[Option]:
    """只比较用户给出的同口径金额与时长，不自动取得实时库存或报价。"""
    group = c.last(r"比选[: ]+([一-龥0-9、 ]{1,350})")
    if not group:
        return []
    items = []
    for token in group[0].split("、"):
        found = re.fullmatch(r"([一-龥]+)(\d{1,7})元(\d{1,5})分钟", token.strip())
        if not found:
            return []
        items.append(Option(found[1], int(found[2]), int(found[3])))
    return items if len(items) >= 2 else []


def frontier(c: Context) -> str | None:
    """比较所有报价，排除耗时与费用均不占优的选择。"""
    items = options(c)
    if items:
        bad = [
            x.title
            for x in items
            if any(
                y.cost <= x.cost and y.minutes <= x.minutes and (y.cost < x.cost or y.minutes < x.minutes)
                for y in items
            )
        ]
        if bad:
            return "仅比较同口径金额和耗时，可先排除 " + "、".join(bad) + "，若无障碍或舒适度不同需重评。"


def time_price(c: Context) -> str | None:
    """换算最快和最省钱路线之间每节省一小时的增量花费。"""
    items = options(c)
    if items:
        cheap = min(items, key=lambda x: (x.cost, x.minutes))
        fast = min(items, key=lambda x: (x.minutes, x.cost))
        if cheap.minutes > fast.minutes:
            unit = 60 * (fast.cost - cheap.cost) / (cheap.minutes - fast.minutes)
            return f"从{cheap.title}换{fast.title}，每省一小时多花 {unit:.2f} 元。"


def strict_limits(c: Context) -> str | None:
    """同时卡住硬性费用和耗时上限，列出合格候选。"""
    cost = c.number(r"费用上限(\d{1,7})(?![\d.])元")
    time = c.number(r"耗时最多(\d{1,7})(?![\d.])分钟")
    if not (cost and time):
        return None
    items = options(c)
    if items:
        names = "、".join(x.title for x in items if x.cost <= cost and x.minutes <= time)
        return f"符合限制 {names}，预订前核价。" if names else "无同时满足的选项，需调整预算或可用时间。"


def valuation(c: Context) -> str | None:
    """把时间按用户明确指定的价值折到费用里比较。"""
    rate = c.number(r"每小时值(\d{1,7})(?![\d.])元")
    if not (rate):
        return None
    items = options(c)
    if items:

        def weighted(x: Option) -> float:
            return x.cost + rate * x.minutes / 60

        best = min(items, key=weighted)
        return f"按你的时间价值推荐{best.title}，折算 {weighted(best):.2f} 元，实际报价仍是 {best.cost} 元。"


def relax_cost(c: Context) -> str | None:
    """在到达时限不可改的前提下找到最小预算增量。"""
    time = c.number(r"必须(\d{1,7})(?![\d.])分钟内")
    budget = c.number(r"最多花(\d{1,7})(?![\d.])元")
    if not (time and budget):
        return None
    items = options(c)
    if items:
        within = [x for x in items if x.minutes <= time]
        if within:
            cheap = min(within, key=lambda x: x.cost)
            if cheap.cost > budget:
                return f"在固定时限下，预算至少加 {cheap.cost - budget} 元可选{cheap.title}。需你确认才调整。"


def relax_duration(c: Context) -> str | None:
    """当预算不能提高时计算最少还需要多少时间。"""
    budget = c.number(r"预算锁定(\d{1,7})(?![\d.])元")
    time = c.number(r"原定(\d{1,7})(?![\d.])分钟")
    if not (budget and time):
        return None
    items = options(c)
    if items:
        allowed = [x for x in items if x.cost <= budget]
        if allowed:
            fastest = min(allowed, key=lambda x: x.minutes)
            if fastest.minutes > time:
                return f"维持预算可选{fastest.title}，至少多留 {fastest.minutes - time} 分钟。"


def weight_shift(c: Context) -> str | None:
    """按用户选择的省钱与节时相对权重归一化比较。"""
    weight = c.number(r"价格权重(\d{1,7})(?![\d.])%")
    if not (weight is not None):
        return None
    items = options(c)
    if items:
        if weight <= 100:
            low, high = min(x.cost for x in items), max(x.cost for x in items)
            short, long = min(x.minutes for x in items), max(x.minutes for x in items)

            def score(x: Option) -> float:
                return weight * (x.cost - low) / max(1, high - low) + (100 - weight) * (
                    x.minutes - short
                ) / max(1, long - short)

            order = sorted(items, key=score)
            return f"按价格 {weight}%、时间 {100 - weight}% 归一化比较，优先{order[0].title}，其次{order[1].title}。"


def uncertainty(c: Context) -> str | None:
    """同时考虑报价波动和金额上限，筛出涨价后仍可行的路线。"""
    rise = c.number(r"最多上涨(\d{1,7})(?![\d.])%")
    limit = c.number(r"支付上限(\d{1,7})(?![\d.])元")
    if not (rise and limit):
        return None
    items = options(c)
    if items:
        choices = [x.title for x in items if x.cost * (100 + rise) <= limit * 100]
        return (
            "考虑价格波动后的稳妥选项 " + "、".join(choices)
            if choices
            else "按该涨幅都可能超支，出发前需重新询价。"
        )


def group_trip(c: Context) -> str | None:
    """对比按人票价与整车计价，计算一辆包车何时更省钱。"""
    seats = c.number(r"包车限坐(\d{1,7})(?![\d.])人")
    public_match = c.last(r"([一-龥]+)按人")
    if not (seats and public_match):
        return None
    public = public_match[0]
    items = options(c)
    if items:
        car = next((x for x in items if x.title == "包车"), None)
        single = next((x for x in items if x.title == public), None)
        if car and single and single.cost:
            threshold = car.cost // single.cost + 1
            return (
                f"{threshold} 人起至 {seats} 人，整车比单买{public}票便宜。"
                if threshold <= seats
                else "在一车载客范围内，包车没有价格优势。"
            )


def arrival_rank(c: Context) -> str | None:
    """同一出发时刻下计算各方案到达时间并标记谁会迟到。"""
    start_match = c.last(r"统一(\d{1,2}:\d\d)出发")
    end_match = c.last(r"须(\d{1,2}:\d\d)前到")
    if not (start_match and end_match):
        return None
    start = minute(start_match[0])
    end = minute(end_match[0])
    items = options(c)
    if items:
        rows = []
        for x in sorted(items, key=lambda x: x.minutes):
            eta = start + x.minutes
            status = "可赶上" if eta <= end else f"晚{eta - end}分钟"
            rows.append(f"{x.title} {clock(eta)} {status}")
        return "，".join(rows)


area = Area(
    "方案评估",
    (
        Rule(
            "去掉又贵又慢的选项",
            frontier,
            "suggestion",
            "比选：大巴50元150分钟、高铁130元70分钟、包车300元90分钟",
        ),
        Rule(
            "为省时多花的代价",
            time_price,
            "suggestion",
            "比选：大巴50元150分钟、高铁130元70分钟、包车300元90分钟",
        ),
        Rule(
            "预算与时长联合筛选",
            strict_limits,
            "constraint",
            "比选：大巴50元150分钟、高铁130元70分钟、包车300元90分钟，费用上限150元，耗时最多100分钟",
        ),
        Rule(
            "按个人时间价值推荐",
            valuation,
            "suggestion",
            "比选：大巴50元150分钟、高铁130元70分钟、包车300元90分钟，每小时值90元",
        ),
        Rule(
            "不可行时预算最小放宽",
            relax_cost,
            "suggestion",
            "比选：大巴50元150分钟、高铁130元70分钟、包车300元90分钟，必须100分钟内，最多花80元",
        ),
        Rule(
            "不加钱时最少延期",
            relax_duration,
            "suggestion",
            "比选：大巴50元150分钟、高铁130元70分钟、包车300元90分钟，预算锁定80元，原定100分钟",
        ),
        Rule(
            "偏好权重排序",
            weight_shift,
            "suggestion",
            "比选：大巴50元150分钟、高铁130元70分钟、包车300元90分钟，价格权重30%",
        ),
        Rule(
            "价格上涨承受力",
            uncertainty,
            "suggestion",
            "比选：大巴50元150分钟、高铁130元70分钟、包车300元90分钟，最多上涨20%，支付上限140元",
        ),
        Rule(
            "包车人数分界",
            group_trip,
            "suggestion",
            "比选：公交40元120分钟、包车180元70分钟，包车限坐6人，公交按人",
        ),
        Rule(
            "按备选抵达时刻决策",
            arrival_rank,
            "constraint",
            "比选：大巴50元150分钟、高铁130元70分钟、包车300元90分钟，统一08:00出发，须09:20前到",
        ),
    ),
)
