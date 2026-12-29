"""地图接口和归档共用的坐标、路线与充电站结构。"""
from typing import Literal
from pydantic import BaseModel, Field


class Place(BaseModel):
    # 旧方案和直接输入的坐标统一按 WGS84 解析。
    crs: Literal["WGS84", "GCJ02"] = "WGS84"
    poi_id: str = ""
    name: str = Field(min_length=1, max_length=240)
    lon: float = Field(ge=-180, le=180)
    lat: float = Field(ge=-90, le=90)


class DriveRequest(BaseModel):
    start: Place
    end: Place


class DriveLeg(BaseModel):
    provider: Literal["osrm", "amap"] = "osrm"
    start: Place
    end: Place
    km: float
    minutes: int
    # 单程路桥费为地图估价，缺价与地图明确返回零元必须分别展示。
    tolls_cny: float | None = None


class ChargingStop(BaseModel):
    """保留直达和经停的实际路网结果，页面和导出使用同一差值。"""
    direct: DriveLeg
    arrival: DriveLeg
    onward: DriveLeg

    @property
    def extra_km(self) -> float:
        return round(self.arrival.km + self.onward.km - self.direct.km, 1)

    @property
    def extra_minutes(self) -> int:
        return self.arrival.minutes + self.onward.minutes - self.direct.minutes
