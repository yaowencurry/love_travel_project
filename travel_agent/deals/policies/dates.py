"""跨日期比价。只对已查到的候选执行，不会触发下单或重新联网。"""

from statistics import median

from ..compare import Board, amount, money, number, registry
from ..models import Results


def comparable(b: Board) -> list[Results]:
    """固定人数、儿童年龄、晚数、城市和搜索中心。不同日期不能作已订房型同价承诺。"""
    q = b.q

    def same(other):
        return (
            other.kind == "hotel"
            and q.destination == other.destination
            and q.center == other.center
            and other.adults == q.adults
            and sorted(other.ages) == sorted(q.ages)
            and q.end - q.start == other.end - other.start
            and q.start != other.start
        )

    groups = [r for r in b.r.related if r.source == b.r.source.source and same(r.query)]
    if not groups:
        raise ValueError("先保留同城市、同人数和晚数、其他日期的住宿报价。")
    return [b.r.source] + groups


def matrix(b: Board):
    """以供应商酒店标识匹配，缺失日期原样保留，不猜测原因。"""
    groups = comparable(b)
    return {
        o.id: [
            (str(g.query.start), v)
            for g in groups
            for v in g.offers
            if v.id == o.id and v.total is not None and v.availability in {"AVAILABLE", "QUOTED"}
        ]
        for o in b.rows
    }


def series(b: Board):
    values = matrix(b)
    b.keep(
        lambda o: (
            len(values[o.id]) >= 2
            and o.availability in {"AVAILABLE", "QUOTED"}
            and o.total is not None
        )
    )
    if not b.rows:
        raise ValueError("两个日期没有交集，建议查看缺报日期。")
    return values


def stay_calendar(b: Board):
    """同一酒店不同入住日的全程报价并排展示，房型仍需核实。"""
    v = matrix(b)
    b.show(
        lambda o: (
            "入住日对照："
            + "；".join(
                t + " " + money(x.total) for t, x in sorted(v[o.id], key=lambda p: p[0])
            )
        )
    )


def move_days(b: Board):
    """按每家酒店最低报价倒推最佳入住日期和相对本次的节省额。"""
    v = series(b)
    for o in b.rows:
        t, x = min(v[o.id], key=lambda pair: pair[1].total)
        b.note(o, f"最佳入住 {t}，比本次省 {money(o.total - x.total)}")


def date_floor(b: Board):
    """跨当前及保留结果逐日找出最低可用报价，注明样本范围。"""
    for g in comparable(b):
        price = min(
            (
                o
                for o in g.offers
                if o.total is not None and o.availability in {"AVAILABLE", "QUOTED"}
            ),
            key=lambda o: o.total,
            default=None,
        )
        b.say(
            str(g.query.start)
            + " 当页低价 "
            + (price.title + " " + money(price.total) if price else "待核实")
        )


def common_hotel(b: Board):
    """筛出所有已查日期均可比的同一酒店并显示交集数量。"""
    v = matrix(b)
    n = len(comparable(b))
    b.keep(lambda o: len(v[o.id]) == n)
    b.say(f"{n} 组日期交集 {len(b.rows)} 家")


def date_missing(b: Board):
    """逐店定位缺少可用报价的日期，避免把未返回误当售罄。"""
    v = matrix(b)
    days = {str(g.query.start) for g in comparable(b)}
    b.show(
        lambda o: (
            "缺报日期："
            + ("、".join(sorted(days - {t for t, x in v[o.id]})) or "无")
            + "，缺报不等于售罄"
        )
    )


def date_spread(b: Board):
    """按各日最高与最低价格相差比例排序，避免临时改期大幅涨价。"""
    v = series(b)

    def spread(o):
        prices = [x.total for t, x in v[o.id]]
        return (max(prices) - min(prices)) / min(prices) if min(prices) else None

    b.rank(spread)
    b.show(
        lambda o: (
            "跨日波动 " + (f"{spread(o):.1%}" if spread(o) != None else "基价不足")
        )
    )


def date_guarantee(b: Board):
    """仅保留所有已查日期都有报价且不超全程住宿上限的酒店。"""
    v = matrix(b)
    n = len(comparable(b))
    limit = amount(b.v)
    b.keep(lambda o: len(v[o.id]) == n and max(x.total for t, x in v[o.id]) <= limit)
    b.say("已按最坏房费筛选，缺报不参与。")
    b.show(lambda o: "最高 " + money(max(x.total for t, x in v[o.id])))


