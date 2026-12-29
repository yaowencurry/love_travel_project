"""住宿与接驳花费。只对已查到的候选执行，不会触发下单或重新联网。"""

from ..compare import Board, amount, money, number, registry
from .way import routes, stop


def priced_routes(b: Board):
    """缺报价、无房、异站都不参加价格排序。每项的出发路线以用户确认的地点为准。"""
    d = routes(b)
    b.rows = b.priced()
    if not b.rows:
        raise ValueError("没有同时具备住宿报价与车程的酒店。")
    return d


def fare(km: float, start: int, included: float, rate: int) -> int:
    """逐段按起步里程和超里程费用估算；不自行加入未知的等候或附加费。"""
    return start + round(max(0, km - included) * rate)


def trip_km(legs):
    return sum(x.km for x in legs)


def drive_time(legs):
    return sum(x.minutes for x in legs)


def cab_day(b: Board):
    """按起步价、起步公里和超程每公里费用估算每次从酒店打车的成本。"""
    d = routes(b)
    a, k, r = b.fields(3)
    b.show(
        lambda o: (
            "各段打车估算（不含等候）："
            + "；".join(
                stop(x)
                + " "
                + money(fare(x.km, amount(a), number(k, 0, 100), amount(r)))
                for x in d[o.id]
            )
        )
    )


def road_tolls(b: Board):
    """汇总地图明确返回的路桥费，并列出没有报价的路段。"""
    d = routes(b)
    b.show(
        lambda o: (
            "已知路桥费 "
            + money(
                sum(
                    round(x.tolls_cny * 100) for x in d[o.id] if x.tolls_cny is not None
                )
                if any(x.tolls_cny is not None for x in d[o.id])
                else None
            )
            + "；待核实路段："
            + ("、".join(stop(x) for x in d[o.id] if x.tolls_cny is None) or "无")
        )
    )


def fuel_cost(b: Board):
    """按百公里油耗和每升油价估算这些单程用油，便于还车前加油。"""
    d = routes(b)
    a, c = b.fields(2)

    def liters(o):
        return trip_km(d[o.id]) * number(a, 0.1, 100) / 100

    b.show(
        lambda o: (
            f"预计用油 {liters(o):.2f} 升，油费约 {money(round(liters(o) * amount(c)))}"
        )
    )


def range_return(b: Board):
    """输入可用续航与安全余量，按往返等距估算需补能的日期。"""
    d = routes(b)
    a, z = b.fields(2)
    limit = number(a, 1, 2000) - number(z, 0, 2000)
    b.show(
        lambda o: (
            "每天满电、往返等距假设："
            + "；".join(
                stop(x) + (" 建议补能" if x.km * 2 > limit else " 余量足够")
                for x in d[o.id]
            )
        )
    )


def shared_van(b: Board):
    """按每车座位和单车公里价估算同批成人儿童所需车辆与分车开销。"""
    from math import ceil

    d = routes(b)
    seats, rate = b.fields(2)
    cars = ceil((b.q.adults + len(b.q.ages)) / int(number(seats, 1, 55)))
    b.show(
        lambda o: (
            f"分车共需 {cars} 辆，单程合计约 "
            + money(round(cars * trip_km(d[o.id]) * amount(rate)))
        )
    )


def pass_compare(b: Board):
    """输入覆盖所选全部单程的包车总价和每公里用车费，找出便宜方案。"""
    d = routes(b)
    a, c = b.fields(2)

    def diff(o):
        return amount(a) - round(trip_km(d[o.id]) * amount(c))

    b.show(
        lambda o: (
            "包车对照："
            + ("按次省 " if diff(o) > 0 else "包车省 " if diff(o) < 0 else "同价 ")
            + money(abs(diff(o)))
        )
    )


def stay_plus_drive(b: Board):
    """按单程每公里单价把房价与接驳估算相加，再按总额排序。"""
    d = priced_routes(b)

    def cost(o):
        return o.total + round(trip_km(d[o.id]) * amount(b.v))

    b.rank(cost)
    b.show(lambda o: "住行合计约 " + money(cost(o)) + "，不含返程")


def cap_transfer(b: Board):
    """从住宿和接驳总预算中扣除房费，反算单程每公里价格上限。"""
    d = priced_routes(b)
    cap = amount(b.v)
    b.show(
        lambda o: (
            "接驳上限："
            + (
                "房费已超支"
                if cap < o.total
                else money(int((cap - o.total) / trip_km(d[o.id]))) + "/公里"
                if trip_km(d[o.id])
                else "里程不足"
            )
        )
    )


def time_price(b: Board):
    """用最便宜酒店作基准，量化更贵酒店所节约的单程时间是否划算。"""
    d = priced_routes(b)
    low = min(b.rows, key=lambda o: o.total)
    b.say("房费基准：" + low.title)
    for o in b.rows:
        gain = drive_time(d[low.id]) - drive_time(d[o.id])
        b.note(
            o,
            "每省一分钟多付 " + money(round((o.total - low.total) / gain))
            if gain > 0
            else "没有额外节省时间",
        )


def time_trade(b: Board):
    """输入全队每小时愿付金额，把路上时间换算成比较成本，不计入实付预算。"""
    d = priced_routes(b)

    def cost(o):
        return o.total + round(drive_time(d[o.id]) * amount(b.v) / 60)

    b.rank(cost)
    b.show(lambda o: "时间折算后 " + money(cost(o)) + "（仅作排序）")


