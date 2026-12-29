"""自动调整。规则仅在有相应输入证据时参与规划。"""

from __future__ import annotations

from .core import Area, Context, Rule, clock, minute


def shorten(c: Context) -> str | None:
    """需腾出时间时按可压缩空间从大到小调整，保留各站下限。"""
    need = c.number(r"腾出(\d{1,7})(?![\d.])分钟")
    floor = c.number(r"每站至少(\d{1,7})(?![\d.])分钟")
    if not (need and floor):
        return None
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        left = need
        edits = []
        for visit in sorted(route.stops, key=lambda v: -v.duration):
            cut = min(left, max(0, visit.duration - floor))
            if cut:
                edits.append(f"{visit.name}减{cut}")
                left -= cut
        plan = "、".join(edits) or "没有可缩短的站点"
        return f"{plan} 分钟，仍缺 {left} 分钟；不压缩已短于下限的项目。"


def drop_one(c: Context) -> str | None:
    """找出满足赶车需求且损失游玩时间最少的一站。"""
    keep_match = c.last(r"保留([一-龥]+)")
    need = c.number(r"需要省出(\d{1,7})(?![\d.])分钟")
    if not (keep_match and need):
        return None
    keep = keep_match[0]
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        choices = [v for v in route.stops if v.name != keep and v.duration >= need]
        if choices:
            best = min(choices, key=lambda v: v.duration)
            return f"保留{keep}，可舍弃{best.name}，净停留释放 {best.duration} 分钟。删站后重查接驳。"
        return "没有满足条件的单站，保持必去项并重新分天。"


def late_skip(c: Context) -> str | None:
    """用最少删站数弥补延误，优先选择合计损失小的组合。"""
    delay = c.number(r"已延误(\d{1,7})(?![\d.])分钟")
    skip_match = c.last(r"可跳过([一-龥、]+)")
    if not (delay and skip_match):
        return None
    skip = skip_match[0]
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        from itertools import combinations

        allowed = [v for v in route.stops if v.name in skip.split("、")]
        for k in range(1, len(allowed) + 1):
            options = [g for g in combinations(allowed, k) if sum(v.duration for v in g) >= delay]
            if options:
                best = min(options, key=lambda g: sum(v.duration for v in g))
                cut = "、".join(v.name for v in best)
                return f"建议跳过{cut}，净省 {sum(v.duration for v in best)} 分钟。重新确认交通时间。"
        return "即使跳过所有可选站也无法弥补延误，先改查返程。"


def replace_stop(c: Context) -> str | None:
    """某站关闭时换成指定备选并重新估算结束时间。"""
    old_match = c.last(r"([一-龥]+)关闭")
    new_match = c.last(r"换成([一-龥]+)\d")
    length = c.number(r"换成[一-龥]+(\d{1,7})(?![\d.])分钟")
    if not (old_match and new_match and length):
        return None
    old = old_match[0]
    new = new_match[0]
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        from .timeline import Route, Visit

        if sum(v.name == old for v in route.stops) == 1:
            stops = tuple(Visit(new, length) if v.name == old else v for v in route.stops)
            return Route(route.origin, stops, route.gaps).explain() + "。暂按原交通时长，换址后重查。"


def swap(c: Context) -> str | None:
    """不改变各站停留时长的情况下预演换序。"""
    a_match = c.last(r"对调([一-龥]+)和")
    b_match = c.last(r"对调[一-龥]+和([一-龥]+)")
    if not (a_match and b_match):
        return None
    a = a_match[0]
    b = b_match[0]
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        from .timeline import Route

        stops = list(route.stops)
        names = [v.name for v in stops]
        if names.count(a) == names.count(b) == 1 and a != b:
            i, j = names.index(a), names.index(b)
            stops[i], stops[j] = stops[j], stops[i]
            return "沿用原各段耗时估计，" + Route(route.origin, tuple(stops), route.gaps).explain()


def insert_stop(c: Context) -> str | None:
    """中途临时加站时替换原段耗时，避免重复加交通。"""
    after_match = c.last(r"([一-龥]+)后插入")
    new_match = c.last(r"插入([一-龥]+)\d")
    visit = c.number(r"插入[一-龥]+(\d{1,7})(?![\d.])分钟")
    ride = c.number(r"两段各(\d{1,7})(?![\d.])分钟")
    if not (after_match and new_match and visit and ride is not None):
        return None
    after = after_match[0]
    new = new_match[0]
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        from .timeline import Route, Visit

        for i, stop in enumerate(route.stops[:-1]):
            if stop.name == after:
                stops = route.stops[: i + 1] + (Visit(new, visit),) + route.stops[i + 1 :]
                gaps = route.gaps[:i] + (ride, ride) + route.gaps[i + 1 :]
                return Route(route.origin, stops, gaps).explain()


