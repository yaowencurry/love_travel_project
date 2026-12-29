from __future__ import annotations

from datetime import date, datetime, timedelta
import re
from typing import Callable
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, field_validator

from .forecast_text import forecast_text

from travel_agent.models import TripRequest
from travel_agent.trip_duration import trip_duration_days
from travel_agent.weather_dates import NEXT_WEEK, WEEKDAY, calendar_days, dated_stops, route_length, week_start, weekday_date


class DateRange(BaseModel):
    start: date
    end: date
    start_period: str | None = None
    end_period: str | None = None


class TemporalContext(BaseModel):
    current_time: datetime
    timezone: str
    resolved_date_label: str | None = None
    date_range: DateRange | None = None
    # 整周只限定可查天气的范围。行程天数、报价、预约和出发提醒仍只读 date_range。
    forecast_range: DateRange | None = None
    explanation: str

    @property
    def weather_dates(self) -> DateRange | None:
        """明确出行日期优先，其次使用仅供查询的自然周。"""
        return self.date_range or self.forecast_range


class HolidayContext(BaseModel):
    is_weekend: bool
    is_public_holiday: bool
    is_adjusted_workday: bool = False
    holiday_name: str | None = None
    crowding_risk: str
    price_risk: str
    notes: list[str] = Field(default_factory=list)


class ForecastWindow(BaseModel):
    """一个当地时段。概率为该时段最大小时值，不是整段下雨的概率。"""
    period: str
    condition: str
    low: int
    high: int
    rain_percent: int | None = None
    wind_kmh: int | None = None
    risks: list[str] = Field(default_factory=list)


class ForecastDay(BaseModel):
    # 以当地日历日期关联目的地。兼容旧的单城市归档。
    city: str = ""
    timezone: str | None = None
    fetched_at: datetime | None = None
    day: date
    windows: list[ForecastWindow]
    advice: str


class WeatherContext(BaseModel):
    # 老行程在读取时沿用相同的展示规则，不丢失来源字段。
    _readable = field_validator("summary", "family_advice")(forecast_text)

    destination: str
    date_range: DateRange | None = None
    summary: str
    temperature_low_c: int | None = None
    temperature_high_c: int | None = None
    rain_risk: str
    comfort_level: str
    family_advice: str
    # 旧归档没有逐日数据时仍可回读。新查询缺失时不再编造固定季节温度。
    source: str = "stable_estimate"
    fetched_at: datetime | None = None
    timezone: str | None = None
    days: list[ForecastDay] = Field(default_factory=list)
    # 与出发日对齐，即使某个城市查询失败，也保留该日对应的地点。
    route: list[str] = Field(default_factory=list)
    missing_dates: list[date] = Field(default_factory=list)


class TravelEnvironmentContext(BaseModel):
    temporal_context: TemporalContext
    holiday_context: HolidayContext
    weather_context: WeatherContext


