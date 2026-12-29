"""酒店位置与出行时间。只对已查到的候选执行，不会触发下单或重新联网。"""

from datetime import datetime, timedelta

from travel_agent.map_models import DriveLeg

from ..compare import Board, minutes, number, registry


def routes(b: Board) -> dict[str, list[DriveLeg]]:
    """只对完整的同一组地点比较。避免把未查车程的酒店当作零分钟。"""
    data = {j.id: j.legs for j in b.r.journeys if j.id in b.r.chosen}
    if not data:
        raise ValueError("先勾选酒店，在上方比较到景点的车程。")
    b.keep(lambda o: o.id in data)
    if not b.rows:
        raise ValueError("当前筛选没有已查车程的酒店，请移除冲突条件。")
    pattern = None
    for o in b.rows:
        legs = data[o.id]
        points = [(x.end.lat, x.end.lon, x.end.crs) for x in legs]
        if pattern is not None and points != pattern:
            raise ValueError("请使用相同的地点重新计算。")
        pattern = points
        if any(
            x.start.name != o.title
            or not 0 <= x.km <= 30000
            or not 0 <= x.minutes <= 43200
            for x in legs
        ):
            raise ValueError("起点或车程已失效，请重新计算。")
    return data


def stop(x: DriveLeg) -> str:
    return x.end.name.split(" · ")[0]


def clock(value: str) -> datetime:
    """使用同一城市的当地时间，不自行推断航班或车票所在时区。"""
    try:
        return datetime.strptime(value, "%H:%M")
    except ValueError:
        raise ValueError("时间请用 24 小时制，例如 08:30。") from None


def shift(time: str, offset: int) -> str:
    start = clock(time)
    end = start + timedelta(minutes=offset)
    delta = (end.date() - start.date()).days
    return (f"{delta:+}天 " if delta else "") + end.strftime("%H:%M")


def visits(b: Board, n: int) -> list[int]:
    """按地图添加顺序输入访问次数，不假设沿途访问或逆向路况。"""
    counts = [int(number(v, 0, 30)) for v in words_ordered(b.v) if v.isdecimal()]
    if len(counts) != n or len(words_ordered(b.v)) != n or not sum(counts):
        raise ValueError("按地图地点顺序填写每处访问次数，用逗号隔开。")
    return counts


def words_ordered(text: str) -> list[str]:
    return [s.strip() for s in text.replace("，", ",").split(",")]


def day_base(b: Board):
    """每天从酒店出发一次，比较全部首站的单程耗时之和。"""
    d = routes(b)

    def total(o):
        return sum(x.minutes for x in d[o.id])

    b.rank(total)
    b.show(lambda o: "各天出发共 " + minutes(total(o)))


def bottleneck(b: Board):
    """带老人出行时优先压低最久的一段，并指出影响最大的地点。"""
    d = routes(b)

    def worst(o):
        return max(d[o.id], key=lambda x: x.minutes)

    b.rank(lambda o: worst(o).minutes)
    b.show(lambda o: f"最久一段 {stop(worst(o))}，{worst(o).minutes} 分钟")


def morning_limit(b: Board):
    """只保留所有首站均在指定分钟内的住处，列出超时地点。"""
    d = routes(b)
    limit = number(b.v, 1, 1440)
    bad = [
        o.title + "→" + stop(x) for o in b.rows for x in d[o.id] if x.minutes > limit
    ]
    b.say("超时地点：" + ("、".join(bad) or "无"))
    b.keep(lambda o: all(x.minutes <= limit for x in d[o.id]))


def best_each(b: Board):
    """如果考虑换酒店，逐站找出省时的住处及可节约分钟。"""
    d = routes(b)
    for i, x in enumerate(d[b.rows[0].id]):
        ordered = sorted(b.rows, key=lambda o: d[o.id][i].minutes)
        low = d[ordered[0].id][i].minutes
        b.say(
            stop(x)
            + " 本站最快："
            + "、".join(o.title for o in ordered if d[o.id][i].minutes == low)
            + f"，最多省 {d[ordered[-1].id][i].minutes - low} 分钟"
        )