def move_penalty(b: Board):
    """输入已有交通改期总损失，只有省下的房费足以抵消时才建议改期。"""
    v = series(b)
    cost = amount(b.v)
    for o in b.rows:
        t, x = min(
            (pair for pair in v[o.id] if pair[0] != str(b.q.start)),
            key=lambda p: p[1].total,
        )
        net = o.total - x.total - cost
        b.note(
            o,
            f"{t} 改期净收益 {money(net)}"
            + ("，保留原日" if net <= 0 else "，可考虑改期"),
        )


def flex_dates(b: Board):
    """输入最多能前后移动的天数，找出范围内可省钱的日期。"""
    from datetime import date

    v = series(b)
    limit = number(b.v, 1, 365)
    b.show(
        lambda o: (
            "允许改期范围内："
            + (
                "、".join(
                    t
                    for t, x in v[o.id]
                    if abs((date.fromisoformat(t) - b.q.start).days) <= limit
                    and x.total < o.total
                )
                or "无更低价"
            )
        )
    )


def median_shift(b: Board):
    """仅用共同酒店的价格中位数对照，排除样本变动造成的误判。"""
    v = matrix(b)
    groups = comparable(b)
    common = [row for row in v.values() if len(row) == len(groups)]
    if not common:
        raise ValueError("没有共同样本。")
    for i, g in enumerate(groups):
        b.say(
            f"{g.query.start} 共同样本中位房费 "
            + money(median(row[i][1].total for row in common))
            + f"（{len(common)} 家）"
        )


def tax_change(b: Board):
    """把同店各日报价差额分解为税费和其余房价差额。"""
    v = series(b)
    for o in b.rows:
        for t, x in v[o.id]:
            if t != str(b.q.start):
                tax = x.tax - o.tax if x.tax is not None and o.tax is not None else None
                b.note(
                    o,
                    t
                    + " 税费变动 "
                    + money(tax)
                    + "，其余变动 "
                    + money(x.total - o.total - tax if tax is not None else None),
                )


def date_alert(b: Board):
    """按设定目标价汇总已查询到的低价日期和命中酒店，便于立即复核。"""
    v = matrix(b)
    limit = amount(b.v)
    for g in comparable(b):
        day = str(g.query.start)
        b.say(
            day
            + " 目标价命中："
            + (
                "、".join(
                    o.title
                    for o in b.rows
                    for t, x in v[o.id]
                    if t == day and x.total <= limit
                )
                or "无"
            )
        )


bind = registry("跨日期比价", ["hotel"])
rules = [
    bind(
        "stay_calendar",
        "同店多日报价日历",
        "同一酒店不同入住日的全程报价并排展示，房型仍需核实",
        "",
        stay_calendar,
    ),
    bind(
        "move_days",
        "改期能省多少",
        "按每家酒店最低报价倒推最佳入住日期和相对本次的节省额",
        "",
        move_days,
    ),
    bind(
        "date_floor",
        "比较各日期最低房费",
        "跨当前及保留结果逐日找出最低可用报价，注明样本范围",
        "",
        date_floor,
    ),
    bind(
        "common_hotel",
        "只看每天都有报价的酒店",
        "筛出所有已查日期均可比的同一酒店并显示交集数量",
        "",
        common_hotel,
    ),
    bind(
        "date_missing",
        "检查缺报日期",
        "逐店定位缺少可用报价的日期，避免把未返回误当售罄",
        "",
        date_missing,
    ),
    bind(
        "date_spread",
        "选择价格稳定的酒店",
        "按各日最高与最低价格相差比例排序，避免临时改期大幅涨价",
        "",
        date_spread,
    ),
    bind(
        "date_guarantee",
        "改期也能控制房费",
        "仅保留所有已查日期都有报价且不超全程住宿上限的酒店",
        "1000",
        date_guarantee,
    ),
    bind(
        "move_penalty",
        "扣除改签费再比较",
        "输入已有交通改期总损失，只有省下的房费足以抵消时才建议改期",
        "60",
        move_penalty,
    ),
    bind(
        "flex_dates",
        "仅在可请假范围内改期",
        "输入最多能前后移动的天数，找出范围内可省钱的日期",
        "7",
        flex_dates,
    ),
    bind(
        "median_shift",
        "识别普遍涨价的日期",
        "仅用共同酒店的价格中位数对照，排除样本变动造成的误判",
        "",
        median_shift,
    ),
    bind(
        "tax_change",
        "核对跨日税费影响",
        "把同店各日报价差额分解为税费和其余房价差额",
        "",
        tax_change,
    ),
    bind(
        "date_alert",
        "查找触发目标价的日期",
        "按设定目标价汇总已查询到的低价日期和命中酒店，便于立即复核",
        "500",
        date_alert,
    ),
]
