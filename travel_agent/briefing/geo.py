"""地图与换乘。规则仅在有相应输入证据时参与规划。"""

from __future__ import annotations

import math

from .core import Area, Context, Rule, clock, minute


def crow_flight(first: str, second: str) -> float:
    """按纬度、经度计算球面大圆距离，仅用作路网距离的下界参考。"""
    a, b = map(float, first.split(","))
    x, y = map(float, second.split(","))
    if not (-90 <= a <= 90 and -90 <= x <= 90 and -180 <= b <= 180 and -180 <= y <= 180):
        raise ValueError("坐标越界")
    a, b, x, y = map(math.radians, (a, b, x, y))
    half = math.sin((x - a) / 2) ** 2 + math.cos(a) * math.cos(x) * math.sin((y - b) / 2) ** 2
    return 12742 * math.asin(math.sqrt(min(1, half)))


def lower_bound(c: Context) -> str | None:
    """用经纬度估计两站最小距离并区分路网耗时。"""
    a_match = c.last(r"起点\(([-\d.]+,[-\d.]+)\)")
    b_match = c.last(r"终点\(([-\d.]+,[-\d.]+)\)")
    if not (a_match and b_match):
        return None
    a = a_match[0]
    b = b_match[0]
    return f"两地直线约 {crow_flight(a, b):.1f} 公里，不能直接折算为通勤时间。需再核对路网。"


def detour(c: Context) -> str | None:
    """识别地理距离很近但路程很远的相邻景点。"""
    direct_match = c.last(r"直线(\d{1,6}(?:\.\d{1,3})?)(?![\d.])公里")
    road_match = c.last(r"(?:路程|驾车)(\d{1,6}(?:\.\d{1,3})?)(?![\d.])公里")
    if not (direct_match and road_match):
        return None
    direct = float(direct_match[0])
    road = float(road_match[0])
    if direct > 0 and road > direct:
        return f"实际路程是直线的 {road / direct:g} 倍。重查过江、山路或园区出入口，避免按直线分组。"


def ride_saving(c: Context) -> str | None:
    """把候车和进出站时间计入地铁与打车比较。"""
    rail = c.number(r"地铁(\d{1,7})(?![\d.])分钟")
    wait = c.number(r"候车(\d{1,7})(?![\d.])分钟")
    access = c.number(r"进出站(\d{1,7})(?![\d.])分钟")
    cab = c.number(r"打车(\d{1,7})(?![\d.])分钟")
    if not (rail and wait is not None and access is not None and cab):
        return None
    diff = rail + wait + access - cab
    advantage = f"打车快 {diff} 分钟" if diff > 0 else f"地铁节约 {-diff} 分钟"
    return f"地铁全程 {rail + wait + access} 分钟，{advantage}。打车估时须含等车。"


