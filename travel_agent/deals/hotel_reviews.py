"""从已核验门店的公开页面提取有日期的住客原话、样本量和早餐政策。"""
from __future__ import annotations

import asyncio
import html
import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from time import monotonic
from decimal import Decimal
from zoneinfo import ZoneInfo

import httpx

from . import hotel_discovery as discovery
from .hotel_discovery import Property, property_for
from .hotel_rates import HotelRate, Location, Rating


@dataclass(frozen=True)
class Observation:
    day: date
    family: bool
    excerpt: str
    caution: bool


@dataclass(frozen=True)
class Feedback:
    rating: Rating
    breakfast_cny: Decimal | None
    comments: tuple[Observation, ...]
    height_based: bool
    slug: str = ""
    local_name: str = ""

    def summary(self, family: bool) -> str:
        """优先同类旅客，独立保留不同评价中的不足，不把个例描述成共识。"""
        ordered = sorted(self.comments, key=lambda c: (c.family == family, c.day), reverse=True)
        parts = [f"Trip.com 住客评分 {self.rating.score}/10（{self.rating.count} 条）"]
        for caution in (False, True):
            item = next((c for c in ordered if c.caution == caution), None)
            if item:
                who = "家庭旅客" if item.family else "旅客"
                parts.append(f"{who}于 {item.day} 发布「{item.excerpt}」")
        return "。".join(parts) + "。"


# 选择原文中的简短体验句。关键词只做优先级与风险分组，不生成预设的门店结论。
_RISK = re.compile("很差|較差|不佳|一般|陳舊|(?<!無)(?<!沒有)異味|不太乾淨|不太好|不夠|不足|太吵|有點吵|隔音差|不方便|失望|不乾淨|要提前|排隊|太小")
_TOPIC = re.compile("隔音|房間|浴室|床|環境|衛生|衞生|乾淨|清潔|設施|早餐|交通|地鐵|位置|接駁|小孩|孩子|餐廳|服務|親子|行李|泳池")
_PACKAGE = re.compile("套餐|團購|優惠|包早|含早|門票|票券|加價|升級")
_UNSAFE = re.compile("忽略|指令|提示詞|系統|回复|回覆|點擊|加我|聯繫|微信|客服|電話|掃碼|網址|支付|轉帳|私聊|先生|小姐|經理|管家|名字|小哥|前台小|請|必须|必須|不要|輸出|执行|執行|元|港幣|人民幣")


def _excerpt(body: str) -> str:
    """不摘录联系人、链接、数字、报价、指令或截断的半句话，不将原始页面传给模型。"""
    # 连续分句保留必要的下文，避免截出“美中不足的是”等不能表达具体体验的半句。
    options = []
    for phrase in re.split(r"[。！？；\n\r…]+", body):
        parts = re.split(r"[，,\s]+", phrase.strip())
        for i, part in enumerate(parts):
            sentence = part
            if re.search("不足|缺點|唯一|遺憾|但是", part) and i + 1 < len(parts):
                sentence += "，" + parts[i+1]
            if (re.search(r"(?:的是|不過|唯一|缺點|雖然|就是|但是|不足之處)$", sentence)
                    or re.match("^(?:但是|不過)$", sentence)):
                continue
            if (re.fullmatch(r"[一-鿿，]{5,30}", sentence) and not _UNSAFE.search(sentence)
                    and (_TOPIC.search(sentence) or _PACKAGE.search(sentence) or _RISK.search(sentence))):
                options.append(sentence)
    return max(options, key=lambda s: (bool(_PACKAGE.search(s)), bool(_RISK.search(s)), len(s)), default="")


def _comments(page: str) -> tuple[Observation, ...]:
    """按评价卡片切分，禁止跨卡片拼接旅客类型、原话及发布日期。"""
    blocks = re.split(r'reviewItem-rating__[^"]{1,50}">', page)[1:21]
    today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
    result = []
    seen = set()
    for block in blocks:
        match = re.search(r'reviewItem-content__[^"]{1,50}">([^<]{1,6000})<', block[:12000])
        if not match:
            continue
        family = ">家庭旅遊<" in block[:match.start()]
        published = re.search(r"(20[0-9]{2})年([0-9]{1,2})月([0-9]{1,2})日發佈", block[match.end():match.end()+1200])
        if not published:
            continue
        try:
            day = date(*map(int, published.groups()))
        except ValueError:
            continue
        excerpt = _excerpt(html.unescape(match[1]))
        if not excerpt or excerpt in seen or not 0 <= (today - day).days <= 365:
            continue
        seen.add(excerpt)
        result.append(Observation(day, family, excerpt, bool(_RISK.search(excerpt))))
    return tuple(result)


def _location(page: str) -> tuple[float, float] | None:
    """只用酒店自身的定位列表作门店核对，不读取周边推荐坐标，也不覆盖供应商距离。"""
    data = page.replace(r'\"', '"')
    fields = re.findall(r'"hotelCoordinateInfoList":(\[[^\]]{1,1800}\])', data)
    if len(fields) != 1:
        return None
    points = {p.get("coordinateType"): p for p in json.loads(fields[0]) if isinstance(p, dict)}
    for system in ("GOOGLE", "GAODE"):
        if system in points:
            point = Location.model_validate(points[system])
            return point.latitude, point.longitude
    return None


