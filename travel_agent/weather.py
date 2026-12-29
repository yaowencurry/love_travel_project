"""规划与预览共用的天气策略。只有目的地、日期和查询许可均明确时才调用外部服务。"""
from __future__ import annotations

import asyncio
import re
from datetime import timedelta
from zoneinfo import ZoneInfo

import httpx

from .travel_context import TravelEnvironmentContext, WeatherContext
from .weather_policy import summarize
from .turn_intent import TurnIntent
from .weather_provider import Observation, OpenMeteo
from .weather_route import CITIES as _CITIES, KNOWN as _KNOWN, daily_route

_TARGET = re.compile(r"(?:目的地(?:改为|是|为|[:：])?|改去|前往|去|到|飞往|游览|在)\s*(" + _CITIES + r")")
_CITY_NAME = re.compile(r"(?:目的地[:：是为]?|改去|前往|去|飞往)\s*([一-龥]{2,6}?)(?:市|县)?(?=旅游|出游|游玩|玩|旅行|待|住|[，。；,、\d\s]|$)")
# 单独禁止攻略或查价时仍可查天气。明确限制只使用用户资料时，不向外部服务发送城市。
_FORBID = re.compile(
    r"(?:不需要|无需|不用|禁止|不要|不允许|别|不)(?:再|帮我|去)?(?:联网|上网|查(?:询)?(?:当地|实时|最新)?(?:天气|预报|气象))"
    r"|(?:只|仅)(?:使用|用|参考|根据|依据)(?:我|离线|原文|已提供|现有资料|提供的资料)"
    r"|(?:只|仅)查小红书|只读分享链接"
)
_ALLOW = re.compile(r"(?:允许|可以|请|重新开启|恢复)(?:联网|上网|查询天气|查天气)")
_LIMIT = re.compile(r"超过\s*(\d{1,3})\s*[%％]\s*改室内")


def permitted(history: list[str]) -> bool:
    """只取用户的明确授权变更。禁用天气后普通确认不会重新联网。"""
    allowed = True
    for message in history:
        for clause in re.split(r"[，。；,;\n]", message):
            if _FORBID.search(clause):
                allowed = False
            elif _ALLOW.search(clause):
                allowed = True
    return allowed


def destination(history: list[str], resolved: str) -> str:
    """优先本轮明确改去的城市，其次取已解析目的地。绝不把整句、酒店地址或出发城市传给地理编码。"""
    for text in reversed(history):
        if re.search("重新规划新行程|忘掉(?:上次|之前|原来)的行程", text):
            return ""
        # 不能把“出发城市：杭州”或“从上海出发”当作本次目的地。
        text = re.sub(r"(?:出发城市|出发地|起点)[:：]\s*[一-龥]{2,8}", "", text)
        targets = _TARGET.findall(text)
        if targets:
            return targets[-1] if len(set(targets)) == 1 else ""
        if "乐园" in text and re.search("hello ?kitty|凯蒂",text,re.I):
            return "安吉"
        if match := _CITY_NAME.search(text):
            place = match[1].removesuffix("市")
            if place not in {"哪里", "那里", "室内", "室外", "户外", "博物馆", "公园", "景区", "酒店"}:
                return place
        if re.search("改去|目的地改", text):
            return ""
        if resolved and resolved != "目的地":
            # 已确认的城市优先于旧消息，但用户直接说“改成三亚”应当即时更新。
            change = re.search(r"(?:改成|换成|改为)\s*(" + _CITIES + ")",text)
            if change:
                return change[1]
            break
        hits = set(_KNOWN.findall(text))
        if len(hits) == 1:
            city = hits.pop()
            if not re.search(re.escape(city) + r"(?:市)?(?:出发|起飞)", text) and "从"+city not in text:
                return city
    if resolved == "目的地":
        return ""
    hits = _KNOWN.findall(resolved)
    if hits:
        return hits[-1]
    return resolved.removesuffix("市") if re.fullmatch(r"[一-龥]{2,7}|[a-zA-Z -]{2,32}", resolved) else ""


async def _query_cities(provider: OpenMeteo, cities: list[str]) -> dict[str, Observation]:
    """同城复用小时数据。限制单请求并发和等待时间，部分城市超时仍返回其他城市。"""
    semaphore = asyncio.Semaphore(4)
    observations: dict[str, Observation] = {}

    async def fetch(city: str) -> None:
        try:
            async with semaphore:
                observations[city] = await provider.query(city)
        except (httpx.HTTPError, TimeoutError, ValueError, KeyError):
            return

    try:
        async with asyncio.timeout(10):
            await asyncio.gather(*(fetch(city) for city in dict.fromkeys(cities) if city))
    except TimeoutError:
        pass
    return observations


