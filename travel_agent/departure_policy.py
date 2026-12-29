"""出发前复查策略。只生成独立的旅行版本，绝不改写原始日程、订单或用户编辑。"""
from __future__ import annotations

import re
from datetime import datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from .agent_models import AgentSession
from .models import DayPlan
from .travel_context import DateRange, WeatherContext
from .weather_review import _FIELDS, _OUTDOOR

BEIJING = ZoneInfo("Asia/Shanghai")
# 没有出发时刻时以行程首段的开始时间为界；车票和手工设置的更早出发时间优先。
_START = {"morning": 8, "afternoon": 12, "evening": 18}
_FIXED = re.compile(r"预约|已订|预订|不可改|固定|必须|取票|入场|航班|飞机|机场|高铁|列车|火车|动车|车站|接送|退房|入住|返程|出发|抵达|换乘|开车|自驾|\d{1,2}[:：点时]\d*")
# 补充旅行日程中常见的户外简称，避免只识别“户外”二字；不把雨备中的否定表达当成待改项目。
_ACTIVITY = re.compile(_OUTDOOR.pattern + r"|短骑|骑车|环湖|逛园林|游园|登高|看日出|海滩|沙滩|公园散步|夜游|湖畔散步|滑雪|赏花|观景台")
_INDOOR = re.compile(r"室内|博物馆|美术馆|展览|科技馆|商场|图书馆|咖啡|看展|展厅")
_FLEX = re.compile(r"自由活动|机动时间|自由安排|休息")
_WET_PLAN = re.compile(r"(?:雨备|雨天备选|室内备选)\s*[:：]\s*([^，。；、,;\n]{2,32})")
# 不承诺开放或余票。没有城市候选或无法确认场馆时，给出不要求跨区出行的替代。
_MUSEUM = {"杭州": "中国丝绸博物馆", "上海": "上海博物馆", "苏州": "苏州博物馆", "南京": "南京博物院",
           "北京": "首都博物馆", "哈尔滨": "黑龙江省博物馆", "成都": "成都博物馆", "广州": "广东省博物馆"}


class Change(BaseModel):
    day: int
    city: str
    period: str
    before: str
    after: str
    reason: str


class Revision(BaseModel):
    """一版完整逐日安排及可逐条核对的变更。保护项不计为改排。"""
    itinerary: list[DayPlan] = Field(default_factory=list)
    changes: list[Change] = Field(default_factory=list)
    notices: list[str] = Field(default_factory=list)


class DepartureReport(BaseModel):
    enabled: bool
    status: Literal["scheduled", "paused", "blocked", "ended", "ready", "partial", "unavailable"]
    departure: datetime
    next_check: datetime | None = None
    checked_at: datetime | None = None
    weather: WeatherContext | None = None
    revision: Revision = Field(default_factory=Revision)


def departure_time(session: AgentSession, dates: DateRange) -> datetime:
    """按北京时间计算检查窗口。预订提前量也算在出发之前，避免启程后再次自动调整。"""
    times = [datetime.combine(dates.start, time(_START.get(dates.start_period or "", 8)), BEIJING)]
    for booking in session.reservations:
        if booking.date == dates.start and booking.kind in {"train", "flight"}:
            times.append(datetime.combine(dates.start, booking.deadline, BEIJING) - timedelta(minutes=booking.buffer_minutes))
    for key, value in session.slot_departures.items():
        if key.startswith("1/") and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
            times.append(datetime.combine(dates.start, time.fromisoformat(value), BEIJING))
    return min(times)


def next_check(now: datetime, departure: datetime, *, retry: bool = False) -> datetime | None:
    """出发前 72 小时开始，每 6 小时复核一次，最后两小时加查一次。失败按小时重试。"""
    start = departure - timedelta(hours=72)
    if now < start:
        return start
    due = now + timedelta(hours=1 if retry else 6)
    last = departure - timedelta(hours=2)
    if now < last:
        due = min(due, last)
    return due if due < departure else None


