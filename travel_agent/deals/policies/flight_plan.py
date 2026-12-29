"""让助手衔接航班。只对已查到的候选执行，不会触发下单或重新联网。"""

from ..compare import Board, amount, money, number, registry
from .transit_plan import chosen_ride, offset, waiting


def airport_terminal(b: Board):
    """输入去机场分钟及希望提前到达的分钟，生成含机场代码与航站楼的出发安排。"""
    o = chosen_ride(b)
    a, c = b.fields(2)
    pad = int(number(c, 0, 480))
    b.draft += f"送机安排：{offset(o.leave, -pad - int(number(a, 0, 720)))} 出发，{offset(o.leave, -pad)} 到 {o.departure} {o.terminal or '航站楼待核'}。请核实航站楼变更。"


def luggage_value(b: Board):
    """分别输入已核实的首选和备选托运总费用，按含行李总额重新选更便宜的航班。"""
    items = b.selected()
    if len(items) != 2 or any(o.mismatch or o.total is None for o in items):
        raise ValueError("请勾选两条有报价且机场匹配的航班。")
    a, c = b.fields(2)
    pairs = [
        (items[0].total + amount(a), items[0]),
        (items[1].total + amount(c), items[1]),
    ]
    b.draft = (
        "含行李对比（单成人缓存价，另加我提供的行李费用）："
        + "；".join(o.title + " " + money(n) for n, o in pairs)
        + f"。优先核实 {min(pairs, key=lambda x: x[0])[1].title} 的费用和航站楼，未预订。"
    )
    b.rows = items


def air_rail(b: Board):
    """输入取行李、机场至车站、进站分钟与列车发车时间，计算同日换乘余量。"""
    o = chosen_ride(b)
    a, c, z, t = b.fields(4)
    gap = waiting(o, t) - sum(int(number(v, 0, 720)) for v in (a, c, z))
    b.draft += (
        f"空铁衔接：到 {o.arrival} 后转 {t} 列车，含取行李和进站后余量 {gap} 分钟。"
        + ("请给更晚车次的选择。" if gap < 0 else "须另核航班延误和车站。")
    )


def landing_car(b: Board):
    """输入最短及最长出关取行李分钟，生成到达当地的接机时段。"""
    o = chosen_ride(b)
    a, c = b.fields(2)
    low = int(number(a, 0, 480))
    high = int(number(c, low, 720))
    b.draft += f"在 {o.arrival} {o.arrival_terminal or '航站楼待核'} 的接机窗口 {offset(o.reach, low)} 至 {offset(o.reach, high)}，请计划接机，勿直接下单。"


def jetlag(b: Board):
    """输入飞行多久算长途、长途及普通航程的恢复分钟，自动推迟第一项活动。"""
    o = chosen_ride(b)
    t, a, z = b.fields(3)
    if o.duration is None:
        raise ValueError("缺少实际航程分钟。")
    m = int(number(a if o.duration >= number(t, 1, 1800) else z, 0, 1440))
    b.draft += f"按 {o.duration} 分钟航程，落地后保留 {m} 分钟恢复时段，{offset(o.reach, m)} 前不安排高强度活动。"


def airport_last(b: Board):
    """输入末班车时间、下机通关与到候车点分钟，判断能否搭乘机场公共交通。"""
    o = chosen_ride(b)
    t, a, c = b.fields(3)
    gap = waiting(o, t) - int(number(a, 0, 360) + number(c, 0, 240))
    b.draft += f"机场末班车 {t}，余量 {gap} 分钟。" + (
        "预计错过，请改为夜间接驳。"
        if gap < 0
        else "先核实乘车点及实际班次，留延误备选。"
    )


def airport_parking(b: Board):
    """按停放天数、每日停车费、往返路费和打车往返总额比较机场交通。"""
    o = chosen_ride(b)
    n, rate, toll, cab = b.fields(4)
    own = int(number(n, 1, 180)) * amount(rate) + amount(toll)
    b.draft += (
        f"{o.departure} 机场出行成本：停车和路费 {money(own)}，往返打车 {money(amount(cab))}。"
        + ("请安排停车，并预留步行。" if own < amount(cab) else "请优先安排打车接送。")
    )


def missed_connection(b: Board):
    """输入最长容忍延误、落地接驳分钟和固定预约时刻，自动给出必须改签的时间阈值。"""
    o = chosen_ride(b)
    t, m, time = b.fields(3)
    limit = waiting(o, time) - int(number(m, 0, 720))
    b.draft += f"{time} 预约的延误阈值 {limit} 分钟，" + (
        "原计划已冲突，请先调整预约。"
        if limit < 0
        else "若超过阈值只调整该预约，其他行程保留。"
        if limit < number(t, 0, 720)
        else "在预留延误内仍可按原计划安排。"
    )


bind = registry("让助手衔接航班", ["flight"])
rules = [
    bind(
        "airport_terminal",
        "把出发航站楼加入送机安排",
        "输入去机场分钟及希望提前到达的分钟，生成含机场代码与航站楼的出发安排",
        "60|130",
        airport_terminal,
    ),
    bind(
        "luggage_value",
        "带托运行李重新选航班",
        "分别输入已核实的首选和备选托运总费用，按含行李总额重新选更便宜的航班",
        "120|50",
        luggage_value,
    ),
    bind(
        "air_rail",
        "判断落地后能否转火车",
        "输入取行李、机场至车站、进站分钟与列车发车时间，计算同日换乘余量",
        "45|70|30|14:00",
        air_rail,
    ),
    bind(
        "landing_car",
        "计算落地接机等候窗口",
        "输入最短及最长出关取行李分钟，生成到达当地的接机时段",
        "35|80",
        landing_car,
    ),
    bind(
        "jetlag",
        "落地后恢复时间",
        "输入飞行多久算长途、长途及普通航程的恢复分钟，自动推迟第一项活动",
        "120|150|60",
        jetlag,
    ),
    bind(
        "airport_last",
        "判断机场末班接驳",
        "输入末班车时间、下机通关与到候车点分钟，判断能否搭乘机场公共交通",
        "22:00|40|15",
        airport_last,
    ),
    bind(
        "airport_parking",
        "自驾停车还是打车往返",
        "按停放天数、每日停车费、往返路费和打车往返总额比较机场交通",
        "4|60|50|280",
        airport_parking,
    ),
    bind(
        "missed_connection",
        "延误后保护后续预约",
        "输入最长容忍延误、落地接驳分钟和固定预约时刻，自动给出必须改签的时间阈值",
        "90|60|13:00",
        missed_connection,
    ),
]
