"""RouteAnyDay 只读机酒适配。按日期、币种、旅客和计价范围核实每条商品。"""

import asyncio
import httpx
from hashlib import sha256
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from .adapters import hotel_center, cents, landmark
from .geo import straight_km
from .air import code, flight_arguments
from .client import QuoteUnavailable, SearchError, tools_call, search_deadline
from .flight_links import _CITY_AIRPORTS
from .models import Offer, Point, Results, Search

URL = "https://routeanyday.com/mcp"
# 上游可能忽略半径，地标检索按同一范围本地复核；城市中心不套用地标半径。
LANDMARK_KM = 10
# 使用供应商默认页长，避免超大响应耗尽两个来源共用的查询时间。
LANDMARK_LIMIT = 30
CABINS = {"Y": "economy", "W": "premium_economy", "C": "business", "F": "first"}


class Price(BaseModel):
    currency: Literal["CNY"]
    amount: Decimal = Field(gt=0, le=10**9)


class Party(BaseModel):
    adults: int
    children: int = 0
    infants: int = 0
    child_ages: list[int] | None = None
    infant_ages: list[int] | None = None

    @classmethod
    def hotel(cls, q: Search) -> "Party":
        """按来源的年龄段拆分。不把 12 岁及以上的未成年人擅自改成成人。"""
        if any(a >= 12 for a in q.ages) or q.adults + len(q.ages) > 9:
            raise QuoteUnavailable("备用来源无法按这组年龄和人数核价，请向酒店核实。")
        children = sorted(a for a in q.ages if a >= 2)
        infants = sorted(a for a in q.ages if a < 2)
        if len(infants) > q.adults:
            raise QuoteUnavailable("备用来源要求每位婴儿至少有一位成人陪同。")
        return cls(adults=q.adults, children=len(children), infants=len(infants),
                   child_ages=children or None, infant_ages=infants or None)


class Product(BaseModel):
    offer_id: str
    price: Price
    booking_url: str = ""
    observed_at: datetime


class Stay(Product):
    name: str
    check_in: date
    check_out: date
    guests: Party
    nights: int
    price_scope: Literal["entire_stay"]
    address: str = ""
    lat: float
    lng: float
    rating: float | None = Field(default=None, ge=0, le=5)
    review_count: int | None = None
    stars: int | None = None
    price_per_night: Price | None = None
    # 上游允许 null。只带回本次房源明确返回的设施和标签，不把查询偏好当结果。
    amenities: list[str] | None = None
    tags: list[str] | None = None
    detail_available: bool = False

    def offer(self, q: Search) -> Offer:
        # 上游全程价格不保证含税或锁房。仅把价格作为参考，不标为可订。
        if (self.check_in != q.start or self.check_out != q.end or
                self.nights != (self.check_out - self.check_in).days or
                self.guests != Party.hotel(q)):
            raise ValueError("入住条件不符")
        # 商品地址含本次日期，跨日比较按同一来源的酒店名称与精确坐标匹配。
        identity = f"{self.name}:{self.lat:.5f}:{self.lng:.5f}"
        hotel_id = "rad-" + sha256(identity.encode()).hexdigest()[:24]
        labels = dict.fromkeys(s.strip() for s in [*(self.amenities or []), *(self.tags or [])]
                               if 0 < len(s.strip()) <= 100)
        return Offer(kind="hotel", id=hotel_id, title=self.name, nights=self.nights, labels=list(labels)[:20],
                     total=cents(self.price.amount), basis=f"一间 {self.nights} 晚 · 税费待核实",
                     nightly=cents(self.price_per_night.amount) if self.price_per_night else None,
                     location=Point(lat=self.lat, lng=self.lng, system="WGS84"),
                     address=self.address[:100], score=self.rating, grades=self.stars, reviews=self.review_count,
                     link=self.booking_url, availability="QUOTED")


class Leg(BaseModel):
    origin: str = Field(alias="from")
    to: str
    departure: datetime
    arrival: datetime
    flight_number: str
    airline: str = ""


def airports(name: str) -> tuple[str, ...]:
    """明确指定机场时只接受该机场；城市搜索则校验同城机场集合。"""
    value, kind = code(name)
    if kind == "AIRPORT" or (name.upper() == value and value in {"SHA", "CTU", "BKK"}):
        return (value,)
    return _CITY_AIRPORTS.get(value, (value,))


