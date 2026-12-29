"""只从公开、同名的门店或景点详情提取参考信息。搜索摘要只用来找链接，不作为报价。"""
from __future__ import annotations

import asyncio
from datetime import date, datetime
from zoneinfo import ZoneInfo
import json
import re
from urllib.parse import urlsplit, parse_qs

import httpx

from .deals.models import Point
from .dining_location import venue_aliases
from .exa import search_exa
from .trip_references import ReferenceItem, VisitReference
from .ticket_offers import locality, parse_ticket, plain, same_place, short_name, title


async def discover(query: str) -> list[str]:
    """只检索公开地名。不接收家庭人数、出生日期、入住时间、预算或任何私有从属信息。"""
    try:
        result = json.loads(await search_exa(query, 7))
        return list(dict.fromkeys(url for block in result["content"]
            for url in re.findall(r"(?m)^URL:\s*(https?://[^\s]+)", block.get("text", ""))))
    except (TimeoutError, httpx.HTTPError, ValueError, KeyError, TypeError):
        return []


async def read_public(url: str, *, mobile: bool=False) -> str:
    """调用方只用固定域名与校验后的编号组装 URL。拒绝跳转、登录页和超大响应。"""
    async with httpx.AsyncClient(timeout=6, trust_env=False) as client:
        try:
            async with client.stream("GET", url) as response:
                # 携程旧景点页迁移至同一编号的移动页，只重建这一条固定路径，不跟随任意重定向。
                if response.status_code in (301,302) and not mobile and url.startswith("https://gs.ctrip.com/html5/you/sight/"):
                    target=url.replace("gs.ctrip.com/html5","m.ctrip.com/webapp")
                    if response.headers.get("location","").split("?")[0]==target:
                        return await read_public(target+"?ext-shelfPage=ctrip_shelf_seo",mobile=True)
                if response.status_code != 200:
                    return ""
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > 2_000_000:
                        return ""
                return data.decode("utf-8")
        except (httpx.HTTPError, ValueError):
            return ""


def ticket_link(raw: str) -> str | None:
    """只接受去哪儿单一景点的数字编号，不复制搜索结果里的订单、渠道或跟踪参数。"""
    try:
        parts = urlsplit(raw)
    except ValueError:
        return None
    if parts.hostname not in {"touch.piao.qunar.com", "piao.qunar.com"}:
        return None
    match = re.fullmatch(r"/(?:touch|ticket)/detail_([0-9]{1,12})\.html", parts.path)
    value = match[1] if match else parse_qs(parts.query).get("id", [""])[0] if parts.path in ("/touch/detail.htm", "/ticket/detail.htm") else ""
    if re.fullmatch(r"[0-9]{1,12}", value):
        return f"https://touch.piao.qunar.com/touch/detail_{value}.html"
    return None


def ctrip_free(place: str, body: str, url: str, city: str) -> ReferenceItem | None:
    """只核主景点官方字段。游客评论提到免费、部分人群免票或免费预约都不能证明普票免费。"""
    data=re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>',body,re.S)
    if not data:
        return None
    try:
        poi=json.loads(data[1])["props"]["pageProps"]["initialState"]["baseData"]
        if (poi["isFree"] is not True or not url.endswith(f'/{poi["businessId"]}.html')
                or not same_place(place, poi["poiName"], city)
                or locality(city) != locality(poi["districtName"])):
            return None
        tags=poi["tagCollection"]["tagNameList"]
        if "免费开放" not in tags:
            return None
        note="需提前预约" if "需提前预约" in tags else "预约要求待核"
        # 只使用已经核对同名、同城、同编号的场馆主数据。坐标缺失或无效不影响独立的免费证据。
        point = None
        geo = poi.get("ggCoordinate")
        if isinstance(geo, dict) and geo.get("coordinateType") == "GCJ02":
            try:
                point = Point(lat=geo.get("latitude"), lng=geo.get("longitude"), system="GCJ02")
            except ValueError:
                pass
        return ReferenceItem(name=place, detail=f"常规参观免费，{note}。假期开放和特展另核。",
                             source="携程景点", url=url, point=point)
    except (KeyError,ValueError,TypeError,AttributeError):
        return None


def sight_link(raw: str) -> str | None:
    """只回读携程指定景点路径。去掉营销参数，移动端链接还原为统一的公开入口。"""
    match = re.fullmatch(
        r"https://(?:gs\.ctrip\.com/html5|m\.ctrip\.com/webapp)/you/sight/([a-zA-Z0-9]+/[0-9]{1,14}\.html)(?:[?#].*)?", raw)
    return "https://gs.ctrip.com/html5/you/sight/" + match[1] if match else None


