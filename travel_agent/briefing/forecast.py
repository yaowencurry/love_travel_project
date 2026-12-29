"""天气与季节。规则仅在有相应输入证据时参与规划。"""

from __future__ import annotations

from .core import Area, Context, Rule, clock, minute


def rain_route(c: Context) -> str | None:
    """按可接受的降雨概率决定是否切换备用场地。"""
    rain = c.number(r"降雨概率(\d{1,7})(?![\d.])%")
    cap = c.number(r"超过(\d{1,7})(?![\d.])%改室内")
    backup_match = c.last(r"雨备[: ]+([一-龥]+)")
    if not (rain is not None and cap is not None and backup_match):
        return None
    backup = backup_match[0]
    if cap < rain <= 100:
        return f"超过阈值 {rain - cap} 个百分点，建议改去{backup}，先查余票再保留原户外安排。"
    if rain <= cap <= 100:
        return f"未超过 {cap}% 的阈值，保留原安排，{backup}作为备选。"


def heat(c: Context) -> str | None:
    """识别体感温度超过个人上限并计算户外活动和高温窗口重合时间。"""
    feel = c.number(r"体感(\d{1,7})(?![\d.])度")
    cap = c.number(r"最多接受(\d{1,7})(?![\d.])度")
    start_match = c.last(r"高温(\d{1,2}:\d\d)-")
    end_match = c.last(r"高温\d+:\d+-(\d{1,2}:\d\d)")
    a_match = c.last(r"户外(\d{1,2}:\d\d)-")
    b_match = c.last(r"户外\d+:\d+-(\d{1,2}:\d\d)")
    if not (feel and cap and start_match and end_match and a_match and b_match):
        return None
    start = minute(start_match[0])
    end = minute(end_match[0])
    a = minute(a_match[0])
    b = minute(b_match[0])
    overlap = min(end, b) - max(start, a)
    if feel > cap and overlap > 0:
        return f"户外和高温重合 {overlap} 分钟，改到室内，剩余行程根据当地预警调整。"


def sunset(c: Context) -> str | None:
    """结合步行和布置时间倒推拍照动身时间。"""
    set_at_match = c.last(r"日落(\d{1,2}:\d\d)")
    walk = c.number(r"上山(\d{1,7})(?![\d.])分钟")
    setup = c.number(r"布置(\d{1,7})(?![\d.])分钟")
    if not (set_at_match and walk and setup is not None):
        return None
    set_at = minute(set_at_match[0])
    return f"建议 {clock(set_at - walk - setup)} 出发，{clock(set_at - setup)} 到机位，另核实天黑后的安全下山时间。"


def sunrise(c: Context) -> str | None:
    """对照日出前准备和首班车到达时间判断公共交通可行性。"""
    rise_match = c.last(r"日出(\d{1,2}:\d\d)")
    early = c.number(r"提前(\d{1,7})(?![\d.])分钟到")
    first_match = c.last(r"首班到达(\d{1,2}:\d\d)")
    if not (rise_match and early and first_match):
        return None
    rise = minute(rise_match[0])
    first = minute(first_match[0])
    if first > rise - early:
        return f"首班仍晚 {first - rise + early} 分钟，考虑住近一些或更换机位，不假设夜间有车。"


def wind(c: Context) -> str | None:
    """比对用户提供的索道停运风速和阵风预报。"""
    gust_match = c.last(r"阵风(\d{1,6}(?:\.\d{1,3})?)(?![\d.])米每秒")
    limit_match = c.last(r"索道停运线(\d{1,6}(?:\.\d{1,3})?)(?![\d.])米每秒")
    if not (gust_match and limit_match):
        return None
    gust = float(gust_match[0])
    limit = float(limit_match[0])
    if gust >= limit:
        return f"相对提供的停运线高出 {gust - limit:g} 米每秒，暂不依赖索道，改查运营公告和低海拔备选。"