def pareto_ride(b: Board):
    """仅当有另一家房费和每段时间都不更差且至少一项更好时排除。"""
    d = priced_routes(b)

    def axes(o):
        return [o.total] + [x.minutes for x in d[o.id]]

    def dominates(x, y):
        return axes(x) != axes(y) and all(a <= c for a, c in zip(axes(x), axes(y)))

    old = len(b.rows)
    b.keep(lambda o: not any(dominates(other, o) for other in b.rows))
    b.say(f"比较房价与各段耗时，排除 {old - len(b.rows)} 家被全面超过的酒店。")


def surcharge(b: Board):
    """指定一个夜间到达的目的地，按公里价和加价百分比估算附加费。"""
    d = routes(b)
    s, c, p = b.fields(3)
    indices = [i for i, x in enumerate(d[b.rows[0].id]) if s in x.end.name]
    if len(indices) != 1:
        raise ValueError("请填写一个已选目的地。")
    b.show(
        lambda o: (
            "夜间附加约 "
            + money(round(d[o.id][indices[0]].km * amount(c) * number(p, 0, 500) / 100))
            + "，按酒店出发估算"
        )
    )


def buffer_ride(b: Board):
    """输入住行上限和当前每公里价格，判断接驳费上涨多少会超支。"""
    d = priced_routes(b)
    a, c = b.fields(2)

    def buffer(o):
        return (amount(a) - o.total) / (trip_km(d[o.id]) * amount(c)) - 1

    b.show(
        lambda o: (
            "涨价空间：" + (f"{buffer(o):.1%}" if buffer(o) >= 0 else "已超预算")
            if amount(c) * trip_km(d[o.id])
            else "无法推算涨价空间"
        )
    )


def drive_carbon(b: Board):
    """按用户提供的每车每公里排放克数估算并显示相对最少方案的差额。"""
    d = routes(b)

    def emissions(o):
        return trip_km(d[o.id]) * number(b.v, 0, 5000) / 1000

    b.rank(emissions)
    b.show(
        lambda o: (
            f"单程合计排放约 {emissions(o):.2f} 千克，比最低多 {emissions(o) - emissions(b.rows[0]):.2f} 千克"
        )
    )


def route_handoff(b: Board):
    """选定出发酒店后按地图顺序列出逐日上车地址、目的地和单程参考车程。"""
    d = routes(b)
    b.show(
        lambda o: (
            "上车地址："
            + (o.address or "待确认")
            + "；"
            + "；".join(
                f"第 {i + 1} 天到 {x.end.name}（约 {x.minutes} 分钟）"
                for i, x in enumerate(d[o.id])
            )
        )
    )


bind = registry("住宿与接驳花费", ["hotel"])
rules = [
    bind(
        "cab_day",
        "分段估算打车费",
        "按起步价、起步公里和超程每公里费用估算每次从酒店打车的成本",
        "13|3|2.5",
        cab_day,
    ),
    bind(
        "road_tolls",
        "核对路桥费缺口",
        "汇总地图明确返回的路桥费，并列出没有报价的路段",
        "",
        road_tolls,
    ),
    bind(
        "fuel_cost",
        "自驾油量和油费",
        "按百公里油耗和每升油价估算这些单程用油，便于还车前加油",
        "7.5|8",
        fuel_cost,
    ),
    bind(
        "range_return",
        "返程电量检查",
        "输入可用续航与安全余量，按往返等距估算需补能的日期",
        "25|8",
        range_return,
    ),
    bind(
        "shared_van",
        "多人分车费用",
        "按每车座位和单车公里价估算同批成人儿童所需车辆与分车开销",
        "1|3",
        shared_van,
    ),
    bind(
        "pass_compare",
        "包车和按次付费比较",
        "输入覆盖所选全部单程的包车总价和每公里用车费，找出便宜方案",
        "55|3.5",
        pass_compare,
    ),
    bind(
        "stay_plus_drive",
        "按住行合计选酒店",
        "按单程每公里单价把房价与接驳估算相加，再按总额排序",
        "3.5",
        stay_plus_drive,
    ),
    bind(
        "cap_transfer",
        "反推可接受接驳单价",
        "从住宿和接驳总预算中扣除房费，反算单程每公里价格上限",
        "1100",
        cap_transfer,
    ),
    bind(
        "time_price",
        "每省一分钟的房费",
        "用最便宜酒店作基准，量化更贵酒店所节约的单程时间是否划算",
        "",
        time_price,
    ),
    bind(
        "time_trade",
        "按时间价值选房",
        "输入全队每小时愿付金额，把路上时间换算成比较成本，不计入实付预算",
        "80",
        time_trade,
    ),
    bind(
        "pareto_ride",
        "去掉又远又贵的酒店",
        "仅当有另一家房费和每段时间都不更差且至少一项更好时排除",
        "",
        pareto_ride,
    ),
    bind(
        "surcharge",
        "夜间接站加价估算",
        "指定一个夜间到达的目的地，按公里价和加价百分比估算附加费",
        "杭州东站|3|25",
        surcharge,
    ),
    bind(
        "buffer_ride",
        "打车涨价容忍度",
        "输入住行上限和当前每公里价格，判断接驳费上涨多少会超支",
        "1100|3.5",
        buffer_ride,
    ),
    bind(
        "drive_carbon",
        "估算出行碳排",
        "按用户提供的每车每公里排放克数估算并显示相对最少方案的差额",
        "185",
        drive_carbon,
    ),
    bind(
        "route_handoff",
        "整理司机接送清单",
        "选定出发酒店后按地图顺序列出逐日上车地址、目的地和单程参考车程",
        "",
        route_handoff,
    ),
]
