"""让助手按住宿排程。只对已查到的候选执行，不会触发下单或重新联网。"""

from datetime import timedelta

from ..compare import Board, money, number, registry
from ..models import Offer
from .way import clock, shift


def stay(b: Board) -> Offer:
    """入住地会影响整条路线，必须由用户指定一个可用的锚点。"""
    items = b.selected()
    if len(items) != 1:
        raise ValueError("请先勾选一家酒店。")
    o = items[0]
    if not o.total or o.availability not in {"AVAILABLE", "QUOTED"}:
        raise ValueError("这家酒店尚无可用报价，请先核价或替换。")
    b.rows = [o]
    b.draft = f"请按 {b.q.destination} {b.q.start} 至 {b.q.end}、{b.q.adults} 位成人，以 {o.title}（{o.address or '地址待核'}）为住宿候选。{b.r.source.source} {o.basis} {money(o.total)}，未预订。"
    return o


def span(t1: str, t2: str) -> int:
    return int((clock(t2) - clock(t1)).total_seconds() / 60)


def midday_rest(b: Board):
    """输入午休开始、结束和单程回酒店分钟，自动规划每天不得安排远景点的时间窗。"""
    stay(b)
    a, z, m = b.fields(3)
    pad = int(number(m, 0, 180))
    if span(a, z) <= 0:
        raise ValueError("午休结束要晚于开始。")
    b.draft += f"完整入住日的午休保护时段为 {shift(a, -pad)} 至 {shift(z, pad)}，其中 {a} 到 {z} 在酒店休息，两侧各留 {pad} 分钟交通，首尾日先确认房间使用时间。"


def early_bags(b: Board):
    """输入到店时间和可入住时间，安排去回交通后能利用的空档。"""
    stay(b)
    a, z, m = b.fields(3)
    pad = int(number(m, 0, 180))
    gap = span(a, z) - pad * 2
    b.draft += f"首日寄存须先问酒店。预计 {a} 到，{z} 入住。" + (
        f"按单程 {pad} 分钟安排附近 {gap} 分钟以内的活动，寄存不可用就改轻便方案。"
        if gap >= 30
        else "去回时间不足，不另排景点。"
    )


def last_day_checkout(b: Board):
    """输入退房截止时间、早餐与整理分钟，反推起床和离房提醒。"""
    stay(b)
    t, a, z = b.fields(3)
    pack = int(number(z, 0, 300))
    meal = int(number(a, 0, 300))
    b.draft += f"{b.q.end} 退房提醒：{shift(t, -pack - meal)} 开始早餐，{shift(t, -pack)} 整理行李，{t} 前离房。请按此排末日。"


def late_front(b: Board):
    """填写实际抵店的日期和时间，检查订房起始晚与凌晨抵店是否冲突。"""
    from datetime import date

    stay(b)
    day, t = b.fields(2)
    arrival = date.fromisoformat(day)
    if clock(t).hour >= 6:
        raise ValueError("请填写凌晨六点前的时间。")
    b.draft += (
        f"凌晨到店 {day} {t}，通常需确认 {arrival - timedelta(days=1)} 当晚留房。"
        + (
            "首晚日期吻合，请提醒我联系前台确认保留。"
            if arrival == b.q.start + timedelta(days=1)
            else "当前首晚与前夜不同，请先核对日期，勿自动改订。"
        )
    )


def daily_base(b: Board):
    """为首日、中间日与离店日分别设置行李和回店约束，避免每天换房。"""
    stay(b)
    n = (b.q.end - b.q.start).days
    b.draft += (
        f"连住路线共 {n} 晚，首日以酒店收尾，"
        + (f"中间 {n - 1} 天从酒店出发并返回，" if n > 1 else "")
        + "退房日从这里出发，不强制返回。请据此重排，不改变预约。"
    )


def extra_room(b: Board):
    """按每间最多成人数反推最少房间和还需确认的房间数，禁止按单间推总价。"""
    from math import ceil

    stay(b)
    capacity = int(number(b.v, 1, 10))
    rooms = ceil(b.q.adults / capacity)
    b.draft += f"分房需求按每间 {capacity} 位成人至少 {rooms} 间，目前只查到单间口径，还需核实 {rooms - 1} 间及实际入住组合。请勿用乘法代替库存和总价。"


def night_gap(b: Board):
    """按末班车时间、到站步行和提前候车分钟倒推夜游最晚结束时间。"""
    stay(b)
    t, a, z = b.fields(3)
    walk = int(number(a, 0, 240))
    pad = int(number(z, 0, 120))
    b.draft += f"夜游收尾最迟 {shift(t, -walk - pad)}，步行 {walk} 分钟并提前 {pad} 分钟等 {t} 末班车。请核对去酒店方向，错过则给打车备选。"


def cancel_deadline(b: Board):
    """输入商品页明确给出的取消截止日期、时间和提前小时，计算改订决策点。"""
    from datetime import datetime

    stay(b)
    day, t, h = b.fields(3)
    cut = datetime.fromisoformat(day + "T" + t)
    if cut.date() > b.q.end:
        raise ValueError("截止日期晚于离店，请核对。")
    alert = cut - timedelta(hours=number(h, 0, 720))
    b.draft += f"按我提供的酒店当地截止时间 {day} {t}，取消决策点 {alert:%Y-%m-%d %H:%M}。请写入核对清单，不创建定时任务，不代取消。"


bind = registry("让助手按住宿排程", ["hotel"])
rules = [
    bind(
        "midday_rest",
        "每天回酒店午休",
        "输入午休开始、结束和单程回酒店分钟，自动规划每天不得安排远景点的时间窗",
        "13:00|14:30|25",
        midday_rest,
    ),
    bind(
        "early_bags",
        "首日先寄行李再玩",
        "输入到店时间和可入住时间，安排去回交通后能利用的空档",
        "09:30|14:00|20",
        early_bags,
    ),
    bind(
        "last_day_checkout",
        "退房日打包计划",
        "输入退房截止时间、早餐与整理分钟，反推起床和离房提醒",
        "12:00|40|35",
        last_day_checkout,
    ),
    bind(
        "late_front",
        "核对凌晨入住归属",
        "填写实际抵店的日期和时间，检查订房起始晚与凌晨抵店是否冲突",
        "2027-01-10|01:20",
        late_front,
    ),
    bind(
        "daily_base",
        "连续住店的逐日路线起终点",
        "为首日、中间日与离店日分别设置行李和回店约束，避免每天换房",
        "",
        daily_base,
    ),
    bind(
        "extra_room",
        "多人分房需求核对",
        "按每间最多成人数反推最少房间和还需确认的房间数，禁止按单间推总价",
        "1",
        extra_room,
    ),
    bind(
        "night_gap",
        "夜游后回酒店的末班车",
        "按末班车时间、到站步行和提前候车分钟倒推夜游最晚结束时间",
        "22:30|18|10",
        night_gap,
    ),
    bind(
        "cancel_deadline",
        "取消政策的决策提醒",
        "输入商品页明确给出的取消截止日期、时间和提前小时，计算改订决策点",
        "2027-01-08|18:00|24",
        cancel_deadline,
    ),
]
