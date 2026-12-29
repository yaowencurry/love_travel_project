"""交通衔接。规则仅在有相应输入证据时参与规划。"""

from __future__ import annotations

from .core import Area, Context, Rule, clock, minute


def airport(c: Context) -> str | None:
    """按起飞、提前到机场和叫车耗时给出最晚叫车时刻。"""
    flight_match = c.last(r"(\d{1,2}:\d\d)起飞")
    early = c.number(r"提前(\d{1,7})(?![\d.])分钟到机场")
    ride = c.number(r"车程(\d{1,7})(?![\d.])分钟")
    wait = c.number(r"等车(\d{1,7})(?![\d.])分钟")
    if not (flight_match and early and ride and wait is not None):
        return None
    flight = minute(flight_match[0])
    return f"最晚 {clock(flight - early - ride - wait)} 叫车，按要求在 {clock(flight - early)} 到机场。凌晨确认接单和航站楼。"


def layover(c: Context) -> str | None:
    """将跨时区中转的两段当地时间换算成实际衔接时间。"""
    land_match = c.last(r"落地(\d{1,2}:\d\d)")
    leave_match = c.last(r"转场后(\d{1,2}:\d\d)起飞")
    zone = c.number(r"当地快(\d{1,7})(?![\d.])小时")
    drive = c.number(r"转场(\d{1,7})(?![\d.])分钟")
    if not (land_match and leave_match and zone is not None and drive):
        return None
    land = minute(land_match[0])
    leave = minute(leave_match[0])
    return f"按同日换算，实际间隔 {leave - land - zone * 60} 分钟，扣除转场仅余 {leave - land - zone * 60 - drive} 分钟，另核实入境和安检。"


def connection(c: Context) -> str | None:
    """区分同站换乘与跨站重新安检的时间成本。"""
    a_match = c.last(r"高铁(\d{1,2}:\d\d)到")
    drive = c.number(r"换站(\d{1,7})(?![\d.])分钟")
    security = c.number(r"再安检(\d{1,7})(?![\d.])分钟")
    b_match = c.last(r"下趟(\d{1,2}:\d\d)开")
    if not (a_match and drive and security is not None and b_match):
        return None
    a = minute(a_match[0])
    b = minute(b_match[0])
    remain = b - a - drive - security
    if remain < 0:
        return f"换站至少缺 {-remain} 分钟，改查 {clock(a + drive + security)} 后的车次，另加停止检票余量。"
    return f"换站后至发车仅剩 {remain} 分钟，另查停止检票规则。"


def train_gate(c: Context) -> str | None:
    """扣除站内步行、验票和封闸时间。"""
    train_match = c.last(r"列车(\d{1,2}:\d\d)开")
    early = c.number(r"提前(\d{1,7})(?![\d.])分钟停检")
    walk = c.number(r"进站到检票口(\d{1,7})(?![\d.])分钟")
    if not (train_match and early and walk):
        return None
    train = minute(train_match[0])
    return f"最晚 {clock(train - early - walk)} 前进站，{clock(train - early)} 停检，旺季提前排队。"


def night_ride(c: Context) -> str | None:
    """跨零点时标明到达日和夜车时长以免重订一晚酒店。"""
    start_match = c.last(r"夜车(\d{1,2}:\d\d)开")
    end_match = c.last(r"次日(\d{1,2}:\d\d)到达")
    if not (start_match and end_match):
        return None
    start = minute(start_match[0])
    end = minute(end_match[0])
    return f"全程夜车 {1440 - start + end} 分钟，抵达为次日；核对首晚住宿是否必要及清晨寄存。"


def baggage_transfer(c: Context) -> str | None:
    """把二次托运关柜纳入可转机时间。"""
    land_match = c.last(r"落地(\d{1,2}:\d\d)")
    claim = c.number(r"取行李(\d{1,7})(?![\d.])分钟")
    bus = c.number(r"航站楼接驳(\d{1,7})(?![\d.])分钟")
    counter_match = c.last(r"(\d{1,2}:\d\d)停办托运")
    if not (land_match and claim and bus and counter_match):
        return None
    land = minute(land_match[0])
    counter = minute(counter_match[0])
    remaining = counter - land - claim - bus
    if remaining < 0:
        return f"预计晚 {-remaining} 分钟，不能依赖本次转机，另查航班。"
    return f"重新托运只剩 {remaining} 分钟，尚未扣下机和排队。"