class Flight(Product):
    departure_date: date
    legs: list[Leg] = Field(min_length=1, max_length=6)
    duration_minutes: int = Field(gt=0)
    passengers: Party
    stops: int = Field(ge=0)
    cabin: str
    price_scope: Literal["per_adult", "party"]

    def offer(self, q: Search) -> Offer:
        # 即使请求多人，上游仍可能只给一位成人的单价，不能据此声称多人有位。
        first, last = self.legs[0], self.legs[-1]
        if (first.departure.date() != q.start or self.departure_date != q.start or
                first.origin not in airports(q.origin) or last.to not in airports(q.destination) or
                self.stops != len(self.legs)-1 or (q.nonstop and self.stops) or
                self.cabin != CABINS[q.cabin] or self.passengers not in (Party(adults=1), Party(adults=q.adults))):
            raise ValueError("航线、舱位或乘客条件不符")
        # 比价策略以成人单价排序。整组价仅在人数吻合时折算，并同时保留原始整组金额。
        amount = self.price.amount
        basis = "成人单程 / 人"
        if self.price_scope == "party":
            if self.passengers != Party(adults=q.adults):
                raise ValueError("团队报价人数不符")
            if q.adults > 1:
                basis = f"单程人均（{q.adults} 人共 ¥{amount}）"
                amount /= q.adults
        return Offer(kind="flight", id=self.offer_id, title=" / ".join(x.flight_number for x in self.legs),
                     total=cents(amount), basis=basis + " · 税费待核实",
                     departure=first.origin, arrival=last.to, carrier=first.airline,
                     leave=first.departure.isoformat(timespec="minutes"), reach=last.arrival.isoformat(timespec="minutes"),
                     transfers=self.stops, duration=self.duration_minutes, link=self.booking_url)


class Freshness(BaseModel):
    cached: bool
    observed_at: datetime


class Page(BaseModel):
    currency: Literal["CNY"]
    freshness: Freshness
    results: list[Stay | Flight]


def parse(q: Search, payload: object) -> Results:
    """每个商品独立校验。剔除错误币种、日期、计价范围和跨航线结果，保留最早采集时间。"""
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise QuoteUnavailable("暂未获得机酒报价，请稍后重试。")
    model = Stay if q.kind == "hotel" else Flight
    items, offers, seen = [], [], set()
    # 地标坐标来自公开 WGS84 数据。地图选点可能是其他坐标系，不能在此混算。
    anchor = q.kind == "hotel" and not q.center and landmark(q.destination)
    center = hotel_center(q)[1] if anchor else None
    outside = 0
    radius = q.radius_km or LANDMARK_KM
    for row in payload["results"][:LANDMARK_LIMIT if center else 20]:
        try:
            product = model.model_validate(row)
            offer = product.offer(q)
            if not offer.total or offer.id in seen or product.observed_at.tzinfo is None:
                continue
            if center:
                km = straight_km(*center, offer.location.lat, offer.location.lng)
                if km > radius:
                    outside += 1
                    continue
                offer.distance = km
            items.append(product)
            offers.append(offer)
            seen.add(offer.id)
        except (ValidationError, ValueError):
            continue
    page = Page.model_validate({**payload, "results": items})
    if not offers and outside:
        raise QuoteUnavailable(f"这次返回的可核价酒店都在{anchor}直线 {radius:g} 公里以外，"
                               "没有核实到附近房价。可以稍后重新查价，或指定其他住宿地点。")
    if not offers:
        raise QuoteUnavailable("没有符合本次条件的人民币报价，请更换日期或地点。")
    if center:
        offers.sort(key=lambda offer: offer.distance)
        offers = offers[:20]
    return Results(query=q, source="RouteAnyDay", offers=offers, cached=page.freshness.cached,
                   checked=min(p.observed_at for p in items).astimezone(UTC),
                   notices=["上游可能缓存报价，税费与库存需在商品页复核。外链可能含推广参数。"
                            + ("机票按人展示，单人报价不保证多人同价。" if q.kind == "flight" else "")])