class TravelContextProvider:
    def __init__(
        self,
        *,
        timezone_name: str = "Asia/Shanghai",
        now_provider: Callable[[], datetime] | None = None,
    ) -> None:
        self.timezone_name = timezone_name
        self.timezone = ZoneInfo(timezone_name)
        self.now_provider = now_provider or (lambda: datetime.now(self.timezone))

    def build(
        self, *, user_message: str, request: TripRequest | None, reference_time: datetime | None = None,
    ) -> TravelEnvironmentContext:
        # 历史里的“周六”“明天”相对原消息解析，跨日继续规划时不能滚到下一周。
        now = self._now()
        anchor = reference_time.astimezone(self.timezone) if reference_time else now
        temporal = self.resolve_temporal_context(
            user_message=user_message, now=anchor, default_days=request.days if request else None,
        )
        temporal.current_time = now
        holiday = self.resolve_holiday_context(temporal)
        weather = self.resolve_weather_context(request=request, temporal=temporal)
        return TravelEnvironmentContext(
            temporal_context=temporal,
            holiday_context=holiday,
            weather_context=weather,
        )

    def resolve_temporal_context(
        self, *, user_message: str, now: datetime | None = None, default_days: int | None = None,
    ) -> TemporalContext:
        current = now or self._now()
        label: str | None = None
        date_range: DateRange | None = None
        # 明确起止日期优先。仅给出出发日时才用天数推算，出发日计为第一天。
        infer_end = False
        if stops := dated_stops(user_message, current.date()):
            label = "逐日安排"
            date_range = self._with_default_periods(DateRange(start=stops[0][0], end=stops[-1][0]))
        elif explicit := calendar_days(user_message, current.date()):
            start, end, first, last = explicit
            label = "明确出行时间"
            infer_end = end is None
            date_range = DateRange(start=start, end=end or start,
                                   start_period=self._period_value(first), end_period=self._period_value(last))
        elif weekdays := list(WEEKDAY.finditer(user_message)):
            # “从周六改成周日”取最新目标。连续区间的结束日可以省略相对周前缀。
            match = weekdays[-1]
            label = match.group()
            start = target = weekday_date(match, current.date())
            infer_end = True
            if len(weekdays) >= 2:
                first = weekdays[-2]
                between = user_message[first.end():match.start()].strip()
                if between in {"到", "至", "-", "—"}:
                    infer_end = False
                    start = weekday_date(first, current.date())
                    if not match[1]:
                        target = start + timedelta(days=(target.weekday() - start.weekday()) % 7)
                    elif target < start:
                        target += timedelta(days=7)
            date_range = self._with_default_periods(DateRange(start=start, end=target))
        elif weekend := re.search(r"(下下|下)个?周末", user_message):
            label = weekend[0]
            date_range = self._with_default_periods(self._weekend_range(week_start(current.date(), weekend[1])))
        # “周末玩两天”只给出偏好，不能当成已经选了本周末，否则会把模型建议的下周末判为冲突。
        elif re.search(r"(?:本|这(?:个)?)周末", user_message):
            label = "本周末"
            date_range = self._with_default_periods(self._weekend_range(current.date()))
        elif "后天" in user_message:
            label = "后天"
            infer_end = True
            target = current.date() + timedelta(days=2)
            date_range = DateRange(start=target, end=target, start_period="morning", end_period="afternoon")
        elif "明天" in user_message:
            label = "明天"
            infer_end = True
            target = current.date() + timedelta(days=1)
            date_range = DateRange(start=target, end=target, start_period="morning", end_period="afternoon")
        elif "今天" in user_message:
            label = "今天"
            infer_end = True
            date_range = self._with_default_periods(DateRange(start=current.date(), end=current.date()))
        elif week := NEXT_WEEK.search(user_message):
            # 只知道“下周去玩三天”时，可以先比较整周的天气，但不能假定周一出发。
            # 具体日、周末、明确起止时间均已在前面的分支处理。
            monday = week_start(current.date(), week[1])
            sunday = monday + timedelta(days=6)
            return TemporalContext(
                current_time=current, timezone=self.timezone_name, resolved_date_label=week[0],
                forecast_range=DateRange(start=monday, end=sunday),
                explanation=f"“{week[0]}”为 {monday}（周一）至 {sunday}（周日）。可查整周天气，具体出行日未定。",
            )
        if date_range and infer_end:
            # 延迟导入以避免时间模型与气象适配器在模块初始化时相互引用。
            from .weather_route import city_stays
            duration = len(city_stays(user_message)) or trip_duration_days(user_message) or max(route_length(user_message), default_days or 1)
            date_range.end = date_range.start + timedelta(days=duration - 1)
        explanation = (
            f"已将“{label}”解析为 {date_range.start.isoformat()} {self._period_label(date_range.start_period)} 至 {date_range.end.isoformat()} {self._period_label(date_range.end_period)}。"
            if label and date_range
            else "未发现明确出行时间范围，需要确认开始/结束日期和上午/下午。"
        )
        return TemporalContext(
            current_time=current,
            timezone=self.timezone_name,
            resolved_date_label=label,
            date_range=date_range,
            explanation=explanation,
        )

    def resolve_holiday_context(self, temporal: TemporalContext) -> HolidayContext:
        days = self._dates(temporal.date_range)
        is_weekend = bool(days) and any(day.weekday() >= 5 for day in days)
        holiday_name = self._holiday_name(days)
        is_public_holiday = holiday_name is not None
        if is_public_holiday:
            crowding_risk = "high"
            notes = [f"{holiday_name} 出行拥挤风险较高。"]
        elif is_weekend:
            crowding_risk = "medium"
            notes = ["周末亲子和主题乐园客流通常高于工作日。"]
        else:
            crowding_risk = "low"
            # 日历只用于提示客流风险，不能用工作日推断同条件房价。
            notes = ["行程在工作日，具体客流请以景区公告为准。"] if days else ["日期未明确，假期风险仅作保守提示。"]
        return HolidayContext(
            is_weekend=is_weekend,
            is_public_holiday=is_public_holiday,
            holiday_name=holiday_name,
            crowding_risk=crowding_risk,
            # 保留历史导出所需字段，但日历没有同条件报价，不给价格风险分级。
            price_risk="待核实",
            notes=notes,
        )

    def resolve_weather_context(self, *, request: TripRequest | None, temporal: TemporalContext) -> WeatherContext:
        """同步时间解析不触网。只有规划服务在权限与地点校验后才能填入真实预报。"""
        return WeatherContext(
            destination=request.destination if request else "目的地", date_range=temporal.weather_dates,
            summary="尚未核实天气。" if temporal.weather_dates else "明确日期后再查天气。",
            rain_risk="unknown", comfort_level="unknown", source="unavailable",
            family_advice="保留室内备选，出发前复查当地预报。",
        )

    def _now(self) -> datetime:
        current = self.now_provider()
        if current.tzinfo is None:
            current = current.replace(tzinfo=self.timezone)
        return current.astimezone(self.timezone)

    @staticmethod
    def _weekend_range(anchor: date) -> DateRange:
        saturday = anchor + timedelta(days=(5 - anchor.weekday()) % 7)
        return DateRange(start=saturday, end=saturday + timedelta(days=1))

    @staticmethod
    def _with_default_periods(date_range: DateRange) -> DateRange:
        return date_range.model_copy(update={"start_period": "morning", "end_period": "afternoon"})

    @staticmethod
    def _period_value(label: str) -> str:
        return {"上午": "morning", "晚上": "evening"}.get(label, "afternoon")

    @staticmethod
    def _period_label(value: str | None) -> str:
        return {"morning": "上午", "afternoon": "下午", "evening": "晚上"}.get(value or "", "")

    @staticmethod
    def _dates(date_range: DateRange | None) -> list[date]:
        if date_range is None:
            return []
        days = (date_range.end - date_range.start).days
        return [date_range.start + timedelta(days=offset) for offset in range(days + 1)]

    @staticmethod
    def _holiday_name(days: list[date]) -> str | None:
        fixed_holidays = {
            (1, 1): "元旦",
            (5, 1): "劳动节",
            (10, 1): "国庆节",
            (10, 2): "国庆节",
            (10, 3): "国庆节",
        }
        for day in days:
            if (day.month, day.day) in fixed_holidays:
                return fixed_holidays[(day.month, day.day)]
        return None