def dry_slot(c: Context) -> str | None:
    """对分时预报寻找降水概率最低的连续两小时。"""
    start_match = c.last(r"从(\d{1,2}:\d\d)开始逐小时")
    data_match = c.last(r"逐小时降雨概率([0-9、]+)")
    if not (start_match and data_match):
        return None
    start = minute(start_match[0])
    data = data_match[0]
    values = [int(x) for x in data.split("、") if x]
    if 2 <= len(values) <= 48 and max(values) <= 100:
        i = min(range(len(values) - 1), key=lambda j: max(values[j : j + 2]))
        return f"优先 {clock(start + i * 60)} 至 {clock(start + i * 60 + 120)}，逐小时概率最高 {max(values[i : i + 2])}%，仍需雨备。"


def forecast_span(c: Context) -> str | None:
    """当行程超出预报范围，给出重新核查日。"""
    trip_match = c.last(r"出发(\d{4}-\d\d-\d\d)")
    span = c.number(r"预报覆盖(\d{1,7})(?![\d.])天")
    if not (trip_match and span):
        return None
    trip = trip_match[0]
    from datetime import date, timedelta

    check = date.fromisoformat(trip) - timedelta(days=span - 1)
    return f"若预报从当天算起，{check.isoformat()} 起复查出发日逐时天气。此前只按季节倾向准备。"


def sunlight(c: Context) -> str | None:
    """按日出日落和两端安全余量推算白天徒步上限。"""
    rise_match = c.last(r"日出(\d{1,2}:\d\d)")
    end_match = c.last(r"日落(\d{1,2}:\d\d)")
    gap = c.number(r"两头各留(\d{1,7})(?![\d.])分钟")
    if not (rise_match and end_match and gap):
        return None
    rise = minute(rise_match[0])
    end = minute(end_match[0])
    return f"日间活动最多 {max(0, end - rise - gap * 2)} 分钟，包含停留和折返。山区实际可见光时间还需核实。"


def layers(c: Context) -> str | None:
    """按温差和自定阈值决定是否携带中层衣物。"""
    low = c.number(r"最低(\d{1,7})(?![\d.])度")
    high = c.number(r"最高(\d{1,7})(?![\d.])度")
    cap = c.number(r"温差超过(\d{1,7})(?![\d.])度")
    if not (low is not None and high and cap):
        return None
    if high - low > cap:
        return f"温差 {high - low} 度，早晚带可脱卸中层，中午安排存放点。"


def tide(c: Context) -> str | None:
    """按官方给出的安全离开时间倒推最晚折返点。"""
    deadline_match = c.last(r"(\d{1,2}:\d\d)离开滩涂")
    walk = c.number(r"撤离(\d{1,7})(?![\d.])分钟")
    buffer = c.number(r"应急缓冲(\d{1,7})(?![\d.])分钟")
    if not (deadline_match and walk and buffer):
        return None
    deadline = minute(deadline_match[0])
    return f"仅按给定时限倒算，{clock(deadline - walk - buffer)} 前折返。须以现场封控和预警为准，不能据此判断安全。"


area = Area(
    "天气与季节",
    (
        Rule("雨天室内切换", rain_route, "suggestion", "降雨概率70%，超过40%改室内，雨备：省博物馆"),
        Rule("高温敏感时段", heat, "warning", "体感38度，最多接受32度，高温12:00-16:00，户外14:00-17:00"),
        Rule("落日前机位抵达", sunset, "constraint", "日落18:15，上山40分钟，布置15分钟"),
        Rule("日出观景与首班冲突", sunrise, "warning", "日出06:00，提前30分钟到，首班到达05:50"),
        Rule("大风停运替代", wind, "warning", "阵风18米每秒，索道停运线15米每秒"),
        Rule("避雨出行窗口", dry_slot, "suggestion", "从09:00开始逐小时降雨概率60、20、10、40"),
        Rule("天气有效期边界", forecast_span, "source", "出发2027-05-18，预报覆盖7天"),
        Rule("日照可用时长", sunlight, "constraint", "日出06:00，日落18:00，两头各留45分钟"),
        Rule("温差行李调整", layers, "suggestion", "最低8度，最高26度，温差超过12度加衣"),
        Rule("潮汐观景退场", tide, "warning", "要求15:00离开滩涂，撤离40分钟，应急缓冲20分钟"),
    ),
)
