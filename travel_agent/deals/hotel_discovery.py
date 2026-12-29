"""用公开酒店名检索 Trip.com 详情页。搜索结果只供发现，不能直接作门店或价格证据。"""
from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from time import monotonic
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field

from ..exa import search_exa
from .geo import straight_km
from .hotel_rates import HotelRate, Label

# 外部 URL 仅提取公开门店路径。拒绝任意协议、端口、用户信息、编码斜线或路径跳转。
SLUG = r"[a-z0-9-]{1,85}-hotel-detail-[1-9][0-9]{1,12}/[a-z0-9-]{1,185}"
_HOTEL = re.compile(rf"/hotels/({SLUG})/")
_CITY = re.compile(r"/hotels/([a-z0-9-]{1,85})-hotels-list-([1-9][0-9]{0,10})/")
_BASE = "https://www.trip.com/hotels/"
# 缓存只存公开索引路径，不存网页、用户信息或日期价格。不同城市的目录独立失效。
_cache: dict[str, tuple[float, tuple[str, ...]]] = {}


class ReviewLink(BaseModel, frozen=True):
    """浏览器用标准化路径重建固定源链接，不接收网页返回的完整 URL。"""
    name: Label
    slug: str = Field(pattern=rf"^{SLUG}$")


def key(text: str) -> str:
    """只忽略空格、标点和大小写。不能仅按品牌名跨店合并。"""
    return "".join(c for c in text.casefold() if c.isalnum())


def public_slug(url: str) -> str | None:
    """查询参数、搜索跟踪标识和评论子页一律丢弃。"""
    parts = urlsplit(url)
    if parts.scheme == "https" and re.fullmatch(r"(?:www|[a-z]{2})\.trip\.com", parts.netloc):
        if match := _HOTEL.match(parts.path):
            return match[1]
    return None


def hotel_id(slug: str) -> str:
    return slug.split("/", 1)[0].rsplit("-hotel-detail-", 1)[1]


@dataclass(frozen=True)
class Property:
    """由本轮已核实的供应商数据构造。第三方搜索只收到酒店名称与供应商公开城市。"""
    name: str
    city: str
    latitude: float
    longitude: float
    number: str
    ctrip_id: str

    def matches(self, slug: str, title: str, street: str, location: tuple[float, float] | None) -> bool:
        """详情页必须同名且地址或位置吻合。坐标系可能不同，允许小范围偏移，拒绝跨区串店。"""
        names = {key(title), *(key(n) for n in re.findall(r"\(([^()]*)\)", title))}
        # 酒店展示名可能另带区域说明或英文分店后缀。只去掉完全相同的城市前缀，
        # 同时要求短距离和公开页门店路径吻合，不能仅凭酒店集团名称采用评价。
        same_name = key(self.name) in names
        if self.ctrip_id:
            # 已有地图、编号、门牌、别名四重证据时信任门店编号，避免供应商坐标偏移。
            return hotel_id(slug) == self.ctrip_id and same_name
        if not location:
            return False
        distance = straight_km(self.latitude, self.longitude, *location)
        public_name = key(slug.split("/")[1])
        if (distance <= 0.12 and len(public_name) >= 8
                and public_name == key(self.name).removeprefix(key(self.city))
                and public_name in key(title)):
            same_name = True
        if distance <= 0.12 and public_name == key(self.name) and public_name in key(title):
            same_name = True
        number = re.search(r"([0-9]+)號", street)
        if self.number and number and self.number != number[1]:
            return False
        if same_name:
            return distance <= 0.85
        # 曾更名的门店须同时满足门牌一致、位置相邻以及两个名称中都有的品牌词。
        words = {w for w in re.findall("[a-z0-9]{4,}", self.name.lower())
                 if w not in {"hotel", "resort", "park", "inns", "grand", "international", key(self.city)}}
        return bool(distance <= 0.12 and number and self.number == number[1]
                    and any(w in key(title) for w in words))


def property_for(row: HotelRate) -> Property:
    """每家合格房源自动生成候选，地图关联不是获得评价的前提。"""
    return Property(row.name, row.city, row.latitude, row.longitude, row.street_number,
                    (row.place.ctrip_id or "") if row.place else "")


async def document(url: str) -> str:
    """仅上层固定域名的目录和详情使用此函数。重定向不自动跟随，避免转到广告或登录页。"""
    async with httpx.AsyncClient(trust_env=False, timeout=7) as client:
        async with client.stream("GET", url) as response:
            response.raise_for_status()
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body.extend(chunk)
                if len(body) > 1_500_000:
                    raise ValueError("页面超出读取范围")
            return body.decode("utf-8")


async def _index(path: str) -> tuple[str, ...]:
    """城市索引和门店列表都从公开目录读取，不在代码里登记酒店路径。"""
    if path in _cache and _cache[path][0] > monotonic():
        return _cache[path][1]
    try:
        page = await document(_BASE + path)
    except (httpx.HTTPError, TimeoutError, ValueError):
        return ()
    if path.endswith("/"):
        links = tuple(dict.fromkeys(_HOTEL.findall(page)))
    else:
        links = tuple(dict.fromkeys(f"{city}-hotels-list-{num}/" for city, num in _CITY.findall(page)))
    if len(_cache) >= 100:
        _cache.pop(next(iter(_cache)))
    _cache[path] = (monotonic() + (3600 if links else 60), links[:500])
    return links


async def directory(city: str) -> tuple[str, ...]:
    """供应商城市名与全球或中国目录精确匹配。目录缺失不等于酒店不存在。"""
    if not city or not re.fullmatch(r"[a-zA-Z .-]{2,60}", city):
        return ()
    entries = await asyncio.gather(_index(""), _index("country/china.html"))
    paths = {path for items in entries for path in items if key(path.split("-hotels-list-")[0]) == key(city)}
    return await _index(paths.pop()) if len(paths) == 1 else ()


def indexed(name: str, links: tuple[str, ...]) -> bool:
    """目录同名只是优先核价的线索，不是门店验证结论。"""
    label = key(name)
    return any(key(slug.split("/")[1]) == label for slug in links)


async def discover(target: Property) -> tuple[str, ...]:
    """上游只传公开酒店名。忽略网页摘要和文字中嵌套的链接，不把搜索结果当作证据。"""
    try:
        data = json.loads(await search_exa(f"site:trip.com/hotels/ {target.name} {target.city} hotel reviews", 5))
        links = []
        for item in data["content"]:
            for url in re.findall(r"^URL: (https://[^\s]+)", item["text"], re.M):
                slug = public_slug(url)
                if slug and (not target.ctrip_id or hotel_id(slug) == target.ctrip_id):
                    links.append(slug)
        return tuple(dict.fromkeys(links))
    except (httpx.HTTPError, TimeoutError, ValueError, KeyError, TypeError):
        return ()


def candidates(target: Property, links: tuple[str, ...]) -> list[str]:
    """先按酒店路径召回，详情还要独立验店。路径只用于排序，不能凭相似度直接采用评价。"""
    def weight(slug: str) -> int:
        if target.ctrip_id:
            return 1000 if hotel_id(slug) == target.ctrip_id else 0
        title, name = key(slug.split("/")[1]), key(target.name)
        if title == name:
            return 500
        if min(len(title), len(name)) >= 7 and (title in name or name in title):
            return min(len(title), len(name))
        return 0
    return sorted((s for s in links if weight(s)), key=weight, reverse=True)[:2]