def road_rest(c: Context) -> str | None:
    """按连续驾驶限制规划停车次数和最早抵达时间。"""
    leave_match = c.last(r"(\d{1,2}:\d\d)开车")
    drive = c.number(r"净驾驶(\d{1,7})(?![\d.])分钟")
    limit = c.number(r"每次最多开(\d{1,7})(?![\d.])分钟")
    pause = c.number(r"停靠(\d{1,7})(?![\d.])分钟")
    if not (leave_match and drive and limit and pause):
        return None
    leave = minute(leave_match[0])
    stops = (drive - 1) // limit
    return f"途中至少停 {stops} 次，合计休息 {stops * pause} 分钟，预计 {clock(leave + drive + stops * pause)} 抵达。不含堵车和用餐。"


def fuel_cost(c: Context) -> str | None:
    """按油耗和本地油价估算含通行费的行车总成本。"""
    distance_match = c.last(r"全程(\d{1,6}(?:\.\d{1,3})?)(?![\d.])公里")
    litres_match = c.last(r"百公里油耗(\d{1,6}(?:\.\d{1,3})?)(?![\d.])升")
    price_match = c.last(r"油价(\d{1,6}(?:\.\d{1,3})?)(?![\d.])元")
    toll = c.number(r"通行费(\d{1,7})(?![\d.])元")
    if not (distance_match and litres_match and price_match and toll is not None):
        return None
    distance = float(distance_match[0])
    litres = float(litres_match[0])
    price = float(price_match[0])
    return f"估计耗油 {distance * litres / 100:g} 升，含通行费共 {distance * litres * price / 100 + toll:.2f} 元。另核停车和租车费。"


def charge_gap(c: Context) -> str | None:
    """考虑保留电量后判断能否到指定补能站。"""
    km = c.number(r"满电续航(\d{1,7})(?![\d.])公里")
    power = c.number(r"现有(\d{1,7})(?![\d.])%电")
    reserve = c.number(r"保留(\d{1,7})(?![\d.])%电")
    next_stop = c.number(r"下一站(\d{1,7})(?![\d.])公里")
    if not (km and power is not None and reserve is not None and next_stop):
        return None
    if reserve <= 100 and power <= 100:
        usable = max(0, power - reserve) * km // 100
        if next_stop > usable:
            return f"按标称续航估算还差 {next_stop - usable} 公里，须在 {usable} 公里内更早补能，另留气温和爬坡余量。"


def charge_slot(c: Context) -> str | None:
    """根据实际平均充电功率推算和用餐重叠后的新增时间。"""
    energy_match = c.last(r"需补电(\d{1,6}(?:\.\d{1,3})?)(?![\d.])度")
    power_match = c.last(r"平均功率(\d{1,6}(?:\.\d{1,3})?)(?![\d.])千瓦")
    meal = c.number(r"吃饭(\d{1,7})(?![\d.])分钟")
    if not (energy_match and power_match and meal is not None):
        return None
    energy = float(energy_match[0])
    power = float(power_match[0])
    from math import ceil

    if power:
        cost = ceil(energy * 60 / power)
        return f"充电约 {cost} 分钟，同时用餐后额外等待 {max(0, cost - meal)} 分钟，不含排队。"


area = Area(
    "交通衔接",
    (
        Rule("起飞倒推叫车", airport, "constraint", "07:15起飞，提前120分钟到机场，车程55分钟，等车10分钟"),
        Rule("异地转机时区修正", layover, "warning", "落地12:00，转场后16:00起飞，当地快2小时，转场70分钟"),
        Rule("换站风险", connection, "warning", "高铁10:30到，换站45分钟，再安检20分钟，下趟11:25开"),
        Rule("停止检票安全边界", train_gate, "constraint", "列车15:10开，提前5分钟停检，进站到检票口18分钟"),
        Rule("夜车跨日住宿", night_ride, "suggestion", "夜车22:40开，次日06:20到达"),
        Rule(
            "非联程取件重托",
            baggage_transfer,
            "warning",
            "落地10:00，取行李35分钟，航站楼接驳25分钟，11:15停办托运",
        ),
        Rule(
            "长途自驾分段", road_rest, "suggestion", "08:00开车，净驾驶350分钟，每次最多开120分钟，停靠20分钟"
        ),
        Rule("油费与过路费合算", fuel_cost, "constraint", "全程500公里，百公里油耗7升，油价8元，通行费120元"),
        Rule("电车安全续航", charge_gap, "warning", "满电续航500公里，现有60%电，保留20%电，下一站230公里"),
        Rule("充电和用餐并行", charge_slot, "suggestion", "需补电35度，平均功率50千瓦，吃饭30分钟"),
    ),
)
