"""风险处理。规则仅在有相应输入证据时参与规划。"""

from __future__ import annotations

import re
from datetime import date, timedelta

from .core import Area, Context, Rule, clock, minute


def passport(c: Context) -> str | None:
    """根据用户提供的有效期天数要求核对回程日期，避免推断目的地政策。"""
    leave_match = c.last(r"返程(\d{4}-\d\d-\d\d)")
    expiry_match = c.last(r"护照到期(\d{4}-\d\d-\d\d)")
    days = c.number(r"需剩余(\d{1,7})(?![\d.])天")
    if not (leave_match and expiry_match and days):
        return None
    leave = leave_match[0]
    expiry = expiry_match[0]
    left = (date.fromisoformat(expiry) - date.fromisoformat(leave)).days
    if left < days:
        return f"以返程日为基准，有效期距你的要求差 {days - left} 天。下单前查官方口径与换发时间。"


def stay_days(c: Context) -> str | None:
    """按含入境和出境日的口径检查给定停留上限。"""
    a_match = c.last(r"入境(\d{4}-\d\d-\d\d)")
    b_match = c.last(r"出境(\d{4}-\d\d-\d\d)")
    limit = c.number(r"可停留(\d{1,7})(?![\d.])天")
    if not (a_match and b_match and limit):
        return None
    a = a_match[0]
    b = b_match[0]
    start = date.fromisoformat(a)
    duration = (date.fromisoformat(b) - start).days + 1
    if duration > limit:
        return f"若首尾都计入，超过 {duration - limit} 天，建议最迟 {start + timedelta(days=limit - 1)} 离开，按当地规定复核。"


def visa_gap(c: Context) -> str | None:
    """按给定工作日数排除周末推算送签时间风险。"""
    start_match = c.last(r"送签(\d{4}-\d\d-\d\d)")
    count = c.number(r"办理(\d{1,7})(?![\d.])个工作日")
    leave_match = c.last(r"出发(\d{4}-\d\d-\d\d)")
    if not (start_match and count and leave_match):
        return None
    start = start_match[0]
    leave = leave_match[0]
    if count <= 260:
        current = date.fromisoformat(start)
        while count:
            current += timedelta(days=1)
            count -= int(current.weekday() < 5)
        return f"送签次日起算，预计 {current}，距出发 {(date.fromisoformat(leave) - current).days} 天。不含节假日和寄送，出签时间待核实。"


def insurance(c: Context) -> str | None:
    """按行程与保单取交集计算缺少覆盖的自然日数。"""
    a_match = c.last(r"行期(\d{4}-\d\d-\d\d)")
    b_match = c.last(r"行期[\d-]+至(\d{4}-\d\d-\d\d)")
    x_match = c.last(r"保单(\d{4}-\d\d-\d\d)")
    y_match = c.last(r"保单[\d-]+至(\d{4}-\d\d-\d\d)")
    if not (a_match and b_match and x_match and y_match):
        return None
    a = a_match[0]
    b = b_match[0]
    x = x_match[0]
    y = y_match[0]
    first, last, start, end = map(date.fromisoformat, (a, b, x, y))
    if first <= last and start <= end:
        overlap = max(0, (min(last, end) - max(first, start)).days + 1)
        return (
            f"按日历日期，行程未覆盖 {(last - first).days + 1 - overlap} 天，另核保障生效时刻、地区和项目。"
        )


def overnight(c: Context) -> str | None:
    """按相邻酒店退房与入住日计算漏订或重订的夜数。"""
    out_match = c.last(r"前店退房(\d{4}-\d\d-\d\d)")
    checkin_match = c.last(r"后店入住(\d{4}-\d\d-\d\d)")
    if not (out_match and checkin_match):
        return None
    out = out_match[0]
    checkin = checkin_match[0]
    gap = (date.fromisoformat(checkin) - date.fromisoformat(out)).days
    if gap:
        return (
            f"住宿空缺 {gap} 晚，核实是否夜车过夜。" if gap > 0 else f"两段住宿重叠 {-gap} 晚，先查退改条款。"
        )