def focus_stop(b: Board):
    """按输入的关键地点独立排序，重名时提示缩小范围。"""
    d = routes(b)
    indices = [i for i, x in enumerate(d[b.rows[0].id]) if b.v in x.end.name]
    if len(indices) != 1:
        raise ValueError("请输入唯一匹配的地图地点。")

    def main(o):
        return d[o.id][indices[0]]

    b.rank(lambda o: main(o).minutes)
    b.show(lambda o: f"优先抵达 {stop(main(o))}，{main(o).minutes} 分钟")


def repeat_stop(b: Board):
    """按地图地点顺序输入各自次数，常去的地点权重更高。"""
    d = routes(b)
    weights = visits(b, len(d[b.rows[0].id]))

    def cost(o):
        return sum(x.minutes * n for x, n in zip(d[o.id], weights))

    b.rank(cost)
    b.show(lambda o: "按到访频次共 " + minutes(cost(o)))


def leave_for(b: Board):
    """输入预约时间和入场提前量，按地点给出最迟出发时间。"""
    d = routes(b)
    t, pad = b.fields(2)
    extra = int(number(pad, 0, 720))
    b.show(
        lambda o: (
            "最迟出发："
            + "；".join(stop(x) + " " + shift(t, -x.minutes - extra) for x in d[o.id])
        )
    )


def arrival_estimate(b: Board):
    """为每天同一时刻离开酒店的行程列出到达时间，提醒跨日。"""
    d = routes(b)
    b.show(
        lambda o: (
            "预计抵达："
            + "；".join(stop(x) + " " + shift(b.v, x.minutes) for x in d[o.id])
        )
    )


def daylight(b: Board):
    """输入出发时间、闭园时间和最低游玩分钟，找出当天还来得及的景点。"""
    d = routes(b)
    a, z, m = b.fields(3)
    span = int((clock(z) - clock(a)).total_seconds() / 60)
    if span <= 0:
        raise ValueError("请填写同一天的开放时间。")
    b.show(
        lambda o: (
            "可游玩："
            + "；".join(
                stop(x)
                + (
                    f" 剩 {span - x.minutes} 分钟"
                    if span - x.minutes >= number(m, 1, 1440)
                    else " 时间不足"
                )
                for x in d[o.id]
            )
        )
    )


def delay_risk(b: Board):
    """按自己预留的拥堵百分比和单段上限分钟标出风险路段。"""
    from math import ceil

    d = routes(b)
    a, z = b.fields(2)
    factor = 1 + number(a, 0, 300) / 100
    b.show(
        lambda o: (
            "拥堵情景（非实时）："
            + "；".join(
                stop(x)
                + f" {ceil(x.minutes * factor)} 分"
                + (
                    " 超时"
                    if ceil(x.minutes * factor) > number(z, 1, 1440)
                    else " 可达"
                )
                for x in d[o.id]
            )
        )
    )


def change_base(b: Board):
    """输入搬运行李和换房耗时，比较固定住处与每天选最快酒店的理论节约上限。"""
    d = routes(b)
    same = min(sum(x.minutes for x in d[o.id]) for o in b.rows)
    split = sum(
        min(d[o.id][i].minutes for o in b.rows) for i in range(len(d[b.rows[0].id]))
    )
    b.say(
        f"换房理论最多省 {same - split} 分钟，扣除一次搬家后最多净省 {max(0, same - split - int(number(b.v, 0, 720)))} 分钟，未核分晚房价。"
    )


def trip_balance(b: Board):
    """找出各天出发耗时波动最小的住处，同时展示最短和最长耗时。"""
    d = routes(b)

    def span(o):
        return sorted(x.minutes for x in d[o.id])

    b.rank(lambda o: span(o)[-1] - span(o)[0])
    b.show(
        lambda o: (
            f"每天相差 {span(o)[-1] - span(o)[0]} 分，范围 {span(o)[0]}–{span(o)[-1]} 分"
        )
    )


