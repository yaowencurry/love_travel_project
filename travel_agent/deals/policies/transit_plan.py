"""让助手安排铁路接驳。只对已查到的候选执行，不会触发下单或重新联网。"""

from datetime import datetime, timedelta

from ..compare import Board, money, number, registry
from ..models import Offer


def chosen_ride(b: Board) -> Offer:
    """在用户明确勾选一个有效选项后才生成具体接驳方案，始终保留来源时间口径。"""
    matches = b.selected()
    if len(matches) != 1:
        raise ValueError("请勾选一项交通报价。")
    o = matches[0]
    if (
        o.mismatch
        or not o.leave
        or not o.reach
        or o.availability in {"SOLD_OUT", "UNAVAILABLE"}
    ):
        raise ValueError("请核对站点、班次状态和时刻。")
    b.rows = [o]
    b.draft = f"请按 {b.r.source.source} 单程候选 {o.title}（{o.departure} {o.leave} → {o.arrival} {o.reach}，{money(o.total)}，{o.basis}）继续安排。未预订，时间按各地当地时间。"
    return o


def offset(value: str, delta: int) -> str:
    return (datetime.fromisoformat(value) + timedelta(minutes=delta)).strftime(
        "%m月%d日 %H:%M"
    )


def waiting(o: Offer, at: str) -> int:
    """按到达地同一天计算，与跨时区的出发时刻无关。"""
    arrive = datetime.fromisoformat(o.reach)
    t = datetime.strptime(at, "%H:%M")
    return int(
        (
            arrive.replace(hour=t.hour, minute=t.minute, second=0) - arrive
        ).total_seconds()
        / 60
    )


def sleep_before(b: Board):
    """按出发前准备和通勤总分钟及睡眠小时倒推前一晚的最迟入睡时间。"""
    o = chosen_ride(b)
    a, h = b.fields(2)
    prior = int(number(a, 0, 720))
    b.draft += f"前夜安排：{offset(o.leave, -prior - int(number(h, 1, 14) * 60))} 前休息，{offset(o.leave, -prior)} 起床，前晚活动请提前结束。"


def subway_first(b: Board):
    """按首班发车时间、乘车时长和进站提前量判断是否需要预约其他交通。"""
    o = chosen_ride(b)
    t, m, pad = b.fields(3)
    clock = datetime.strptime(t, "%H:%M")
    leave = datetime.fromisoformat(o.leave)
    gap = (
        leave.hour * 60
        + leave.minute
        - clock.hour * 60
        - clock.minute
        - int(number(m, 0, 500) + number(pad, 0, 240))
    )
    b.draft += f"首班地铁 {t}，到站及安检后余量 {gap} 分钟。" + (
        "赶不上，请安排其他接驳。" if gap < 0 else "请按首班地铁规划，并保留备选。"
    )


def transfer_limit(b: Board):
    """按换乘次数和每次最低缓冲分钟核对行程，缺少分段时间时列为待核实。"""
    o = chosen_ride(b)
    minimum = int(number(b.v, 1, 240))
    if o.transfers is None:
        raise ValueError("换乘次数不明。")
    b.draft += (
        f"换乘核对：{o.transfers} 次，至少共需 {minimum * o.transfers} 分钟缓冲。"
        + (
            "请逐段核实换乘时间，不足时改为直达。"
            if o.transfers
            else "不用预留中途换乘。"
        )
    )


def first_stop(b: Board):
    """按出站、寄存与去往景点的分钟数锁定首站最早开始时间。"""
    o = chosen_ride(b)
    a, c, d = b.fields(3)
    delay = sum(int(number(v, 0, 300)) for v in (a, c, d))
    b.draft += f"从 {o.arrival} 出站、寄存和接驳共留 {delay} 分钟，首站最早 {offset(o.reach, delay)} 开始。请将更早的活动后移。"


