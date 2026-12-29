"""路线编排。规则仅在有相应输入证据时参与规划。"""

from __future__ import annotations

from .core import Area, Context, Rule, clock, minute


def timeline(c: Context) -> str | None:
    """将各站停留与转场顺序合成逐站到达时刻和完成时刻。"""
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        suffix = "（未计交通）" if not any(route.gaps) else ""
        return route.explain() + suffix


def backwards(c: Context) -> str | None:
    """固定必须结束的时间后计算全程最晚开始时间。"""
    end_match = c.last(r"必须(\d{1,2}:\d\d)结束")
    if not (end_match):
        return None
    end = minute(end_match[0])
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        return f"这条路线最晚 {clock(end - route.end + route.origin)} 开始，才可在 {clock(end)} 前完成。"


def focus_stop(c: Context) -> str | None:
    """有一站预约时重排首站出发和末站结束。"""
    name_match = c.last(r"预约([一-龥]+)\d")
    time_match = c.last(r"预约[一-龥]+(\d{1,2}:\d\d)")
    if not (name_match and time_match):
        return None
    name = name_match[0]
    time = minute(time_match[0])
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        target = next((s for s in route.schedule() if s.visit.name == name), None)
        if target:
            shift = time - target.start
            return f"为准时到{name}，改为 {clock(route.origin + shift)} 出发，全程随之调整至 {clock(route.end + shift)} 结束。"


def travel_share(c: Context) -> str | None:
    """识别移动时间占比和最值得改进的转场。"""
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        if any(route.gaps):
            i = route.gaps.index(max(route.gaps))
            return f"全程交通占 {sum(route.gaps) / (route.end - route.origin):.0%}，最耗时段为{route.stops[i].name}到{route.stops[i + 1].name}（{route.gaps[i]} 分钟）。先优化这里。"


def duplicate(c: Context) -> str | None:
    """指出重复出现的位置并区分闭环返程和中间重复。"""
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        names = [v.name for v in route.stops]
        for name in dict.fromkeys(names):
            positions = [str(i + 1) for i, v in enumerate(names) if v == name]
            if len(positions) > 1:
                order = "、".join(positions)
                hint = "确认是否需要闭环返程" if names[0] == name == names[-1] else "可考虑合并两次停留"
                return f"{name}在第 {order} 站重复出现，{hint}。"


def gap_check(c: Context) -> str | None:
    """明确缺少几段交通耗时并阻止输出不完整到达时间。"""
    gaps_match = c.last(r"各段交通([0-9、]+)分钟")
    stops_match = c.last(r"路线[: ]+\d+:\d+ ([一-龥0-9→]+)")
    if not (gaps_match and stops_match):
        return None
    gaps = gaps_match[0]
    stops = stops_match[0]
    missing = stops.count("→") - len(gaps.split("、"))
    if missing > 0:
        return f"还缺 {missing} 段交通时间，补齐后再计算到达时刻。"
    if missing < 0:
        return f"多填了 {-missing} 段交通时间，请核对是否含首末接驳。"


def split_days(c: Context) -> str | None:
    """用户希望拆两天时按游览时长找负担均衡的连续分界。"""
    split_match = c.last(r"拆成两天|分两天玩")
    if not (split_match):
        return None
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        lengths = [stop.duration for stop in route.stops]
        index = min(range(1, len(lengths)), key=lambda i: abs(sum(lengths[:i]) - sum(lengths[i:])))
        return f"按净游览时长，第一天到{route.stops[index - 1].name}为止，第二天从{route.stops[index].name}开始，两天各 {sum(lengths[:index])} 和 {sum(lengths[index:])} 分钟。"


def lunch_break(c: Context) -> str | None:
    """在最靠近目标时间的站间加入用餐并更新结束时刻。"""
    goal_match = c.last(r"午餐目标(\d{1,2}:\d\d)")
    length = c.number(r"午餐(\d{1,7})(?![\d.])分钟")
    if not (goal_match and length):
        return None
    goal = minute(goal_match[0])
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        best = min(route.schedule()[:-1], key=lambda s: abs(s.end - goal))
        return f"建议在{best.visit.name}后用餐，{clock(best.end)} 至 {clock(best.end + length)}，末站顺延至 {clock(route.end + length)} 结束。"


def reverse(c: Context) -> str | None:
    """按反方向重算顺序和时刻，清楚标明假定交通对称。"""
    reverse_match = c.last(r"倒过来走|试试反向")
    if not (reverse_match):
        return None
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        from .timeline import Route

        other = Route(route.origin, route.stops[::-1], route.gaps[::-1])
        return "假设双向交通相同，反向为 " + other.explain() + "。单行路需重查。"


def arrival_by_name(c: Context) -> str | None:
    """按朋友可以抵达的时间匹配第一处可全程参与的景点。"""
    join_match = c.last(r"朋友(\d{1,2}:\d\d)能到")
    if not (join_match):
        return None
    join = minute(join_match[0])
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        first = next((s for s in route.schedule() if s.start >= join), None)
        return (
            f"从 {clock(first.start)} 在{first.visit.name}集合，可完整参加余下行程。"
            if first
            else "朋友赶不上整站活动，另约最后一站附近碰面。"
        )


area = Area(
    "路线编排",
    (
        Rule(
            "连续路线排程", timeline, "constraint", "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟"
        ),
        Rule(
            "按末站截止倒推整条路线",
            backwards,
            "constraint",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，必须11:00结束",
        ),
        Rule(
            "固定中间站预约",
            focus_stop,
            "constraint",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，预约茶园11:00",
        ),
        Rule(
            "行程移动占比",
            travel_share,
            "suggestion",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，各段交通60、30分钟",
        ),
        Rule(
            "重复到访诊断", duplicate, "warning", "路线：09:00 西湖60分钟→茶园30分钟→西湖20分钟→灵隐寺60分钟"
        ),
        Rule(
            "分段交通完整性",
            gap_check,
            "warning",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，各段交通20分钟",
        ),
        Rule(
            "多日均衡拆分",
            split_days,
            "suggestion",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，拆成两天",
        ),
        Rule(
            "自动安插用餐",
            lunch_break,
            "suggestion",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，午餐目标10:40，午餐50分钟",
        ),
        Rule(
            "反向游览预演",
            reverse,
            "suggestion",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，倒过来走",
        ),
        Rule(
            "中途加入地点",
            arrival_by_name,
            "suggestion",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，朋友10:20能到",
        ),
    ),
)
