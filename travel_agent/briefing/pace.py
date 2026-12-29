"""出行节奏。规则仅在有相应输入证据时参与规划。"""

from __future__ import annotations

from .core import Area, Context, Rule, clock, minute


def daily_window(c: Context) -> str | None:
    """按最早出门和回住处的要求划定活动窗口。"""
    start_match = c.last(r"(\d{1,2}:\d\d)(?:出门|出发)")
    end_match = c.last(r"(\d{1,2}:\d\d)(?:回酒店|回住处|结束活动)")
    if not (start_match and end_match):
        return None
    start = minute(start_match[0])
    end = minute(end_match[0])
    if end > start:
        return f"每天共 {end - start} 分钟，含往返、用餐和休息。优先在该时段内排程。"


def nap(c: Context) -> str | None:
    """把孩子午睡前后往返也从游玩时间里扣掉。"""
    start_match = c.last(r"(\d{1,2}:\d\d)午睡")
    length = c.number(r"睡\s*(\d{1,7})(?![\d.])分钟")
    ride = c.number(r"单程\s*(\d{1,7})(?![\d.])分钟")
    if not (start_match and length and ride):
        return None
    start = minute(start_match[0])
    return f"请保留 {clock(start - ride)} 至 {clock(start + length + ride)}，含往返住宿的时间。"


def walk_cap(c: Context) -> str | None:
    """按每日体力上限算出需要坐车代替的距离。"""
    limit_match = c.last(r"(?:最多走|步行上限)(\d{1,6}(?:\.\d{1,3})?)(?![\d.])公里")
    walk_match = c.last(r"(?:计划|预计)步行(\d{1,6}(?:\.\d{1,3})?)(?![\d.])公里")
    if not (limit_match and walk_match):
        return None
    limit = float(limit_match[0])
    walk = float(walk_match[0])
    if walk > limit:
        return f"步行至少减少 {walk - limit:g} 公里。优先替换连接景点的路段，保留游览段。"


def rest_stops(c: Context) -> str | None:
    """为长距离徒步按指定频率插入休息且终点不重复加时。"""
    walk = c.number(r"(?:徒步|步行)(\d{1,7})(?![\d.])分钟")
    interval = c.number(r"每走(\d{1,7})(?![\d.])分钟")
    pause = c.number(r"休息(\d{1,7})(?![\d.])分钟")
    if not (walk and interval and pause):
        return None
    count = (walk - 1) // interval
    return f"中途休息 {count} 次，全程 {walk + count * pause} 分钟。途中选可坐下的补给点。"


def stay_floor(c: Context) -> str | None:
    """从到店和次日起床时间识别睡眠不足。"""
    arrive_match = c.last(r"(\d{1,2}:\d\d)(?:到酒店|入住)")
    wake_match = c.last(r"次日(\d{1,2}:\d\d)起床")
    need = c.number(r"至少睡(\d{1,7})(?![\d.])小时")
    if not (arrive_match and wake_match and need):
        return None
    arrive = minute(arrive_match[0])
    wake = minute(wake_match[0])
    available = 1440 + wake - arrive
    if available < need * 60:
        return f"最多休息 {available} 分钟，比目标少 {need * 60 - available} 分钟。考虑提前回酒店或推迟早起。"


def free_time(c: Context) -> str | None:
    """从每天活动窗口预扣指定自由时间比例。"""
    window = c.number(r"每天可用(\d{1,7})(?![\d.])分钟")
    share = c.number(r"(?:留白|自由活动占)(\d{1,7})(?![\d.])%")
    if not (window and share):
        return None
    if share <= 100:
        planned = window * (100 - share) // 100
        return f"每天只排 {planned} 分钟，留下 {window - planned} 分钟临时探索。"


def stop_ceiling(c: Context) -> str | None:
    """按可玩时长和平均交通耗时决定最多去几站。"""
    window = c.number(r"游玩时间(\d{1,7})(?![\d.])分钟")
    visit = c.number(r"每站(\d{1,7})(?![\d.])分钟")
    gap = c.number(r"站间(\d{1,7})(?![\d.])分钟")
    if not (window and visit and gap is not None):
        return None
    return f"扣除站间移动后最多 {(window + gap) // (visit + gap)} 站，另留首末接驳。"


def pace_distance(c: Context) -> str | None:
    """把散步时间换成可步行往返的最远距离。"""
    window = c.number(r"散步(\d{1,7})(?![\d.])分钟")
    speed_match = c.last(r"步速(\d{1,6}(?:\.\d{1,3})?)(?![\d.])公里(?:每小时|/小时)")
    if not (window and speed_match):
        return None
    speed = float(speed_match[0])
    return f"原路往返单程不超过 {window * speed / 120:g} 公里，停留时间另扣。"


def flex_days(c: Context) -> str | None:
    """按连玩天数给出整段旅行的休整日。"""
    days = c.number(r"(?:行程|一共)(\d{1,7})(?![\d.])天")
    interval = c.number(r"每玩(\d{1,7})(?![\d.])天休息(?:一|1)天")
    if not (days and interval):
        return None
    if interval < days <= 90:
        days_off = "、".join(map(str, range(interval + 1, days + 1, interval + 1)))
        return f"第 {days_off} 天以休整为主，不放跨城和不可退项目。"


def hard_return(c: Context) -> str | None:
    """尊重门禁和夜间活动结束后的回程缓冲。"""
    limit_match = c.last(r"(?:门禁|最晚回去)(\d{1,2}:\d\d)")
    travel = c.number(r"回程(\d{1,7})(?![\d.])分钟")
    extra = c.number(r"缓冲(\d{1,7})(?![\d.])分钟")
    if not (limit_match and travel and extra is not None):
        return None
    limit = minute(limit_match[0])
    return f"请在 {clock(limit - travel - extra)} 前离场，避开压线返程。"


area = Area(
    "出行节奏",
    (
        Rule("每天可排时长", daily_window, "constraint", "每天09:30出门，18:00回酒店"),
        Rule("午睡避让", nap, "constraint", "宝宝13:00午睡，睡90分钟，单程20分钟"),
        Rule("步行超量替换", walk_cap, "warning", "每天最多走4公里，计划步行7公里"),
        Rule("连续步行休息点", rest_stops, "constraint", "徒步130分钟，每走45分钟休息10分钟"),
        Rule("晚到早起睡眠核对", stay_floor, "warning", "23:40到酒店，次日06:00起床，至少睡8小时"),
        Rule("自由时间保留", free_time, "suggestion", "每天可用600分钟，留白25%"),
        Rule("景点数量封顶", stop_ceiling, "suggestion", "游玩时间360分钟，每站90分钟，站间30分钟"),
        Rule("慢行半径", pace_distance, "suggestion", "散步60分钟，步速3公里每小时"),
        Rule("机动日分布", flex_days, "suggestion", "行程9天，每玩2天休息一天"),
        Rule("最晚离场", hard_return, "constraint", "门禁22:00，回程40分钟，缓冲15分钟"),
    ),
)