def desk_closed(c: Context) -> str | None:
    """夜间抵达时判断是否需要提前准备自助入住。"""
    close_match = c.last(r"前台到(\d{1,2}:\d\d)")
    arrival_match = c.last(r"落地(\d{1,2}:\d\d)")
    bags = c.number(r"出机场(\d{1,7})(?![\d.])分钟")
    drive = c.number(r"到店(\d{1,7})(?![\d.])分钟")
    if not (close_match and arrival_match and bags is not None and drive):
        return None
    close = minute(close_match[0])
    arrival = minute(arrival_match[0])
    eta = arrival + bags + drive
    if eta > close:
        return f"预计 {clock(eta)} 到店，较前台结束晚 {eta - close} 分钟。需先确认夜间入住和保留房间。"


def rent_period(c: Context) -> str | None:
    """按每满24小时加宽限期判断多算一天的风险。"""
    hours = c.number(r"租车(\d{1,7})(?![\d.])小时")
    grace = c.number(r"宽限(\d{1,7})(?![\d.])小时")
    price = c.number(r"日租(\d{1,7})(?![\d.])元")
    if not (hours and grace is not None and price):
        return None
    if grace < 24:
        days = max(1, (hours - grace + 23) // 24)
        return f"按给定整日上取整口径计 {days} 天，约 {days * price} 元，核实超时阶梯收费。"


def mountain_return(c: Context) -> str | None:
    """按最晚下山、下撤倍数和余量算出最晚折返时间。"""
    limit_match = c.last(r"(\d{1,2}:\d\d)下山")
    walk = c.number(r"上行(\d{1,7})(?![\d.])分钟")
    rate = c.number(r"下撤耗时(\d{1,7})(?![\d.])%")
    spare = c.number(r"安全余量(\d{1,7})(?![\d.])分钟")
    if not (limit_match and walk and rate and spare):
        return None
    limit = minute(limit_match[0])
    return f"仅按给定估计，最晚 {clock(limit - (walk * rate + 99) // 100 - spare)} 折返。天气变化、体力不足时提前结束，服从现场管理。"


def battery(c: Context) -> str | None:
    """判断导航耗电后能否满足剩余电量要求。"""
    power = c.number(r"手机剩余(\d{1,7})(?![\d.])%")
    rate = c.number(r"导航每小时(\d{1,7})(?![\d.])%")
    time = c.number(r"需导航(\d{1,7})(?![\d.])小时")
    floor = c.number(r"最低保留(\d{1,7})(?![\d.])%")
    if not (power is not None and rate and time and floor is not None):
        return None
    gap = floor + rate * time - power
    if gap > 0 and max(power, rate, floor) <= 100:
        return f"预估电量缺 {gap} 个百分点。先充电、下载离线地图并备份地址。"


def wallet(c: Context) -> str | None:
    """排除不可刷卡的费用后核对所需现金和零钱。"""
    cash = c.number(r"现金(\d{1,7})(?![\d.])元")
    values_match = c.last(r"只收现金[: ]+([一-龥0-9、]+)元")
    if not (cash is not None and values_match):
        return None
    values = values_match[0]
    need = sum(map(int, re.findall(r"\d+", values)))
    if need > cash:
        return f"现金项目共 {need} 元，现金不足 {need - cash} 元，提前核对取现点或替代支付。"


area = Area(
    "风险处理",
    (
        Rule("证件有效期核查", passport, "warning", "返程2027-07-01，护照到期2027-08-01，需剩余90天"),
        Rule("允许停留天数", stay_days, "warning", "入境2027-06-01，出境2027-06-18，可停留15天"),
        Rule("签证时间余量", visa_gap, "warning", "送签2027-03-01，办理5个工作日，出发2027-03-06"),
        Rule("保障日期缺口", insurance, "warning", "行期2027-07-01至2027-07-10，保单2027-07-02至2027-07-08"),
        Rule("住宿断档识别", overnight, "warning", "前店退房2027-07-10，后店入住2027-07-12"),
        Rule("前台关门风险", desk_closed, "warning", "前台到22:00，落地21:00，出机场45分钟，到店65分钟"),
        Rule("租车超时计费", rent_period, "warning", "租车51小时，宽限1小时，日租300元"),
        Rule(
            "山路折返闹钟",
            mountain_return,
            "warning",
            "要求17:00下山，上行120分钟，下撤耗时80%，安全余量30分钟",
        ),
        Rule("离线导航电量预警", battery, "warning", "手机剩余55%，导航每小时12%，需导航4小时，最低保留15%"),
        Rule("现金支付缺口", wallet, "warning", "现金500元，只收现金：船票200、摆渡50、住宿400元"),
    ),
)