def _locked(session: AgentSession, day: DayPlan, field: str) -> bool:
    """保护已有预订、手工确认的地点/时刻、引用及明确写死时间的项目。"""
    slot = f"{day.day}/{field}"
    for booking in session.reservations:
        hour = booking.deadline.hour
        period = "morning" if hour < 12 else "afternoon" if hour < 18 else "evening"
        if booking.day == day.day and period == field:
            return True
    return bool(field in day.revised_periods or _FIXED.search(getattr(day, field)) or slot in session.slot_departures
                or slot in session.slot_places or slot in session.imported_stops
                or any(c.period in (None, field) for c in day.citations))


def _backup(city: str, evening: bool, provided: str, day: DayPlan) -> str:
    """优先采用用户指定的同城雨备。晚间不假定展馆营业，不重复已安排的场所。"""
    site = provided or ("" if evening else _MUSEUM.get(city, ""))
    if site and not _ACTIVITY.search(site) and not any(site in getattr(day, f) for f in _FIELDS.values()):
        return f"改去{site}，先核实开放和预约；无法入内时在附近室内休息。"
    return "改在原活动附近的室内商场或咖啡馆休息，避免增加跨区交通。"


def replan(session: AgentSession, weather: WeatherContext, history: list[str]) -> Revision:
    """每次从归档原版生成，天气好转时自然恢复原顺序。只在同城同日的白天互换活动。"""
    revision = Revision(itinerary=[d.model_copy(deep=True) for d in session.snapshots[-1].itinerary])
    dates = weather.date_range
    if not dates:
        return revision
    forecasts = {d.day: d for d in weather.days}
    backups = [session.intent.facts.rain_backup] if session.intent else [m for text in history for m in _WET_PLAN.findall(text)]
    # 未声明适用城市的雨备不能跨城复用。
    provided = backups[-1] if backups and len(set(weather.route)) == 1 else ""
    for day in revision.itinerary:
        daily = forecasts.get(dates.start + timedelta(days=day.day - 1))
        if not daily:
            continue
        windows = {w.period: w for w in daily.windows}
        for period, window in windows.items():
            if not window.risks or period not in _FIELDS:
                continue
            field = _FIELDS[period]
            before = getattr(day, field)
            if not _ACTIVITY.search(before) or re.search("取消户外|不安排|不建议|避免户外|暂停户外|不再安排|不去|不排夜游", before):
                continue
            reason = f"{daily.city}{period}预报有{'、'.join(window.risks)}"
            if _locked(session, day, field):
                revision.notices.append(f"第{day.day}天{reason}，保留固定安排，请核实能否调整。")
                continue
            other = "上午" if period == "下午" else "下午"
            target = windows.get(other)
            other_field = _FIELDS[other]
            alternative = getattr(day, other_field)
            if (period != "晚上" and target and not target.risks and target.rain_percent is not None
                    and (_INDOOR.search(alternative) or _FLEX.search(alternative))
                    and not _ACTIVITY.search(alternative) and not _locked(session, day, other_field)
                    and not re.search("上午|下午|早上|午后|傍晚", before + alternative)):
                after = alternative
                setattr(day, other_field, before)
                revision.changes.append(Change(day=day.day, city=daily.city, period=other, before=alternative,
                                               after=before, reason=f"{reason}，将户外活动移到{other}"))
            else:
                # 空间信息不足时不尝试跨城或跨日换景点，优先采用原文已经指定的雨备。
                local = _WET_PLAN.search(before)
                after = _backup(daily.city, period == "晚上", provided, day)
                if local and not _ACTIVITY.search(local[1]):
                    after = f"采用原定雨备：{local[1]}。出发前核对是否开放。"
            setattr(day, field, after)
            revision.changes.append(Change(day=day.day, city=daily.city, period=period,
                                           before=before, after=after, reason=reason))
    return revision
