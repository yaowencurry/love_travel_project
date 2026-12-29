"""营业和预约。规则仅在有相应输入证据时参与规划。"""

from __future__ import annotations

from datetime import date, timedelta

from .core import Area, Context, Rule, clock, minute


def booking_day(c: Context) -> str | None:
    """从参观日和提前放票天数计算抢票提醒时间。"""
    trip_match = c.last(r"参观(\d{4}-\d\d-\d\d)")
    advance = c.number(r"提前(\d{1,7})(?![\d.])天放票")
    hour_match = c.last(r"每天(\d{1,2}:\d\d)开抢")
    if not (trip_match and advance and hour_match):
        return None
    trip = trip_match[0]
    hour = minute(hour_match[0])
    when = date.fromisoformat(trip) - timedelta(days=advance)
    return f"按你给出的规则，{when} {clock(hour)} 查看官方余票，未创建日历提醒或代订。"


def weekly(c: Context) -> str | None:
    """根据每周闭馆日找到行程中下一可选日。"""
    trip_match = c.last(r"计划(\d{4}-\d\d-\d\d)参观")
    closed_match = c.last(r"每周([一二三四五六日])闭馆")
    if not (trip_match and closed_match):
        return None
    trip = trip_match[0]
    closed = closed_match[0]
    day = date.fromisoformat(trip)
    if day.weekday() == "一二三四五六日".index(closed):
        return f"参观日撞上周{closed}闭馆，建议顺延至 {day + timedelta(days=1)}，若超出行程改换场馆。假日以公告为准。"


def entry_cut(c: Context) -> str | None:
    """分别考虑停止入场和清场时间，取更早的到达上限。"""
    cut_match = c.last(r"(\d{1,2}:\d\d)停止入场")
    end_match = c.last(r"(\d{1,2}:\d\d)闭馆")
    visit = c.number(r"需游览(\d{1,7})(?![\d.])分钟")
    if not (cut_match and end_match and visit):
        return None
    cut = minute(cut_match[0])
    end = minute(end_match[0])
    return f"请在 {clock(min(cut, end - visit))} 前入场，另加安检和取票时间。"


def split_hours(c: Context) -> str | None:
    """避免午休闭园把连续参观拆断。"""
    lunch_match = c.last(r"(\d{1,2}:\d\d)午休")
    resume_match = c.last(r"(\d{1,2}:\d\d)重开")
    arrival_match = c.last(r"(\d{1,2}:\d\d)到馆")
    visit = c.number(r"想逛(\d{1,7})(?![\d.])分钟")
    if not (lunch_match and resume_match and arrival_match and visit):
        return None
    lunch = minute(lunch_match[0])
    resume = minute(resume_match[0])
    arrival = minute(arrival_match[0])
    if arrival < resume and arrival + visit > lunch and lunch < resume:
        return (
            f"无法在午休前逛完，改至 {clock(resume)}，预计 {clock(resume + visit)} 结束，核对下午闭馆时间。"
        )


def quorum(c: Context) -> str | None:
    """按剩余名额判断全员同场是否可行。"""
    size = c.number(r"团队(\d{1,7})(?![\d.])人")
    am = c.number(r"上午余票(\d{1,7})(?![\d.])张")
    pm = c.number(r"下午余票(\d{1,7})(?![\d.])张")
    if not (size and am is not None and pm is not None):
        return None
    if max(am, pm) < size:
        fallback = (
            f"可考虑上午 {min(size, am)} 人，下午 {size - am} 人"
            if am + pm >= size
            else "两场合计也不够，换日"
        )
        return f"上午缺 {size - am} 张，下午还缺 {size - pm} 张。{fallback}，先征求分组同意。"


def sale_quota(c: Context) -> str | None:
    """按单笔票数上限给出需准备的订单数。"""
    qty = c.number(r"买(\d{1,7})(?![\d.])张票")
    limit = c.number(r"每单限购(\d{1,7})(?![\d.])张")
    if not (qty and limit):
        return None
    return f"按单笔上限至少 {(qty + limit - 1) // limit} 单，另查实名与账户限购。不得绕过限购。"