async def ticket(day: int, city: str, place: str, adults: int | None, *,
                 visit_date: date | None = None, retry: bool = False) -> VisitReference:
    """优先搜售票站或场馆主数据。无结果时换城市写法和检索词，不重复发送完全相同的请求。"""
    item = VisitReference(day=day, place=place)
    museum = bool(re.search("博物|美术馆|纪念馆|科技馆", place))
    short = short_name(place, city)
    aliases = await venue_aliases(city, place) if retry else ()
    if retry:
        # 场馆名可能由「城市 + 博物馆」构成。去掉城市后再搜索会混入其他馆，无法给餐后路线定位。
        if museum:
            queries = [f"site:gs.ctrip.com {place} {city} 攻略 地址 预约",
                       f"site:gs.ctrip.com {place} 门票 免费",
                       f"site:touch.piao.qunar.com {place} {locality(city)} 门票"]
        else:
            queries = [f"{place} {locality(city)} 成人门票 票价 门票预订",
                       f"site:gs.ctrip.com {short} {city} 景点 门票"]
            if aliases:
                queries.insert(0, f"site:touch.piao.qunar.com {aliases[0]} {locality(city)} 门票")
    elif museum:
        queries = [f"site:gs.ctrip.com {place} {city if city not in place else ''} 门票 免费"]
    else:
        queries = [f"site:touch.piao.qunar.com {short} {locality(city)} 门票"]
    groups = await asyncio.gather(*(discover(query) for query in queries))
    # 多个来源交错读，避免第一组中的无关页面挤掉其他渠道的主景点条目。
    from itertools import zip_longest
    urls = list(dict.fromkeys(url for group in zip_longest(*groups) for raw in group
                             if raw and (url := ticket_link(raw) or sight_link(raw))))
    today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
    # 分批读，坏链接、重定向或不匹配的景点不能遮挡后面的真实票种。
    for start in range(0, min(6, len(urls)), 3):
        batch = urls[start:start + 3]
        pages = await asyncio.gather(*(read_public(url) for url in batch))
        for url, body in zip(batch, pages):
            for matched in (place, *aliases):
                if url.startswith("https://touch.piao.qunar.com/"):
                    item.offer = parse_ticket(matched, body, url, adults, city=city, visit_date=visit_date, today=today)
                else:
                    item.offer = ctrip_free(matched, body, url, city)
                if item.offer:
                    return item
    return item


def album_url(raw: str) -> str | None:
    """点评城市列表不完整时，只用搜索结果里的公开门店编号定位点评页面。"""
    match = re.fullmatch(r"https?://(?:www|m)\.dianping\.com/shop/([A-Za-z0-9_-]{1,80})(?:[/?].*)?",raw)
    return f"https://www.dianping.com/shop/{match[1]}/photos/album" if match else None


def parse_restaurant(city: str, body: str, url: str) -> ReferenceItem | None:
    """同页核实餐饮分类、城市、完整店名、地址、人均，绝不拿其他店或摘要补空字段。"""
    city = city.removesuffix("县").removesuffix("市")
    match = re.fullmatch(r"(.{2,72})-相册-"+re.escape(city)+r"[市县区]?美食-大众点评网",title(body))
    address = re.search(r'<p class="address">.*?<a [^>]*?href="/shop/([\w-]+)/map"[^>]*>([^<>]+)</a>',body,re.S)
    price = re.search(r'<span class="price">\s*人均[:：]\s*<strong>¥([1-9]\d{0,3})</strong>',body)
    if not match or not address or not price or f"/shop/{address[1]}/" not in url:
        return None
    name, street = match[1], plain(address[2])
    if not 3<=len(street)<=125 or re.search(r"歇业|停业|已关闭|搬迁|酒吧|夜店|网吧",name+street):
        return None
    return ReferenceItem(name=name,detail=f"{street} · 人均参考 ¥{price[1]}，不等于全家餐费。",
                         source="大众点评",url=url,per_person=int(price[1]))


async def restaurants(city: str, avoid: tuple[str, ...], places: tuple[str, ...] = (), *,
                      nearby_names: tuple[str, ...] = ()) -> list[ReferenceItem]:
    """同城、不同餐型和景点并行找店。仅使用公开地名，住宿位置和人数不进入检索词。"""
    from itertools import zip_longest

    terms = [f"{city}美食 土菜馆 饭店 人均 地址", f"{city} 市中心 家常菜 餐厅 地址 饭店",
             f"{city} 面馆 小吃 人均", *(f"{city} {place} 附近 餐厅 美食" for place in places[:3])]
    # 周边点名检索和原有市区候选交错。仍要求同城、同编号、同店人均和地图门牌全部核对。
    terms = [*(f"{city} {name}" for name in nearby_names), *terms]
    # 从每类检索轮流取门店，避免头一个大商圈吃掉全部名额。
    # 限制同时检索的任务数，给并行门票查询留空间。首轮门店数量不足时继续使用其余已发现链接。
    groups = []
    for start in range(0, len(terms), 3):
        groups.extend(await asyncio.gather(*(discover("site:dianping.com/shop/ " + term)
                                             for term in terms[start:start + 3])))
    seeds = dict.fromkeys(url for group in zip_longest(*groups) for raw in group
                          if raw and (url := album_url(raw)))
    choices: list[ReferenceItem] = []
    nearby: dict[str, None] = {}
    seen: set[str] = set()

    async def collect(urls: list[str]) -> None:
        # 最多四个并发，逐批保留成功项。附近商户链接也必须回读自身详情，不能沿用主店的价格。
        for start in range(0, len(urls), 4):
            batch = urls[start:start + 4]
            pages = await asyncio.gather(*(read_public(url) for url in batch))
            for page, url in zip(pages, batch):
                try:
                    item = parse_restaurant(city, page, url)
                except ValueError:
                    continue
                if not item or item.name in seen or any(n in item.name for n in avoid):
                    continue
                seen.add(item.name)
                choices.append(item)
                section = page.partition('<dl class="shop-nearby">')[2].partition('</dl>')[0]
                for link in re.findall(r'href="(/shop/[a-zA-Z0-9_-]{1,80})"', section):
                    if other := album_url("https://www.dianping.com" + link):
                        nearby[other] = None

    try:
        async with asyncio.timeout(18):
            size = 24 if nearby_names else 18
            initial = list(seeds)[:size]
            await collect(initial)
            # 站内推荐可能与首批未访问的搜索结果重复。按真正访问过的链接去重，避免漏掉后续候选。
            extras = dict.fromkeys([*nearby, *list(seeds)[size:]])
            await collect([url for url in extras if url not in initial][:14])
    except TimeoutError:
        # 部分商户站点响应很慢时仍允许后续位置核验。
        pass
    return choices
