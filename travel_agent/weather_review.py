"""复核具体日程。只纠正有时段预报依据、且未给替代的明显户外冲突。"""
from __future__ import annotations

import re

from .agent_models import ModelDecision
from .review_questions import ReviewIssue, outdoor_issue
from .travel_context import WeatherContext

_OUTDOOR = re.compile(r"爬山|登山|露营|漂流|徒步|露天|骑行|划船|坐船|游船|沙滩|漫步|户外|湖边散步|海边散步")
_ADAPTED = re.compile(r"改为|改去|改到|替代|备选|雨备|备用|取消|暂停|不建议|避开|室内|缩短|推迟|不安排")
_FIELDS = {"上午":"morning", "下午":"afternoon", "晚上":"evening"}


def weather_issues(weather: WeatherContext, decision: ModelDecision) -> list[ReviewIssue]:
    """按实际日期映射第几天。无预报的日期不能按列表位置顺移到相邻天。"""
    if weather.source != "open_meteo" or not weather.date_range:
        return []
    itinerary = {d.day: d for d in decision.itinerary}
    issues = []
    for daily in weather.days:
        index = (daily.day - weather.date_range.start).days + 1
        plan = itinerary.get(index)
        if not plan:
            continue
        for window in daily.windows:
            if not window.risks or window.period not in _FIELDS:
                continue
            activity = getattr(plan, _FIELDS[window.period]) or ""
            if _OUTDOOR.search(activity) and not _ADAPTED.search(activity):
                # 复核时保留日期、风险和实际活动，避免从给模型的指令中反推用户问题。
                issues.append(outdoor_issue(f"第{index}天{window.period}", window.risks, activity.strip()))
    return issues
