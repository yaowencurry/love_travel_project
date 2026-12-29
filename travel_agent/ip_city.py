"""仅用本机 DB-IP Lite 推测访问者所在城市。没有远程兜底，不接收任意 IP 查询。"""
from __future__ import annotations

import ipaddress
import os
import re
from pathlib import Path

import maxminddb
from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

router = APIRouter()
DEFAULT_DATABASE = "/opt/love-travel/geoip/dbip-city-lite.mmdb"

# Lite 版不少城市仅提供英文名。只在国家代码匹配时本地化，不把同名海外城市映射到国内。
# 对同音城市优先看省份；不能确认的名称保留数据库原文，不用省会或相邻城市替代。
_CN = {
    "beijing": "北京", "shanghai": "上海", "tianjin": "天津", "chongqing": "重庆",
    "hangzhou": "杭州", "ningbo": "宁波", "wenzhou": "温州", "shaoxing": "绍兴",
    "jiaxing": "嘉兴", "huzhou": "湖州", "jinhua": "金华", "yiwu": "义乌",
    "nanjing": "南京", "wuxi": "无锡", "changzhou": "常州", "xuzhou": "徐州",
    "yangzhou": "扬州", "nantong": "南通", "kunshan": "昆山", "hefei": "合肥",
    "guangzhou": "广州", "shenzhen": "深圳", "zhuhai": "珠海", "dongguan": "东莞",
    "foshan": "佛山", "zhongshan": "中山", "huizhou": "惠州", "shantou": "汕头",
    "chengdu": "成都", "xian": "西安", "wuhan": "武汉", "changsha": "长沙",
    "zhengzhou": "郑州", "qingdao": "青岛", "jinan": "济南", "yantai": "烟台",
    "dalian": "大连", "shenyang": "沈阳", "changchun": "长春", "harbin": "哈尔滨",
    "shijiazhuang": "石家庄", "tangshan": "唐山", "taiyuan": "太原", "hohhot": "呼和浩特",
    "xiamen": "厦门", "quanzhou": "泉州", "nanchang": "南昌", "haikou": "海口",
    "sanya": "三亚", "nanning": "南宁", "guilin": "桂林", "guiyang": "贵阳",
    "kunming": "昆明", "lanzhou": "兰州", "yinchuan": "银川", "xining": "西宁",
    "urumqi": "乌鲁木齐", "lhasa": "拉萨", "hongkong": "香港", "macau": "澳门",
}
_REGIONAL = {
    ("jiangsu", "suzhou"): "苏州", ("anhui", "suzhou"): "宿州",
    ("jiangsu", "taizhou"): "泰州", ("zhejiang", "taizhou"): "台州",
    ("fujian", "fuzhou"): "福州", ("jiangxi", "fuzhou"): "抚州",
}
_OTHER = {("HK", "hongkong"): "香港", ("MO", "macau"): "澳门", ("TW", "taipei"): "台北",
          ("SG", "singapore"): "新加坡", ("JP", "tokyo"): "东京", ("KR", "seoul"): "首尔"}


class CityHint(BaseModel):
    # 空结果与命中沿用同一结构，绝不回传 IP、经纬度或数据库记录。
    city: str | None = None


def city_name(record: object) -> str | None:
    """仅返回可直接用作起点的短城市名。省级记录、空值和占位符都视作未命中。"""
    if not isinstance(record, dict):
        return None
    try:
        names = record["city"]["names"]
        name = names.get("zh-CN") or names.get("zh") or names["en"]
        code = record["country"]["iso_code"]
        region = (record.get("subdivisions") or [{}])[0].get("names", {}).get("en", "")
        if not all(isinstance(v, str) for v in (name, code, region)):
            return None
    except (KeyError, AttributeError, TypeError, IndexError):
        return None
    # 部分城市库用“街道 (区县)”作 city，直辖市的 subdivision 才是规划交通需要的城市。
    # 地级市名称若附带区县说明，只保留主名称；整项缺失时仍不从普通省份猜测城市。
    if code == "CN" and region.casefold() in {"beijing", "shanghai", "tianjin", "chongqing"}:
        return _CN[region.casefold()]
    if code in {"HK", "MO"}:
        return "香港" if code == "HK" else "澳门"
    name = re.sub(r"\s*[（(][^()（）]{1,100}[）)]$", "", name.strip()).strip()
    key = re.sub(r"['’\s-]", "", name.casefold())
    if key in {"", "unknown", "none", "anonymousproxy", "private", "reserved", "未确定", "未知"}:
        return None
    if code == "CN":
        name = _REGIONAL.get((region.casefold(), key), _CN.get(key, name))
    else:
        name = _OTHER.get((code, key), name)
    # 与 OriginHint 保持相同的字符范围，避免无效默认值阻止用户发起规划。
    return name if 2 <= len(name) <= 24 and all(c.isalpha() or c in "· -" for c in name) else None


def lookup_city(address: str, path: Path) -> str | None:
    """只查询公网单地址。按请求打开只读内存映射，原子更换月库后下一次查询即可生效。"""
    try:
        if "%" in address:
            return None
        ip = ipaddress.ip_address(address)
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            return None
        with maxminddb.open_database(str(path)) as reader:
            if reader.metadata().database_type != "DBIP-City-Lite":
                return None
            return city_name(reader.get(str(ip)))
    except (OSError, ValueError, maxminddb.InvalidDatabaseError):
        # 缺库、更新失败或输入无效均不能阻塞正常规划。不记录地址或原始异常。
        return None


@router.get("/api/map/ip-city")
def ip_city(request: Request, response: Response) -> CityHint:
    """生产只信任回环 Nginx 覆写的单值。忽略浏览器自行附带的转发链和查询参数。"""
    response.headers["Cache-Control"] = "private, no-store"
    peer = request.client.host if request.client else ""
    address = request.headers.get("x-travel-client-ip", "") if peer in ("127.0.0.1", "::1") else peer
    path = Path(os.environ.get("TRAVEL_IP_CITY_DB", DEFAULT_DATABASE))
    return CityHint(city=lookup_city(address, path))
