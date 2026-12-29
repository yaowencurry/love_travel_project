"""时间模拟。规则仅在有相应输入证据时参与规划。"""

from __future__ import annotations

from .core import Area, Context, Rule, clock, minute


def slip(c: Context) -> str | None:
    """整条路线顺延并计算抵达每个后续站的时刻。"""
    delay = c.number(r"晚出发(\d{1,7})(?![\d.])分钟")
    if not (delay):
        return None
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        from dataclasses import replace

        return "延误后按原顺序，" + replace(route, origin=route.origin + delay).explain()


def dwell(c: Context) -> str | None:
    """临时在一站多留只推迟之后的站点。"""
    name_match = c.last(r"([一-龥]+)多留")
    extra = c.number(r"多留(\d{1,7})(?![\d.])分钟")
    if not (name_match and extra):
        return None
    name = name_match[0]
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        steps = route.schedule()
        index = next((i for i, s in enumerate(steps) if s.visit.name == name), None)
        if index is not None:
            effects = [clock(s.start + extra) + " 到" + s.visit.name for s in steps[index + 1 :]]
            return "之前各站不变，" + "，".join(effects + [clock(route.end + extra) + " 结束"])


def crowding(c: Context) -> str | None:
    """对出发时刻落在高峰的转场逐段增加时间并更新后续高峰判断。"""
    start_match = c.last(r"高峰(\d{1,2}:\d\d)-")
    end_match = c.last(r"高峰\d+:\d+-(\d{1,2}:\d\d)")
    extra = c.number(r"每段额外(\d{1,7})(?![\d.])分钟")
    if not (start_match and end_match and extra):
        return None
    start = minute(start_match[0])
    end = minute(end_match[0])
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        count = 0
        for step in route.schedule()[:-1]:
            if start <= step.end + count * extra < end:
                count += 1
        return (
            f"{count} 段受影响，累计增加 {count * extra} 分钟，预计 {clock(route.end + count * extra)} 结束。"
        )


def checkin(c: Context) -> str | None:
    """从途中实际到达时间重算剩余游览并报告提前或落后。"""
    real_match = c.last(r"实际(\d{1,2}:\d\d)到")
    name_match = c.last(r"实际\d+:\d+到([一-龥]+)")
    if not (real_match and name_match):
        return None
    real = minute(real_match[0])
    name = name_match[0]
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        step = next((s for s in route.schedule() if s.visit.name == name), None)
        if step:
            diff = real - step.start
            status = "落后" if diff >= 0 else "提前"
            return f"比计划{status} {abs(diff)} 分钟，余下含本站 {route.end - step.start} 分钟，预计 {clock(route.end + diff)} 结束。"


def cutline(c: Context) -> str | None:
    """核实必须返程时能完整游玩的最后一站。"""
    end_match = c.last(r"(\d{1,2}:\d\d)必须返程")
    if not (end_match):
        return None
    end = minute(end_match[0])
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        steps = [s for s in route.schedule() if s.end <= end]
        if not steps:
            return "首站无法游完，需拆分游览或整体提前。"
        return f"可完整游览至{steps[-1].visit.name}，距返程还有 {end - steps[-1].end} 分钟。"


def queue_tail(c: Context) -> str | None:
    """避免每站几分钟的排队累加后耽误末班。"""
    wait = c.number(r"每站排队(\d{1,7})(?![\d.])分钟")
    if not (wait):
        return None
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        total = wait * len(route.stops)
        return f"总排队 {total} 分钟，末站预计 {clock(route.end + total)} 结束。提前取号能否节省需另核实。"


def idle(c: Context) -> str | None:
    """计算早到等待和真实离场时间。"""
    name_match = c.last(r"([一-龥]+)开门")
    opens_match = c.last(r"开门(\d{1,2}:\d\d)")
    if not (name_match and opens_match):
        return None
    name = name_match[0]
    opens = minute(opens_match[0])
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        step = next((s for s in route.schedule() if s.visit.name == name), None)
        if step and step.start < opens:
            gap = opens - step.start
            return f"{name}早到 {gap} 分钟，可安排早餐或延后出发。预计离开 {clock(step.end + gap)}，全程 {clock(route.end + gap)} 结束。"


def overlap(c: Context) -> str | None:
    """查找不可移动的私人时段覆盖了哪些游览和转场。"""
    a_match = c.last(r"会议(\d{1,2}:\d\d)-")
    b_match = c.last(r"会议\d+:\d+-(\d{1,2}:\d\d)")
    if not (a_match and b_match):
        return None
    a = minute(a_match[0])
    b = minute(b_match[0])
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        affected = [s.visit.name for s in route.schedule() if max(a, s.start) < min(b, s.end)]
        if a < b and max(a, route.origin) < min(b, route.end):
            names = "、".join(affected) or "转场"
            return f"会议影响{names}，先保留 {b - a} 分钟安静环境，避免边赶路边开会。"


def strain(c: Context) -> str | None:
    """找到连续游览首次超过个人体力线的具体时刻。"""
    cap = c.number(r"连续活动上限(\d{1,7})(?![\d.])分钟")
    if not (cap):
        return None
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        limit = route.origin + cap
        if limit < route.end:
            segment = next((s.visit.name for s in route.schedule() if s.start <= limit < s.end), "转场途中")
            return f"{clock(limit)} 在{segment}达到连续活动上限，建议此前安排休息。"


def return_home(c: Context) -> str | None:
    """把出门到首站与结束后回家都算入当天总时长。"""
    first = c.number(r"首段接送(\d{1,7})(?![\d.])分钟")
    end = c.number(r"末段送回(\d{1,7})(?![\d.])分钟")
    if not (first and end):
        return None
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        return f"从 {clock(route.origin - first)} 出门到 {clock(route.end + end)} 回到住处，总计 {route.end - route.origin + first + end} 分钟。"


area = Area(
    "时间模拟",
    (
        Rule(
            "出发延误传播",
            slip,
            "constraint",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，晚出发25分钟",
        ),
        Rule(
            "现场加时影响",
            dwell,
            "suggestion",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，茶园多留20分钟",
        ),
        Rule(
            "高峰交通放大",
            crowding,
            "warning",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，高峰09:45-11:00，每段额外20分钟",
        ),
        Rule(
            "按实际签到校时",
            checkin,
            "constraint",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，实际10:35到茶园",
        ),
        Rule(
            "宵禁前可完成清单",
            cutline,
            "warning",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，11:25必须返程",
        ),
        Rule(
            "逐站排队累积",
            queue_tail,
            "warning",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，每站排队12分钟",
        ),
        Rule(
            "早到待开门",
            idle,
            "suggestion",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，茶园开门10:45",
        ),
        Rule(
            "固定会议撞站",
            overlap,
            "warning",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，会议09:50-10:25",
        ),
        Rule(
            "连续活动疲劳线",
            strain,
            "warning",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，连续活动上限100分钟",
        ),
        Rule(
            "首末接送门到门耗时",
            return_home,
            "constraint",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，首段接送25分钟，末段送回35分钟",
        ),
    ),
)
