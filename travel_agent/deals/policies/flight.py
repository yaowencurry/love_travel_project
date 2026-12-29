"""航班对照。只对已查到的候选执行，不会触发下单或重新联网。"""

from datetime import datetime, timedelta

from ..compare import Board, amount, minutes, money, number, registry


def airline(b: Board):
    """用航司名或航班号前缀查找同一航司的航班。"""
    b.keep(
        lambda o: (
            b.v.casefold() in o.carrier.casefold() or o.title.startswith(b.v.upper())
        )
    )
    b.show(lambda o: o.carrier)


def airport(b: Board):
    """机场三字码精确匹配，区分同城不同机场。"""
    src, dst = b.fields(2)
    b.keep(lambda o: o.departure == src.upper() and o.arrival == dst.upper())


def terminals(b: Board):
    """分别列明出发与抵达航站楼，未返回时不推断。"""
    b.show(
        lambda o: (
            "出发 "
            + (o.terminal or "待确认")
            + " · 到达 "
            + (o.arrival_terminal or "待确认")
        )
    )


def air_direct(b: Board):
    """按衔接次数比较，不把未知中转当直飞。"""
    b.show(
        lambda o: (
            "待核对"
            if o.transfers is None
            else "无换乘，需复核是否经停"
            if not o.transfers
            else f"中转 {o.transfers} 次"
        )
    )


def luggage(b: Board):
    """展示航司原始行李描述，避免自动承诺免费托运。"""
    b.show(lambda o: "行李原文：" + o.baggage if o.baggage else "未披露行李额")


def slot(b: Board):
    """支持跨午夜的出发时间窗口，均按当地时间。"""
    a, z = [datetime.strptime(v, "%H:%M").time() for v in b.fields(2)]

    def valid(o):
        h = datetime.fromisoformat(o.leave).time()
        return a <= h <= z if a <= z else h >= a or h <= z

    b.keep(valid)


def air_fast(b: Board):
    """按航司提供的实际飞行分钟排序，不用跨时区时钟相减。"""
    b.rank(lambda o: o.duration)
    b.show(lambda o: "飞行 " + minutes(o.duration))


def airport_start(b: Board):
    """从当地起飞时刻扣除机场提前量，得到最晚到机场时间。"""
    mins = number(b.v, 0, 720)
    b.show(
        lambda o: (
            (datetime.fromisoformat(o.leave) - timedelta(minutes=mins)).strftime(
                "%m-%d %H:%M"
            )
            + " 前到机场，按自设提前量"
        )
    )


def arrival_day(b: Board):
    """标明落地日期与住宿衔接风险。"""
    b.show(
        lambda o: (
            ("当日落地 " if o.leave[:10] == o.reach[:10] else "跨日，核对接机与入住 ")
            + o.reach[:10]
        )
    )


def air_group(b: Board):
    """按查询成人数乘缓存单价，明确不保证同价库存。"""
    b.show(
        lambda o: (
            "成人机票估算 "
            + money(o.total * b.q.adults if o.total is not None else None)
            + "，不含儿童，需复查多人同价库存"
        )
    )


def air_floor(b: Board):
    """按到达机场拆分最低单人缓存票价。"""
    for k in dict.fromkeys(o.arrival for o in b.rows):
        b.say(
            k
            + " 最低 "
            + money(min((o.total for o in b.priced() if o.arrival == k), default=None))
        )


def air_net(b: Board):
    """给指定机场加上自估接驳成本，比较单人到城成本。"""
    k, v = b.fields(2)
    extra = amount(v)
    cost = lambda o: (
        o.total + (extra if o.arrival == k.upper() else 0)
        if o.total is not None
        else None
    )
    b.rank(cost)
    b.show(lambda o: "到城估算 " + money(cost(o)) + "，仅对指定机场另加接驳费")


def air_deadline(b: Board):
    """扣除提行李及接驳时间，过滤无法准时抵达的航班。"""
    h, v = b.fields(2)
    mins = number(v, 0, 1200)
    target = datetime.strptime(h, "%H:%M").time()
    arrive = lambda o: datetime.fromisoformat(o.reach) + timedelta(minutes=mins)
    b.keep(
        lambda o: (
            arrive(o)
            <= datetime.combine(datetime.fromisoformat(o.leave).date(), target)
        )
    )
    b.show(lambda o: arrive(o).strftime("%H:%M") + " 可到场，按同日目的地当地时间")


def air_best(b: Board):
    """按出发日分组比较缓存单价，未返回的日期不做推断。"""
    rows = b.priced()
    days = sorted({o.leave[:10] for o in rows})
    b.rows = [
        min((o for o in rows if o.leave[:10] == d), key=lambda o: o.total) for d in days
    ]
    b.show(lambda o: o.leave[:10] + " 最低缓存价 " + money(o.total))


bind = registry("航班对照", ["flight"])
rules = [
    bind(
        "airline",
        "按航空公司过滤",
        "用航司名或航班号前缀查找同一航司的航班",
        "HU",
        airline,
    ),
    bind(
        "airport",
        "指定起降机场",
        "机场三字码精确匹配，区分同城不同机场",
        "PVG|PEK",
        airport,
    ),
    bind(
        "terminals",
        "核对航站楼",
        "分别列明出发与抵达航站楼，未返回时不推断",
        "",
        terminals,
    ),
    bind(
        "air_direct",
        "列出经停与中转",
        "按衔接次数比较，不把未知中转当直飞",
        "",
        air_direct,
    ),
    bind(
        "luggage",
        "核对行李依据",
        "展示航司原始行李描述，避免自动承诺免费托运",
        "",
        luggage,
    ),
    bind(
        "slot",
        "选择航班时段",
        "支持跨午夜的出发时间窗口，均按当地时间",
        "07:00|09:00",
        slot,
    ),
    bind(
        "air_fast",
        "最快到达对照",
        "按航司提供的实际飞行分钟排序，不用跨时区时钟相减",
        "",
        air_fast,
    ),
    bind(
        "airport_start",
        "倒推值机准备",
        "从当地起飞时刻扣除机场提前量，得到最晚到机场时间",
        "120",
        airport_start,
    ),
    bind("arrival_day", "识别跨日落地", "标明落地日期与住宿衔接风险", "", arrival_day),
    bind(
        "air_group",
        "同行成人机票估算",
        "按查询成人数乘缓存单价，明确不保证同价库存",
        "",
        air_group,
    ),
    bind(
        "air_floor", "对比双机场低价", "按到达机场拆分最低单人缓存票价", "", air_floor
    ),
    bind(
        "air_net",
        "加上接驳费比价",
        "给指定机场加上自估接驳成本，比较单人到城成本",
        "PKX|80",
        air_net,
    ),
    bind(
        "air_deadline",
        "赶上落地后的会议",
        "扣除提行李及接驳时间，过滤无法准时抵达的航班",
        "12:00|60",
        air_deadline,
    ),
    bind(
        "air_best",
        "每天最低机票",
        "按出发日分组比较缓存单价，未返回的日期不做推断",
        "",
        air_best,
    ),
]