async def enrich_stays(q: Search, payload: object, results: Results) -> None:
    """补查最多三条低价候选。详情失败或超时不能丢弃搜索列表已核实的价格。"""
    if not isinstance(payload, dict):
        return
    candidates = {o.id: o for o in results.offers}
    eligible = {}
    for row in payload.get("results", [])[:20]:
        try:
            stay = Stay.model_validate(row)
            offer = stay.offer(q)
        except ValueError:
            continue
        # distance 是列表按本次地标中心计算的派生值，详情原始行没有该字段。
        # 只补回这一项再做完整等值校验，不能因此跳过房型、原价、入住人员或日期核验。
        candidate = candidates.get(offer.id)
        if candidate:
            offer.distance = candidate.distance
        if (stay.detail_available and stay.offer_id and candidate == offer
                and offer.id not in eligible):
            eligible[offer.id] = stay

    async def fetch(key: str, stay: Stay) -> None:
        try:
            response = await tools_call(URL, "hotel", {"offer_id": stay.offer_id}, details=True)
            detail = response.get("structuredContent") or {}
            if (response.get("isError") or detail.get("vertical") != "hotel"
                    or detail.get("offer_id") != stay.offer_id):
                return
            other = Stay.model_validate(detail.get("summary"))
            # 按 ID、名称、坐标、人数、日期、币种和全程价绑定。卖家报价不能跨房型拼接。
            fresh = other.offer(q)
            if other.offer_id == stay.offer_id and fresh.id == key and other.price == stay.price:
                current = candidates[key]
                current.labels = list(dict.fromkeys(current.labels + fresh.labels))[:20]
        except (SearchError, ValueError, TypeError, AttributeError, httpx.HTTPError, TimeoutError):
            return

    selected = sorted(eligible, key=lambda k: candidates[k].total)[:3]
    # 至少留一秒归还已验证列表。上游慢时略过详情，不把部分成功变为整次失败。
    deadline = search_deadline.get()
    remaining = 4 if deadline is None else min(4, deadline - asyncio.get_running_loop().time() - 1)
    if not selected or remaining <= 0:
        return
    try:
        async with asyncio.timeout(remaining):
            await asyncio.gather(*(fetch(key, eligible[key]) for key in selected))
    except TimeoutError:
        # 调用方主动取消仍向上传播，只有本地详情限时可降级为列表。
        pass


async def single(q: Search) -> Results:
    """酒店用搜索中心，避免中文地名解析为空；机票使用城市或机场 IATA 代码。"""
    params = dict(currency="CNY", locale="zh", market="CN", limit=10)
    if q.kind == "hotel":
        _, (lat, lng) = hotel_center(q)
        params.update(lat=lat, lng=lng, check_in=str(q.start), check_out=str(q.end),
                      guests=Party.hotel(q).model_dump(exclude_defaults=True))
        if not q.center and landmark(q.destination):
            params.update(radius_km=q.radius_km or LANDMARK_KM, limit=LANDMARK_LIMIT)
    else:
        args = flight_arguments(q)
        params.update(origin=code(q.origin)[0], destination=code(q.destination)[0],
                      departure_date=str(q.start), cabin=CABINS[q.cabin], passengers=args["passengers"])
        if q.nonstop:
            params["max_stops"] = 0
    result = await tools_call(URL, q.kind, params)
    if result.get("isError"):
        raise QuoteUnavailable("机酒报价服务暂时不可用，请稍后再试。")
    payload = result.get("structuredContent")
    results = parse(q, payload)
    if q.kind == "hotel":
        await enrich_stays(q, payload, results)
    return results


async def search(q: Search) -> Results:
    """多日机票是多个单程查询，按日分配展示名额，失败日期单独列明。"""
    if (q.ages and q.kind != "hotel") or q.page != 1:
        raise QuoteUnavailable("备用来源仅支持首页报价，机票暂仅支持成人，未按成人替代儿童。")
    days = (q.end - q.start).days + 1 if q.kind == "flight" and q.end else 1
    if days == 1:
        return await single(q)
    limit = asyncio.Semaphore(2)

    async def fetch(offset: int) -> Results:
        async with limit:
            day = q.start + timedelta(days=offset)
            return await single(q.model_copy(update={"start": day, "end": None}))

    rows = await asyncio.gather(*(fetch(i) for i in range(days)), return_exceptions=True)
    valid = [r for r in rows if isinstance(r, Results)]
    if not valid:
        raise QuoteUnavailable("这些日期暂无可核实的航班报价。")
    missing = [str(q.start + timedelta(days=i)) for i, r in enumerate(rows) if not isinstance(r, Results)]
    return Results(query=q, source="RouteAnyDay", checked=min(r.checked for r in valid),
                   offers=[o for r in valid for o in r.offers[:20//len(valid)]],
                   cached=any(r.cached for r in valid), notices=valid[0].notices +
                   (["未取得报价的日期：" + "、".join(missing)] if missing else []))
