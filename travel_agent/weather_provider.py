"""Open-Meteo 只读适配器。只发送经纬度或经过校验的地名，不携带用户消息、密钥或会话。"""
from __future__ import annotations

import asyncio
import re
from collections import OrderedDict
from datetime import UTC, datetime
from math import isfinite
from time import monotonic
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, Field

from .deals.adapters import CENTERS
from .weather_policy import Hour

# 城市中心只用于预报网格。景区对应的天气点不能当作酒店或精确导航坐标。
POINTS = {**CENTERS, "安吉": (30.63, 119.68), "哈尔滨": (45.75, 126.65),
          "三亚": (18.25, 109.51), "广州": (23.13, 113.26), "香港": (22.32, 114.17),
          "东京": (35.68, 139.69), "黄山": (29.71, 118.34), "桂林": (25.27, 110.29),
          "丽江": (26.87, 100.23), "昆明": (25.04, 102.71), "大理": (25.61, 100.27),
          "长沙": (28.23, 112.94), "武汉": (30.59, 114.30), "西安": (34.26, 108.94),
          "新加坡": (1.29, 103.85), "首尔": (37.57, 126.98), "曼谷": (13.76, 100.50)}


class Location(BaseModel):
    name: str
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    feature_code: str = ""


class Places(BaseModel):
    results: list[Location] = Field(default_factory=list)


class Hourly(BaseModel):
    time: list[datetime]
    temperature_2m: list[float | None]
    precipitation_probability: list[int | None]
    precipitation: list[float | None]
    wind_speed_10m: list[float | None]
    weather_code: list[int | None]


class Forecast(BaseModel):
    timezone: str
    hourly: Hourly

    def hours(self) -> list[Hour]:
        """按相同下标读取当地时刻。列截断直接拒绝，不能把隔天的雨量拼到今天。"""
        data = self.hourly
        rows: list[Hour] = []
        for t, temp, chance, amount, wind, code in zip(
            data.time, data.temperature_2m, data.precipitation_probability,
            data.precipitation, data.wind_speed_10m, data.weather_code, strict=True,
        ):
            if temp is None or not isfinite(temp) or not -100 <= temp <= 70:
                continue
            if chance is not None and not 0 <= chance <= 100:
                raise ValueError("降水概率超出范围")
            rows.append(Hour(day=t.date(), hour=t.hour, temperature=temp, probability=chance,
                             amount=amount, wind=wind, code=code))
        return rows


class Observation(BaseModel):
    timezone: str
    fetched_at: datetime
    hours: list[Hour]


class OpenMeteo:
    """复用同城 20 分钟内的原始小时预报，不缓存任何出行偏好、日期选择或改排结论。"""
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        self.transport = transport
        self.cache: OrderedDict[str, tuple[float, Observation]] = OrderedDict()
        # 固定分桶，避免大量不同地名导致锁对象无限增长。
        self.locks = [asyncio.Lock() for _ in range(16)]

    @staticmethod
    async def _point(city: str, client: httpx.AsyncClient) -> tuple[float, float]:
        if city in POINTS:
            return POINTS[city]
        if not re.fullmatch(r"[一-龥]{2,8}|[a-zA-Z -]{2,32}", city):
            raise ValueError("请明确城市")
        result = await client.get("https://geocoding-api.open-meteo.com/v1/search",
                                  params={"name": city, "language": "zh", "count": 8})
        result.raise_for_status()
        matches = [p for p in Places.model_validate_json(result.content).results
                   if p.feature_code.startswith("PPL") and p.name.removesuffix("市").casefold() == city.casefold()]
        if len(matches) != 1:
            raise ValueError("城市不唯一")
        return matches[0].latitude, matches[0].longitude

    async def query(self, city: str) -> Observation:
        async with asyncio.timeout(6), self.locks[hash(city) % len(self.locks)]:
            cached = self.cache.get(city)
            if cached and monotonic() < cached[0]:
                self.cache.move_to_end(city)
                return cached[1]
            async with httpx.AsyncClient(timeout=4, transport=self.transport, trust_env=False) as client:
                lat, lon = await self._point(city, client)
                response = await client.get("https://api.open-meteo.com/v1/forecast", params={
                    "latitude": lat, "longitude": lon,
                    # 接口自动返回时间轴，不把 time 当成气象指标，也不依赖模型字段顺序。
                    "hourly": ",".join(key for key in Hourly.model_fields if key != "time"),
                    "timezone": "auto", "forecast_days": 16,
                })
                response.raise_for_status()
                raw = Forecast.model_validate_json(response.content)
                ZoneInfo(raw.timezone)
                data = Observation(timezone=raw.timezone, fetched_at=datetime.now(UTC), hours=raw.hours())
                if not data.hours:
                    raise ValueError("无小时预报")
                self.cache[city] = monotonic() + 1200, data
                if len(self.cache) > 128:
                    self.cache.popitem(last=False)
                return data