def refund_deadline(c: Context) -> str | None:
    """按预约时刻和退改时限算跨日截止时间。"""
    day_match = c.last(r"入住(\d{4}-\d\d-\d\d)")
    time_match = c.last(r"入住\d{4}-\d\d-\d\d (\d{1,2}:\d\d)")
    hours = c.number(r"提前(\d{1,7})(?![\d.])小时免费取消")
    if not (day_match and time_match and hours):
        return None
    day = day_match[0]
    time = minute(time_match[0])
    from datetime import datetime

    deadline = datetime.fromisoformat(day) + timedelta(minutes=time, hours=-hours)
    return f"按酒店当地时间，在 {deadline:%Y-%m-%d %H:%M} 前确认是否退订，以订单原文为准。"


def bundle_valid(c: Context) -> str | None:
    """用首刷日和连续自然日数核对最后可用日期。"""
    first_match = c.last(r"首刷(\d{4}-\d\d-\d\d)")
    span = c.number(r"连续(\d{1,7})(?![\d.])天有效")
    last_match = c.last(r"末次使用(\d{4}-\d\d-\d\d)")
    if not (first_match and span and last_match):
        return None
    first = first_match[0]
    last = last_match[0]
    end = date.fromisoformat(first) + timedelta(days=span - 1)
    late = (date.fromisoformat(last) - end).days
    if late > 0:
        return f"通票截至 {end}，末次使用时已过期 {late} 天。考虑推迟首刷或末项单买。"


def fixed_show(c: Context) -> str | None:
    """从开演时间扣除提前检票和排队安检。"""
    start_match = c.last(r"(\d{1,2}:\d\d)开演")
    lead = c.number(r"提前(\d{1,7})(?![\d.])分钟检票")
    queue = c.number(r"安检(\d{1,7})(?![\d.])分钟")
    if not (start_match and lead and queue is not None):
        return None
    start = minute(start_match[0])
    return (
        f"请在 {clock(start - lead - queue)} 前到场，{clock(start - lead)} 开始检票。不要把这段时间排给晚餐。"
    )


def reservation_order(c: Context) -> str | None:
    """从可预约场次中保留抵达后且赶得上离开的选项。"""
    options_match = c.last(r"可选场次([0-9:、]+)")
    arrival_match = c.last(r"(\d{1,2}:\d\d)抵达")
    leave_match = c.last(r"(\d{1,2}:\d\d)离开")
    duration = c.number(r"每场(\d{1,7})(?![\d.])分钟")
    if not (options_match and arrival_match and leave_match and duration):
        return None
    options = options_match[0]
    arrival = minute(arrival_match[0])
    leave = minute(leave_match[0])
    slots = sorted({minute(x) for x in options.split("、")})
    ok = "、".join(clock(x) for x in slots if arrival <= x <= leave - duration)
    return f"可选 {ok}，预订前再留入场缓冲。" if ok else "现有场次均无法完整参加，请换日或调整离开时间。"


area = Area(
    "营业和预约",
    (
        Rule("开售日期反推", booking_day, "constraint", "参观2027-03-02，提前7天放票，每天10:00开抢"),
        Rule("闭馆日顺延", weekly, "warning", "计划2027-05-03参观，每周一闭馆"),
        Rule("停止入场倒排", entry_cut, "constraint", "16:00停止入场，17:00闭馆，需游览100分钟"),
        Rule("午休闭园断档", split_hours, "suggestion", "12:00午休，14:00重开，11:30到馆，想逛80分钟"),
        Rule("团队余票拆分", quorum, "warning", "团队9人，上午余票5张，下午余票7张"),
        Rule("限购下单批次", sale_quota, "constraint", "买11张票，每单限购4张"),
        Rule("免费取消截止", refund_deadline, "constraint", "入住2027-03-01 14:00，提前36小时免费取消"),
        Rule("连续通票有效期", bundle_valid, "warning", "首刷2027-02-27，连续3天有效，末次使用2027-03-02"),
        Rule("演出检票衔接", fixed_show, "constraint", "19:30开演，提前20分钟检票，安检15分钟"),
        Rule(
            "多场次可行筛选",
            reservation_order,
            "suggestion",
            "可选场次09:00、11:00、14:00，10:10抵达，15:00离开，每场90分钟",
        ),
    ),
)
