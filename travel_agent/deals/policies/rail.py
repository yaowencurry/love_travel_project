"""列车筛选。只对已查到的候选执行，不会触发下单或重新联网。"""

from datetime import datetime, timedelta

from ..compare import Board, amount, minutes, money, number, registry


def stations(b: Board):
    """在同城候选中严格匹配实际出发与到达站。"""
    b.keep(lambda o: not o.mismatch)


def transfer(b: Board):
    """按换乘次数排序并展示所有车次衔接。"""
    b.rank(lambda o: o.transfers)
    b.show(lambda o: f"换乘 {o.transfers} 次" if o.transfers else "无需换乘")


def express(b: Board):
    """按实际车次前缀筛选全程动车或高铁，剔除混合换乘。"""
    b.keep(lambda o: all(k.startswith(("D", "G", "C")) for k in o.title.split(" / ")))


def ticket_seat(b: Board):
    """多段行程仅保留每段都出现的指定席别，票价仍为最低起价。"""
    b.keep(lambda o: b.v in o.seats)
    b.show(lambda o: "各段均列出" + b.v + "，需核实该席别余量及价格")


def train_time(b: Board):
    """将等候换乘计入耗时，保留实际车站提醒。"""
    b.rank(lambda o: o.duration)
    b.show(lambda o: "全程 " + minutes(o.duration))


def depart_after(b: Board):
    """剔除在指定本地时间前发车的方案。"""
    start = datetime.strptime(b.v, "%H:%M").time()
    b.keep(lambda o: datetime.fromisoformat(o.leave).time() >= start)


def arrival_before(b: Board):
    """结合到达时刻与预留分钟数筛选可赶上的列车。"""
    v, buffer = b.fields(2)
    deadline = datetime.combine(b.q.start, datetime.strptime(v, "%H:%M").time())
    mins = number(buffer, 0, 1440)
    b.keep(
        lambda o: datetime.fromisoformat(o.reach) + timedelta(minutes=mins) <= deadline
    )
    b.show(
        lambda o: (
            f"预留后 {(deadline - datetime.fromisoformat(o.reach)).total_seconds() // 60 - mins:g} 分钟"
        )
    )


def train_no(b: Board):
    """查找直达或换乘中包含指定车次的方案。"""
    b.keep(lambda o: b.v.upper() in o.title.split(" / "))


def same_depart(b: Board):
    """同一上车站同一首程车次保留最快到达的一项。"""
    b.rank(lambda o: o.reach)
    seen = set()
    rows = []
    for o in b.rows:
        k = (o.departure, o.leave, o.title.split(" / ")[0])
        if k not in seen:
            seen.add(k)
            rows.append(o)
    b.rows = rows
    b.say(f"首程去重后 {len(rows)} 项，优先早到")


def other_station(b: Board):
    """找同城其他站的方案，用户重新确认前不计入预算。"""
    b.keep(lambda o: o.mismatch)
    b.say("需另算改站交通，尚未采用")


def seat_info(b: Board):
    """列出各段共同席别并区分无座和硬座。"""
    b.show(lambda o: "全程可见席别：" + ("、".join(o.seats) or "待查询"))


def station_rollup(b: Board):
    """分别展示各站车次数和最低起价，不把同城不同站合并。"""
    for name in dict.fromkeys(o.departure for o in b.rows):
        rows = [o for o in b.rows if o.departure == name]
        prices = [o.total for o in rows if o.total is not None]
        b.say(f"{name} {len(rows)} 项，最低 " + money(min(prices, default=None)))


def leave_home(b: Board):
    """用进站缓冲和到站通勤倒推出门日期及时刻。"""
    a, c = b.fields(2)
    mins = number(a, 0, 720) + number(c, 0, 360)
    b.show(
        lambda o: (
            "出门 "
            + (datetime.fromisoformat(o.leave) - timedelta(minutes=mins)).strftime(
                "%m-%d %H:%M"
            )
        )
    )


def rail_limit(b: Board):
    """按显示最低起价筛选，异站不计入正常可选项。"""
    v = amount(b.v)
    b.rows = [o for o in b.priced() if o.total <= v]
    b.say(f"指定站内预算候选 {len(b.rows)} 项，仅为起价")


bind = registry("列车筛选", ["train"])
rules = [
    bind(
        "stations", "只看指定车站", "在同城候选中严格匹配实际出发与到达站", "", stations
    ),
    bind("transfer", "检查换乘次数", "按换乘次数排序并展示所有车次衔接", "", transfer),
    bind(
        "express",
        "识别动车与高铁",
        "按实际车次前缀筛选全程动车或高铁，剔除混合换乘",
        "",
        express,
    ),
    bind(
        "ticket_seat",
        "全程同席别",
        "多段行程仅保留每段都出现的指定席别，票价仍为最低起价",
        "二等座",
        ticket_seat,
    ),
    bind(
        "train_time",
        "按全程用时排序",
        "将等候换乘计入耗时，保留实际车站提醒",
        "",
        train_time,
    ),
    bind(
        "depart_after",
        "避免过早发车",
        "剔除在指定本地时间前发车的方案",
        "05:00",
        depart_after,
    ),
    bind(
        "arrival_before",
        "赶上到达后的预约",
        "结合到达时刻与预留分钟数筛选可赶上的列车",
        "07:00|30",
        arrival_before,
    ),
    bind(
        "train_no",
        "按车次号定位",
        "查找直达或换乘中包含指定车次的方案",
        "Z175",
        train_no,
    ),
    bind(
        "same_depart",
        "同一首程优选",
        "同一上车站同一首程车次保留最快到达的一项",
        "",
        same_depart,
    ),
    bind(
        "other_station",
        "对比改站选择",
        "找同城其他站的方案，用户重新确认前不计入预算",
        "",
        other_station,
    ),
    bind(
        "seat_info", "对照席别清单", "列出各段共同席别并区分无座和硬座", "", seat_info
    ),
    bind(
        "station_rollup",
        "按出发站汇总",
        "分别展示各站车次数和最低起价，不把同城不同站合并",
        "",
        station_rollup,
    ),
    bind(
        "leave_home",
        "倒推出门时间",
        "用进站缓冲和到站通勤倒推出门日期及时刻",
        "45|30",
        leave_home,
    ),
    bind(
        "rail_limit",
        "限制列车票价",
        "按显示最低起价筛选，异站不计入正常可选项",
        "80",
        rail_limit,
    ),
]