async def resolve_weather(env: TravelEnvironmentContext, history: list[str], provider: OpenMeteo | None,
                          *, titles: dict[int, str] | None = None,
                          fixed_route: list[str] | None = None, intent: TurnIntent | None = None) -> WeatherContext:
    """逐日按目的地当地时间取值。复查使用已归档的绝对日期，禁止重新解释旧对话里的“明天”。"""
    base = env.weather_context
    dates = env.temporal_context.weather_dates
    if not provider or not dates:
        return base
    count = (dates.end - dates.start).days + 1
    if not 1 <= count <= 30:
        return base
    if intent:
        # 城市和雨备阈值由同一份当前需求给出，不再从用户消息或草案标题提取。
        f = intent.facts
        place = intent.forecast_city or f.city or f.destination or ""
        route = fixed_route or (f.route if not intent.forecast_city and f.route else [place] * count)
    else:
        route = fixed_route or daily_route(history, dates.start, count, destination(history, base.destination), titles)
    if len(route) != count:
        return base
    city = " → ".join(c for i, c in enumerate(route) if c and (not i or c != route[i-1]))

    def missing(reason: str) -> WeatherContext:
        return base.model_copy(update={"destination": city or "目的地", "route": route, "summary": reason})

    if not (intent.access.weather if intent else permitted(history)):
        return missing("按你的要求未联网查询天气。")
    if not city:
        return missing("请明确每天的目的地，例如第一天杭州、第二天苏州。")
    now = env.temporal_context.current_time
    if dates.start > now.date() + timedelta(days=16) or dates.end < now.date() - timedelta(days=1):
        return missing("行程不在近期预报范围内，请临近出发时再查。")
    calendar = [dates.start + timedelta(days=i) for i in range(count)]
    observations = await _query_cities(provider, [c for d, c in zip(calendar, route) if -1 <= (d-now.date()).days <= 16])
    if not observations:
        return missing("暂时查不到当地预报，请核对城市或稍后重试。")
    limits = ([intent.facts.rain_limit] if intent.facts.rain_limit is not None else []) if intent else [int(n) for m in history for n in _LIMIT.findall(m) if int(n) <= 100]
    days, missing_dates = [], []
    for day, place in zip(calendar, route):
        observation = observations.get(place)
        if not observation:
            missing_dates.append(day)
            continue
        local = now.astimezone(ZoneInfo(observation.timezone))
        hours = [h for h in observation.hours if h.day == day and
                 (day > local.date() or (day == local.date() and h.hour >= local.hour))]
        if day == dates.start and dates.start_period in {"afternoon", "evening"}:
            hours = [h for h in hours if h.hour >= (18 if dates.start_period == "evening" else 12)]
        if day == dates.end and dates.end_period == "morning":
            hours = [h for h in hours if h.hour < 12]
        result = summarize(day, hours, limits[-1] if limits else 49)
        if result:
            days.append(result.model_copy(update={"city": place, "timezone": observation.timezone,
                                                  "fetched_at": observation.fetched_at}))
        else:
            missing_dates.append(day)
    if not days:
        return missing("所选时段无可用预报，请临近出发时再查。")
    windows = [w for d in days for w in d.windows]
    rainy = any(set(w.risks) & {"降雨", "可能降水", "雷暴", "冻雨", "降雪"} for w in windows)
    low, high = min(w.low for w in windows), max(w.high for w in windows)
    summary = f"{city} · 天气预报覆盖 {len(days)} 天，游玩时段 {low}～{high}℃。"
    if missing_dates:
        summary += f"另有 {len(missing_dates)} 天无预报。"
    focus = next((d for d in days if any(w.risks for w in d.windows)), days[0])
    return WeatherContext(
        destination=city, route=route, date_range=dates, source="open_meteo", days=days, missing_dates=missing_dates,
        fetched_at=min(o.fetched_at for o in observations.values()),
        timezone=days[0].timezone if len({d.timezone for d in days}) == 1 else None, summary=summary,
        temperature_low_c=low, temperature_high_c=high, rain_risk="high" if rainy else
        ("low" if all(w.rain_percent is not None for w in windows) else "unknown"),
        comfort_level="variable" if any(w.risks for w in windows) else "mild",
        family_advice=f"{focus.day:%m月%d日} {focus.city} {focus.advice}",
    )


# 一份城市预报可被预览、正式会话与出发前复查复用。
weather_tool = OpenMeteo()
