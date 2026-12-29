"""出行复核。只对本次传入的副本执行操作，校验完成后才交给页面提交。"""

from ..availability import (
    alternative,
    applies,
    blocked,
    option,
    rank,
    status,
)
from ..core import Action, Spec, require, result, terms
from ..models import Command, Result


def travel_note(c: Command) -> Result:
    """只分享改动和待核实提醒，省略档案、拒因和聊天历史。"""
    require(c)
    t = c.trip
    return result(
        c,
        "原路线"
        + "→".join(t.previous)
        + "，现改为"
        + "→".join(t.route)
        + "。请复核开放和余票。",
        "read",
    )


def ticket_sheet(c: Command) -> Result:
    """按当前日期和人数整理状态、余量和预算。"""
    require(c)
    t = c.trip
    return result(
        c,
        "\n".join(
            f"{r.place} {status(t, r)} {t.group}人 "
            + (str(r.price * t.group) + "元" if r.price is not None else "价格待核实")
            for r in t.tickets
            if applies(t, r)
        )
        or "无当日票况",
        "read",
    )


def route_risk(c: Command) -> Result:
    """仅对用户指定的需票地点做缺项提醒。"""
    require(c)
    t = c.trip
    return result(
        c,
        "、".join(
            k + "待查"
            for k in terms(c.value)
            if k in t.route
            and not any(r.place == k and applies(t, r) for r in t.tickets)
        )
        or "均有记录",
        "read",
    )


def route_time(c: Command) -> Result:
    """按路线逐站计算游玩与转场，并列出缺失项。"""
    require(c)
    t = c.trip
    rows = [
        o
        for o in t.options
        if o.name in t.route and o.ride is not None and o.stay is not None
    ]
    n = sum(o.ride + o.stay for o in rows)
    return result(
        c,
        f"已知{n}分钟，待补"
        + "、".join(k for k in t.route if k not in [o.name for o in rows]),
        "read",
    )


def route_cost(c: Command) -> Result:
    """总额只合计有单价的已排站点，未知金额另列。"""
    require(c)
    t = c.trip
    rows = [o for o in t.options if o.name in t.route and o.cost is not None]
    n = sum(o.cost * t.group for o in rows)
    return result(c, f"已知{n}元，另有{len(t.route) - len(rows)}站待核价", "read")


def fixed_check(c: Command) -> Result:
    """检查固定项是否被遗漏或挪动。"""
    require(c)
    t = c.trip
    if c.value not in t.pinned:
        raise ValueError("当前未固定该项。")
    return result(
        c,
        f"第{t.route.index(c.value) + 1}站"
        if c.value in t.route
        else "当前路线遗漏固定项",
        "read",
    )


def free_time(c: Command) -> Result:
    """从可用时间扣除指定地点的转场与游玩分钟。"""
    require(c)
    t = c.trip
    m = option(t, c.value)
    if t.window is None or m.ride is None or m.stay is None:
        raise ValueError("请补齐时长。")
    v = t.window - m.ride - m.stay
    return result(c, f"余下{v}分钟" if v >= 0 else f"超出{-v}分钟", "read")


def themes(c: Command) -> Result:
    """统计可选体验主题，查看是否过度集中。"""
    require(c)
    from collections import Counter

    counts = Counter(k for o in rank(c) for k in o.tags)
    return result(
        c, "、".join(f"{k}{v}处" for k, v in counts.most_common()) or "暂无主题", "read"
    )


def pick_two(c: Command) -> Result:
    """优先从体验标签互不重复的合格方案中选两处。"""
    require(c)
    rows = rank(c)
    pair = next(
        (
            (a, b)
            for i, a in enumerate(rows)
            for b in rows[i + 1 :]
            if not set(a.tags) & set(b.tags)
        ),
        None,
    )
    return result(
        c,
        pair[0].name + "和" + pair[1].name + "，体验不同"
        if pair
        else "暂缺不同类型候选",
        "read",
    )


def plan_b(c: Command) -> Result:
    """按当天受影响站点列出替代顺序及待核实项。"""
    require(c)
    t = c.trip
    return result(
        c,
        "\n".join(k + "：" + alternative(c, k) for k in t.route if k in blocked(t))
        or "无已知不可用站点",
        "read",
    )


def preflight(c: Command) -> Result:
    """核对不可用站点、固定项、反馈冲突和可选替代。"""
    require(c)
    t = c.trip
    bad = [k for k in t.route if k in blocked(t)]
    missing = [k for k in t.pinned if k not in t.route]
    rejected = [m.name for m in t.picks if m.verdict == "拒绝" and m.name in t.route]
    return result(
        c,
        "\n".join(
            k + "：" + "、".join(v)
            for k, v in [
                ("不可用", bad),
                ("固定项遗漏", missing),
                ("曾拒绝", rejected),
                ("替代待核实", [m.name for m in rank(c) if m.name not in t.route][:3]),
            ]
            if v
        )
        or "未发现已知冲突，请复核实际票况。",
        "read",
    )


actions = [
    Action(
        Spec(
            key="travel_note",
            area="出行复核",
            title="生成同行改排说明",
            goal="只分享改动和待核实提醒，省略档案、拒因和聊天历史",
            sample="给同行人",
        ),
        travel_note,
    ),
    Action(
        Spec(
            key="ticket_sheet",
            area="出行复核",
            title="生成购票核对单",
            goal="按当前日期和人数整理状态、余量和预算",
            sample="核对单",
        ),
        ticket_sheet,
    ),
    Action(
        Spec(
            key="route_risk",
            area="出行复核",
            title="检查没有票务资料的站点",
            goal="仅对用户指定的需票地点做缺项提醒",
            sample="故宫、前门",
        ),
        route_risk,
    ),
    Action(
        Spec(
            key="route_time",
            area="出行复核",
            title="合计已知路线耗时",
            goal="按路线逐站计算游玩与转场，并列出缺失项",
            sample="当天",
        ),
        route_time,
    ),
    Action(
        Spec(
            key="route_cost",
            area="出行复核",
            title="核算路线门票小计",
            goal="总额只合计有单价的已排站点，未知金额另列",
            sample="小计",
        ),
        route_cost,
    ),
    Action(
        Spec(
            key="fixed_check",
            area="出行复核",
            title="核对固定站点位置",
            goal="检查固定项是否被遗漏或挪动",
            sample="午餐",
        ),
        fixed_check,
    ),
    Action(
        Spec(
            key="free_time",
            area="出行复核",
            title="查看活动后剩余时间",
            goal="从可用时间扣除指定地点的转场与游玩分钟",
            sample="景山",
        ),
        free_time,
    ),
    Action(
        Spec(
            key="themes",
            area="出行复核",
            title="概览候选覆盖面",
            goal="统计可选体验主题，查看是否过度集中",
            sample="主题",
        ),
        themes,
    ),
    Action(
        Spec(
            key="pick_two",
            area="出行复核",
            title="给出差异化双备选",
            goal="优先从体验标签互不重复的合格方案中选两处",
            sample="对比",
        ),
        pick_two,
    ),
    Action(
        Spec(
            key="plan_b",
            area="出行复核",
            title="生成改排备用清单",
            goal="按当天受影响站点列出替代顺序及待核实项",
            sample="备用",
        ),
        plan_b,
    ),
    Action(
        Spec(
            key="preflight",
            area="出行复核",
            title="出发前综合复核",
            goal="核对不可用站点、固定项、反馈冲突和可选替代",
            sample="出发前",
        ),
        preflight,
    ),
]
