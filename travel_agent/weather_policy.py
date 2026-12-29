"""把预报整理成可以逐日执行的活动建议。阈值用于旅行舒适度判断，不是官方预警。"""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel

from .travel_context import ForecastDay, ForecastWindow

PERIODS = (("上午", 8, 12), ("下午", 12, 18), ("晚上", 18, 22))


class Hour(BaseModel):
    """温度使用摄氏度，风速使用公里每小时，降水量为毫米。未知值保留为空。"""
    day: date
    hour: int
    temperature: float
    code: int | None
    probability: int | None
    amount: float | None
    wind: float | None


def _condition(code: int | None) -> str:
    """将 Open-Meteo WMO 现象码归类，未知现象不默认晴天。"""
    if code is None:
        return "天气现象待核实"
    if code >= 95:
        return "雷暴"
    if code in (56, 57, 66, 67):
        return "冻雨"
    if 71 <= code <= 77 or code in (85, 86):
        return "降雪"
    if 51 <= code <= 67 or 80 <= code <= 82:
        return "降雨"
    if code in (45, 48):
        return "有雾"
    return {0: "晴", 1: "大部晴朗", 2: "多云", 3: "阴"}.get(code, "天气现象待核实")


def _window(period: str, rows: list[Hour], threshold: int) -> ForecastWindow:
    """按时段内最不利的已知预报安排活动，缺少降水概率时仍能使用降水量、现象码。"""
    low, high = min(h.temperature for h in rows), max(h.temperature for h in rows)
    probability = max((h.probability for h in rows if h.probability is not None), default=None)
    wind = max((h.wind for h in rows if h.wind is not None), default=None)
    conditions = {_condition(h.code) for h in rows}
    severe = next((c for c in ("雷暴", "冻雨", "降雪", "降雨", "有雾") if c in conditions), None)
    risks = [severe] if severe else []
    if (probability is not None and probability > threshold) or any((h.amount or 0) >= 0.5 for h in rows):
        if severe not in ("降雨", "雷暴", "降雪", "冻雨"):
            risks.append("可能降水")
    if high >= 33:
        risks.append("高温")
    if low <= 0:
        risks.append("低温")
    if wind is not None and wind >= 35:
        risks.append("大风")
    return ForecastWindow(
        period=period, condition=severe or _condition(rows[len(rows)//2].code),
        low=round(low), high=round(high), rain_percent=probability,
        wind_kmh=round(wind) if wind is not None else None, risks=risks,
    )


def summarize(day: date, hours: list[Hour], threshold: int = 49) -> ForecastDay | None:
    """同一天内寻找适宜户外的白天时段，不把夜间或缺资料的时段列为首选。"""
    windows = []
    for label, start, end in PERIODS:
        rows = [h for h in hours if start <= h.hour < end]
        if rows:
            windows.append(_window(label, rows, threshold))
    if not windows:
        return None
    risky = [w.period + "、".join(w.risks) for w in windows if w.risks]
    better = [w for w in windows if w.period != "晚上" and not w.risks and w.rain_percent is not None]
    if risky:
        advice = "，".join(risky) + "，优先安排室内活动。"
        if better:
            best = min(better, key=lambda w: (w.rain_percent or 0, abs(w.high - 23)))
            advice += f"户外游览优先放在{best.period}。"
        else:
            advice += "缩短户外停留，保留可取消的备选。"
    else:
        advice = "按原路线安排，出发前复核天气。"
    return ForecastDay(day=day, windows=windows, advice=advice)