def early_exit(c: Context) -> str | None:
    """判断在哪一站结束游览后离队才能赶上列车。"""
    train_match = c.last(r"同行须(\d{1,2}:\d\d)乘车")
    time = c.number(r"离队后需(\d{1,7})(?![\d.])分钟")
    if not (train_match and time):
        return None
    train = minute(train_match[0])
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        available = [s for s in route.schedule() if s.end <= train - time]
        if available:
            return f"最迟在{available[-1].visit.name}结束后离队，{clock(available[-1].end + time)} 到车站，另核检票时间。"
        return "没有一站能完整参加，建议改为出发前短暂会合。"


def skip_closed(c: Context) -> str | None:
    """剔除明确停开的地点并保留剩余路线顺序。"""
    closed_match = c.last(r"今日停开[: ]+([一-龥、]+)")
    if not (closed_match):
        return None
    closed = closed_match[0]
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        remaining = [v.name for v in route.stops if v.name not in closed.split("、")]
        if len(remaining) < len(route.stops):
            names = " → ".join(remaining)
            return (
                f"今天保留 {names}，停开项目移入候补，重新核实开放日期。"
                if names
                else "所有站均停开，需切换全天备选。"
            )


def rush_limit(c: Context) -> str | None:
    """用替代交通时长估计可以追回多少分钟并给出仍未弥补的缺口。"""
    cab = c.number(r"改打车每段(\d{1,7})(?![\d.])分钟")
    delay = c.number(r"误点(\d{1,7})(?![\d.])分钟")
    if not (cab and delay):
        return None
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        saving = sum(max(0, t - cab) for t in route.gaps)
        return (
            f"只替换较慢路段，可追回 {saving} 分钟，仍差 {max(0, delay - saving)} 分钟。另计等车费用和时间。"
        )


def late_start(c: Context) -> str | None:
    """不改末站离场时间时，反推每个游览点应按比例缩短的分钟。"""
    extra = c.number(r"想晚起(\d{1,7})(?![\d.])分钟")
    freeze_match = c.last(r"保持原结束")
    if not (extra and freeze_match):
        return None
    from .timeline import parse_route

    route = parse_route(c)
    if route:
        length = sum(v.duration for v in route.stops)
        if extra >= length:
            return "需要压缩的时间已超过可游览时长，无法保留全部站点。"
        from math import floor

        ratio = (length - extra) / length
        values = [floor(v.duration * ratio) for v in route.stops]
        for i in sorted(range(len(values)), key=lambda j: values[j] - route.stops[j].duration * ratio)[
            : length - extra - sum(values)
        ]:
            values[i] += 1
        if min(values) > 0:
            return (
                "按原比例缩短为 "
                + "、".join(f"{v.name}{t}分钟" for v, t in zip(route.stops, values))
                + "，预约项目请单独核对。"
            )


area = Area(
    "自动调整",
    (
        Rule(
            "按最短停留自动压缩",
            shorten,
            "suggestion",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，腾出40分钟，每站至少25分钟",
        ),
        Rule(
            "保留必去的删站建议",
            drop_one,
            "suggestion",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，保留西湖，需要省出25分钟",
        ),
        Rule(
            "延误补救组合",
            late_skip,
            "suggestion",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，已延误70分钟，可跳过茶园、夜市",
        ),
        Rule(
            "等位替换景点",
            replace_stop,
            "suggestion",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，茶园关闭，换成茶馆25分钟",
        ),
        Rule(
            "两站对调",
            swap,
            "suggestion",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，对调西湖和夜市",
        ),
        Rule(
            "插入新站重算转场",
            insert_stop,
            "suggestion",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，西湖后插入咖啡馆20分钟，两段各10分钟",
        ),
        Rule(
            "中途离队赶车",
            early_exit,
            "constraint",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，同行须12:00乘车，离队后需50分钟",
        ),
        Rule(
            "闭馆日移项",
            skip_closed,
            "suggestion",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，今日停开：茶园、夜市",
        ),
        Rule(
            "缩短转场补救",
            rush_limit,
            "suggestion",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，改打车每段8分钟，误点20分钟",
        ),
        Rule(
            "睡懒觉且保留返程",
            late_start,
            "suggestion",
            "路线：09:00 西湖60分钟→茶园45分钟→夜市30分钟，每段15分钟，想晚起30分钟，保持原结束",
        ),
    ),
)