def pickup_meet(b: Board):
    """输入出站分钟与停车提前分钟，得到汇合时间和接站人到站时间。"""
    o = chosen_ride(b)
    a, c = b.fields(2)
    walk = int(number(a, 0, 180))
    b.draft += f"{o.arrival} 接站汇合 {offset(o.reach, walk)}，接站人建议 {offset(o.reach, walk - int(number(c, 0, 120)))} 到。请提醒确认实际出口，不要发送给联系人。"


def rail_breakfast(b: Board):
    """按最早营业时刻和用餐分钟，决定是否改到目的地吃早餐。"""
    o = chosen_ride(b)
    t, m = b.fields(2)
    open_at = datetime.strptime(t, "%H:%M")
    dep = datetime.fromisoformat(o.leave)
    ok = (
        dep.hour * 60 + dep.minute - open_at.hour * 60 - open_at.minute
        >= number(m, 1, 180) + 20
    )
    b.draft += "早餐安排：" + (
        f"{t} 开始吃，预留 20 分钟进站。"
        if ok
        else f"出发前来不及，改到 {o.arrival} 到站后吃，留 {m} 分钟。"
    )


def rail_locker(b: Board):
    """按到站寄存、最晚取件和取件耗时限制可在外游玩的时长。"""
    o = chosen_ride(b)
    m, t, z = b.fields(3)
    gap = waiting(o, t) - int(number(m, 0, 180) + number(z, 0, 180))
    b.draft += f"取件截止 {t}，寄存和取件后剩 {gap} 分钟含往返交通。" + (
        "请在站点附近规划。" if gap > 0 else "无法寄存，请换方案。"
    )


def rail_delay(b: Board):
    """输入预计误点分钟、离站至预约地点的分钟和预约时间，判断是否需要替换首站。"""
    o = chosen_ride(b)
    a, z, t = b.fields(3)
    gap = waiting(o, t) - int(number(a, 0, 480) + number(z, 0, 480))
    b.draft += (
        f"误点预案：若晚 {a} 分钟且接驳 {z} 分钟，{t} 的预约余量 {gap} 分钟。"
        + (
            "请仅替换受影响首站，保留其他预约。"
            if gap < 0
            else "保留预约，避免再插入景点。"
        )
    )


bind = registry("让助手安排铁路接驳", ["train"])
rules = [
    bind(
        "sleep_before",
        "早班车前一晚作息",
        "按出发前准备和通勤总分钟及睡眠小时倒推前一晚的最迟入睡时间",
        "90|8",
        sleep_before,
    ),
    bind(
        "subway_first",
        "首班地铁赶车检查",
        "按首班发车时间、乘车时长和进站提前量判断是否需要预约其他交通",
        "05:40|40|30",
        subway_first,
    ),
    bind(
        "transfer_limit",
        "换乘风险分配",
        "按换乘次数和每次最低缓冲分钟核对行程，缺少分段时间时列为待核实",
        "25",
        transfer_limit,
    ),
    bind(
        "first_stop",
        "到站后第一站起始时间",
        "按出站、寄存与去往景点的分钟数锁定首站最早开始时间",
        "20|15|40",
        first_stop,
    ),
    bind(
        "pickup_meet",
        "给接站人预留停车时间",
        "输入出站分钟与停车提前分钟，得到汇合时间和接站人到站时间",
        "20|10",
        pickup_meet,
    ),
    bind(
        "rail_breakfast",
        "把早餐放在发车前或到站后",
        "按最早营业时刻和用餐分钟，决定是否改到目的地吃早餐",
        "06:30|25",
        rail_breakfast,
    ),
    bind(
        "rail_locker",
        "寄存取件和末班接驳",
        "按到站寄存、最晚取件和取件耗时限制可在外游玩的时长",
        "20|18:00|15",
        rail_locker,
    ),
    bind(
        "rail_delay",
        "误点时保留固定预约",
        "输入预计误点分钟、离站至预约地点的分钟和预约时间，判断是否需要替换首站",
        "45|30|08:20",
        rail_delay,
    ),
]