def detour(b: Board):
    """对照同站最短道路距离，定位各酒店多走的路程。"""
    d = routes(b)
    base = [min(d[o.id][i].km for o in b.rows) for i in range(len(d[b.rows[0].id]))]
    b.show(
        lambda o: "；".join(
            f"{stop(x)} 多走 {x.km - low:.1f} 公里" for x, low in zip(d[o.id], base)
        )
    )


def station_margin(b: Board):
    """输入车站关键词、离店时刻、发车时刻与安检分钟，判断是否赶得上当天列车。"""
    d = routes(b)
    key, a, z, m = b.fields(4)
    indices = [i for i, x in enumerate(d[b.rows[0].id]) if key in x.end.name]
    if len(indices) != 1:
        raise ValueError("请指定已添加的唯一车站。")
    span = int((clock(z) - clock(a)).total_seconds() / 60) - int(number(m, 0, 360))
    b.show(
        lambda o: (
            f"进站余量 {span - d[o.id][indices[0]].minutes} 分钟"
            + ("，建议提前走" if span < d[o.id][indices[0]].minutes else "")
        )
    )


bind = registry("酒店位置与出行时间", ["hotel"])
rules = [
    bind(
        "day_base",
        "按每天首站选住处",
        "每天从酒店出发一次，比较全部首站的单程耗时之和",
        "",
        day_base,
    ),
    bind(
        "bottleneck",
        "照顾最远的一天",
        "带老人出行时优先压低最久的一段，并指出影响最大的地点",
        "",
        bottleneck,
    ),
    bind(
        "morning_limit",
        "限制每天的通勤",
        "只保留所有首站均在指定分钟内的住处，列出超时地点",
        "28",
        morning_limit,
    ),
    bind(
        "best_each",
        "各景点分别住哪里",
        "如果考虑换酒店，逐站找出省时的住处及可节约分钟",
        "",
        best_each,
    ),
    bind(
        "focus_stop",
        "优先照顾指定地点",
        "按输入的关键地点独立排序，重名时提示缩小范围",
        "灵隐寺",
        focus_stop,
    ),
    bind(
        "repeat_stop",
        "按到访次数选址",
        "按地图地点顺序输入各自次数，常去的地点权重更高",
        "1,3",
        repeat_stop,
    ),
    bind(
        "leave_for",
        "倒推预约出门时间",
        "输入预约时间和入场提前量，按地点给出最迟出发时间",
        "09:00|20",
        leave_for,
    ),
    bind(
        "arrival_estimate",
        "按出门时间预估到达",
        "为每天同一时刻离开酒店的行程列出到达时间，提醒跨日",
        "23:40",
        arrival_estimate,
    ),
    bind(
        "daylight",
        "保留最低游玩时间",
        "输入出发时间、闭园时间和最低游玩分钟，找出当天还来得及的景点",
        "13:30|17:00|180",
        daylight,
    ),
    bind(
        "delay_risk",
        "评估堵车风险",
        "按自己预留的拥堵百分比和单段上限分钟标出风险路段",
        "30|35",
        delay_risk,
    ),
    bind(
        "change_base",
        "换住处值不值",
        "输入搬运行李和换房耗时，比较固定住处与每天选最快酒店的理论节约上限",
        "30",
        change_base,
    ),
    bind(
        "trip_balance",
        "每天车程更均衡",
        "找出各天出发耗时波动最小的住处，同时展示最短和最长耗时",
        "",
        trip_balance,
    ),
    bind(
        "detour",
        "识别额外绕行",
        "对照同站最短道路距离，定位各酒店多走的路程",
        "",
        detour,
    ),
    bind(
        "station_margin",
        "赶车预留检查",
        "输入车站关键词、离店时刻、发车时刻与安检分钟，判断是否赶得上当天列车",
        "杭州东站|08:00|09:00|30",
        station_margin,
    ),
]
