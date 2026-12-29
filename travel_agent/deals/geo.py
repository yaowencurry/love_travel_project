"""报价来源和替换排序共用的地表直线距离。调用前须确认两端坐标系相同。"""
from math import asin, cos, radians, sin, sqrt


def straight_km(lat: float, lng: float, other_lat: float, other_lng: float) -> float:
    """用半正矢公式计算球面距离，保留原精度做半径筛选，不推断步行或自驾时间。"""
    d = (sin(radians(other_lat - lat) / 2) ** 2
         + cos(radians(lat)) * cos(radians(other_lat)) * sin(radians(other_lng - lng) / 2) ** 2)
    return 12742 * asin(min(1, sqrt(d)))