def shuttle(c: Context) -> str | None:
    """按首班和发车间隔计算最近可赶的摆渡车。"""
    start_match = c.last(r"首班(\d{1,2}:\d\d)")
    gap = c.number(r"每(\d{1,7})(?![\d.])分钟一班")
    arrival_match = c.last(r"(\d{1,2}:\d\d)到站")
    if not (start_match and gap and arrival_match):
        return None
    start = minute(start_match[0])
    arrival = minute(arrival_match[0])
    next_bus = start + max(0, (arrival - start + gap - 1) // gap) * gap
    return f"按等间隔估算 {clock(next_bus)} 发车，等 {next_bus - arrival} 分钟。另查末班和停运日。"


def bike_walk(c: Context) -> str | None:
    """把找车和还车开销换算成改骑车的起始距离。"""
    walk_match = c.last(r"步行时速(\d{1,6}(?:\.\d{1,3})?)(?![\d.])公里")
    bike_match = c.last(r"骑行时速(\d{1,6}(?:\.\d{1,3})?)(?![\d.])公里")
    extra = c.number(r"取还车(\d{1,7})(?![\d.])分钟")
    if not (walk_match and bike_match and extra):
        return None
    walk = float(walk_match[0])
    bike = float(bike_match[0])
    if bike > walk > 0:
        return f"同路程超过 {extra / (60 / walk - 60 / bike):.2f} 公里时骑车才省时，先确认能否还车。"


def late_meet(c: Context) -> str | None:
    """取多方到达的最晚时刻推算共同出发与等待。"""
    a_match = c.last(r"甲组(\d{1,2}:\d\d)到")
    b_match = c.last(r"乙组(\d{1,2}:\d\d)到")
    gap = c.number(r"集合缓冲(\d{1,7})(?![\d.])分钟")
    if not (a_match and b_match and gap is not None):
        return None
    a = minute(a_match[0])
    b = minute(b_match[0])
    return f"建议 {clock(max(a, b) + gap)} 一起出发，先到的一组可利用 {abs(a - b)} 分钟寄存或取票。"


def luggage_route(c: Context) -> str | None:
    """比较折返酒店取行李与站内寄存的时间差。"""
    back = c.number(r"回酒店取行李(\d{1,7})(?![\d.])分钟")
    drop = c.number(r"车站寄存取件(\d{1,7})(?![\d.])分钟")
    if not (back and drop):
        return None
    if back > drop:
        return f"改在车站寄存节约 {back - drop} 分钟。先确认柜子尺寸、服务时间和费用。"


def lot_cost(c: Context) -> str | None:
    """按不足一小时进一档及当日封顶计算停车费。"""
    stay = c.number(r"停车(\d{1,7})(?![\d.])分钟")
    unit = c.number(r"每小时(\d{1,7})(?![\d.])元")
    cap = c.number(r"封顶(\d{1,7})(?![\d.])元")
    if not (stay and unit and cap):
        return None
    return f"按同日整小时向上计费，预计停车 {min((stay + 59) // 60 * unit, cap)} 元。跨日须重算。"


def last_bus(c: Context) -> str | None:
    """步行进站时间计入末班车余量。"""
    leave_match = c.last(r"(\d{1,2}:\d\d)离场")
    walk = c.number(r"步行到站(\d{1,7})(?![\d.])分钟")
    last_match = c.last(r"末班(\d{1,2}:\d\d)")
    if not (leave_match and walk and last_match):
        return None
    leave = minute(leave_match[0])
    last = minute(last_match[0])
    slack = last - leave - walk
    if slack < 0:
        return f"到站比末班晚 {-slack} 分钟，最迟 {clock(last - walk)} 离场，建议再留候车时间。"
    return f"到站距末班有 {slack} 分钟，仍需核实站点和方向。"


def direction_gap(c: Context) -> str | None:
    """用双向耗时纠正按去程翻倍的返程误差。"""
    outward = c.number(r"去程(\d{1,7})(?![\d.])分钟")
    back = c.number(r"返程(\d{1,7})(?![\d.])分钟")
    if not (outward and back):
        return None
    return f"往返 {outward + back} 分钟，返程相对去程相差 {abs(outward - back)} 分钟，按各自方向排程。"


area = Area(
    "地图与换乘",
    (
        Rule("两点直线距离", lower_bound, "suggestion", "起点(30,120)，终点(31,120)"),
        Rule("绕行系数", detour, "warning", "直线2公里，路程7公里"),
        Rule("换乘综合耗时", ride_saving, "suggestion", "地铁25分钟，候车6分钟，进出站12分钟，打车35分钟"),
        Rule("摆渡班次推算", shuttle, "constraint", "首班08:00，每20分钟一班，09:11到站"),
        Rule("骑行与步行盈亏点", bike_walk, "suggestion", "步行时速4公里，骑行时速12公里，取还车10分钟"),
        Rule("不同出发地共同集合", late_meet, "constraint", "甲组09:00到，乙组09:40到，集合缓冲10分钟"),
        Rule("寄存绕行价值", luggage_route, "suggestion", "回酒店取行李50分钟，车站寄存取件15分钟"),
        Rule("停车封顶核算", lot_cost, "constraint", "停车185分钟，每小时10元，封顶35元"),
        Rule("末班车可达性", last_bus, "warning", "21:40离场，步行到站25分钟，末班22:00"),
        Rule("反向返程估时", direction_gap, "constraint", "去程35分钟，返程60分钟"),
    ),
)