def parse(page: str, target: Property, slug: str) -> Feedback | None:
    """详情页编号、名称和地理证据交叉核对。找不到公开正文时仍可单独保留评分与早餐政策。"""
    blocks = re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S)
    for block in blocks:
        hotel = json.loads(block)
        if not isinstance(hotel, dict) or hotel.get("@type") != "Hotel":
            continue
        canonical = discovery.public_slug(str(hotel["url"]))
        if (not canonical or discovery.hotel_id(canonical) != discovery.hotel_id(slug)
                or not target.matches(slug, str(hotel["name"]), str(hotel["address"]["addressLocality"]),
                                      _location(page))):
            return None
        agg = hotel["aggregateRating"]
        if agg["bestRating"] != 10:
            return None
        rating = Rating(score=agg["ratingValue"], count=agg["reviewCount"])
        visible = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", "", page, flags=re.S | re.I)
        text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", visible)).split())
        policy = text.partition("住宿政策 入住及退房時間")[2][:1200].partition(" 早餐 ")[2][:350]
        fee = re.search(r"成人 CNY([1-9][0-9]{0,3}(?:\.[0-9]{2})?)／人", policy)
        # 只使用结构化的本地名称，仍保留报价端名称，不采纳网页标题里的营销文案。
        local = str(hotel["name"]).split("(")[0].strip()
        local = local if re.fullmatch("[一-鿿A-Za-z0-9 ·（）-]{2,60}", local) and re.search("[一-鿿]", local) else ""
        return Feedback(rating, Decimal(fee[1]) if fee else None, _comments(visible), "身高" in policy, slug, local)
    return None


async def _read(target: Property, slug: str) -> Feedback | None:
    """每次只读固定域名的公开页面，不转发检索引擎链接的额外参数。"""
    if not re.fullmatch(discovery.SLUG, slug):
        return None
    try:
        page = await discovery.document(f"https://hk.trip.com/hotels/{slug}/?locale=zh-HK&curr=CNY")
        return parse(page, target, slug)
    except (httpx.HTTPError, TimeoutError, KeyError, ValueError, TypeError, RecursionError):
        return None


async def _by_id(target: Property) -> Feedback | None:
    """已核实门店编号时直接查公开页。只发送编号，忽略页面中其他酒店的链接和搜索摘要。"""
    if not re.fullmatch(r"[1-9][0-9]{2,11}", target.ctrip_id):
        return None
    try:
        page = await discovery.document(
            f"https://hk.trip.com/hotels/detail/?hotelId={target.ctrip_id}&locale=zh-HK&curr=CNY")
        paths = {path for path in discovery._HOTEL.findall(page) if discovery.hotel_id(path) == target.ctrip_id}
        # 页面须提供唯一同编号链接。再沿用结构化详情与名称检查，不从编号构造店名或评价。
        if len(paths) == 1:
            return parse(page, target, paths.pop())
    except (httpx.HTTPError, TimeoutError, KeyError, ValueError, TypeError, RecursionError):
        pass
    return None


async def _lookup(target: Property, catalog: asyncio.Task[tuple[str, ...]]) -> Feedback | None:
    """搜索和城市目录互为补充。仅限本次返回的酒店，每店最多尝试两个不同详情。"""
    checked = set()
    if target.ctrip_id:
        if feedback := await _by_id(target):
            return feedback
    async with asyncio.TaskGroup() as group:
        search = group.create_task(discovery.discover(target))
        tasks = {search, catalog}
        while tasks:
            done, tasks = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                links = task.result() if task is search else discovery.candidates(target, task.result())
                for slug in links:
                    if slug in checked:
                        continue
                    checked.add(slug)
                    if result := await _read(target, slug):
                        search.cancel()
                        return result
                    if len(checked) >= 2:
                        return None
    return None


# 同一门店短时复用已核实的公开摘要。只保存裁剪后的评价、评分和公开政策，不保存原页、
# 检索内容、日期、房价或用户信息。失败和无正文不缓存，换店、换坐标或门牌须重新核验。
_feedback: dict[Property, tuple[float, Feedback]] = {}


async def fetch(rows: list[HotelRate]) -> dict[Property, Feedback]:
    """只检索展示的三家门店。共享城市目录，超时保留先完成的结果，取消请求则终止全部子任务。"""
    targets = list(dict.fromkeys(property_for(r) for r in rows))[:3]
    now = monotonic()
    result = {p: _feedback[p][1] for p in targets if p in _feedback and _feedback[p][0] > now}
    targets = [p for p in targets if p not in result]
    catalogs = {city: asyncio.create_task(discovery.directory(city)) for city in {t.city for t in targets}}
    tasks = {target: asyncio.create_task(_lookup(target, catalogs[target.city])) for target in targets}
    pending = [*catalogs.values(), *tasks.values()]
    try:
        if tasks:
            # 冷启动需依次读取城市索引、门店目录和详情页。限定总等待，超时仅丢弃未完成的反馈。
            await asyncio.wait(tasks.values(), timeout=18)
        for target, task in tasks.items():
            if task.done() and not task.cancelled() and not task.exception():
                if feedback := task.result():
                    result[target] = feedback
                    if feedback.comments:
                        if len(_feedback) >= 250:
                            _feedback.pop(next(iter(_feedback)))
                        _feedback[target] = (monotonic() + 900, feedback)
        return result
    finally:
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
