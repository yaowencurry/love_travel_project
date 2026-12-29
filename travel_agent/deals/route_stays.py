"""整趟行程中独立查询住宿，全程价、地图候选和下单数据严格分开。"""
from __future__ import annotations

from datetime import datetime
import os
from zoneinfo import ZoneInfo

import httpx

from . import hotel_comparison, hotel_fx, hotel_region, hotel_value, nearby_stays
from .adapters import landmark
from .hotel_rates import display_name
from .models import Point, Search
from ..budget_intent import BudgetState
from ..trip_references import ReferenceItem
from ..turn_intent import TurnIntent


def query_for(intent: TurnIntent, city: str) -> Search | None:
    """只允许已确定的单城、一间房入住条件。不用成人数代替儿童，不将行程建议当入住授权。"""
    f = intent.facts
    adults = f.adults or ((f.travelers or 0)-len(f.child_ages) if f.child_ages else None)
    if not (f.start and f.end and f.days and f.days>1 and not f.flexible and adults
            and adults+len(f.child_ages)==f.travelers and intent.pricing.rooms==1
            and f.start >= datetime.now(ZoneInfo("Asia/Shanghai")).date()):
        return None
    if f.profile=="family_with_kids" and not f.child_ages:
        return None
    try:
        return Search(destination=city,start=f.start,end=f.end,adults=adults,ages=f.child_ages)
    except ValueError:
        return None


async def near_visit(city: str, place: str, avoid: tuple[str,...]) -> list[ReferenceItem]:
    """无可用房价时只提供同城景点附近的位置证据，高德只接收公开景点和分类。"""
    from .. import amap
    if not os.environ.get("AMAP_WEB_SERVICE_KEY") or not place:
        return []
    async with httpx.AsyncClient(timeout=5,trust_env=False) as client:
        data=await amap._get(client,"v5/place/text",keywords=place,region=city,city_limit="true",page_size=5)
        matches=[p for p in data.get("pois",[]) if p.get("name")==place and
                 any(city.rstrip("市县")==str(p.get(k,"")).rstrip("市县") for k in ("cityname","adname"))]
        if len(matches)!=1:
            return []
        origin=matches[0]["location"]
        center=nearby_stays._coordinates(origin)
        data=await amap._get(client,"v5/place/around",location=origin,types="100100",radius=3000,
                             sortrule="distance",page_size=12)
    rows=[]
    for obj in data.get("pois",[]):
        try:
            p=nearby_stays._place(nearby_stays._Poi.model_validate(obj),center,3000)
            if p and not any(n in p.name for n in avoid):
                lat, lng = nearby_stays._coordinates(obj["location"])
                rows.append(ReferenceItem(name=p.name,source="高德地图",point=Point(lat=lat, lng=lng),
                    url=f"https://uri.amap.com/marker?poiid={p.poi_id}",
                    detail=f"{p.address}，距{place}直线约 {p.meters} 米。房价、入住政策和房态未核。"))
        except ValueError:
            continue
    return rows[:2]


async def stays(state: BudgetState, city: str, place: str, rates: bool,
                avoid: tuple[str,...]) -> tuple[list[ReferenceItem],str]:
    """只取同口径候选，不混用房型属性。已有房费上限、指定单平台和未能核实的硬要求不得绕过。"""
    intent=state.intent
    p=intent.pricing
    if (intent.hotel_required or p.trip_only or p.max_cny or p.max_minutes or intent.max_distance_km
            or any(e.category=="lodging" and e.purpose=="cap" for e in state.expenses)):
        return [],"暂时没有核实到满足全部住宿限制的选项。"
    blocked=tuple(set(avoid)|set(p.sold_out))
    query=query_for(intent,city) if rates and intent.access.prices else None
    resolved=await hotel_region.locate(query) if query else None
    if resolved:
        rows=await hotel_comparison.reference_rates(resolved,set(blocked),False)
        if p.require_breakfast or p.require_refund:
            rows=hotel_value.eligible(rows,p)
        # 有预算时优先比较同一币种的低价选项，同时排除单项已经超过整趟上限的房间。
        limit=state.limit.total(intent.facts.travelers) if state.limit else None
        fx=await hotel_fx.rates.current() if any(r.currency=="USD" for r in rows) else None
        candidates=[]
        for row in rows:
            amount=row.total if row.currency=="CNY" else fx.yuan(row.total) if fx else None
            if limit and (amount is None or amount>limit):
                continue
            if row.capacity and row.capacity<query.adults+len(query.ages):
                continue
            candidates.append(row)
        picks=hotel_comparison._groups(resolved,candidates,price_first=bool(limit))[:2]
        if picks:
            labels=[]
            for group in picks:
                rate=group.first
                distance=rate.meters(resolved)
                anchor=city if landmark(city) else f"{city}中心参考点"
                text=f"{hotel_comparison._price(rate,fx)}。距{anchor}直线约 {distance/1000:.1f} 公里。"
                if rate.rating:
                    text+=f"评分 {rate.rating.score}/10（{rate.rating.count} 条）。"
                # 平台报价中的酒店点为 GPS 坐标，餐饮模块统一转换后才能与高德门店比较。
                labels.append(ReferenceItem(name=display_name(rate.name),source=rate.source,detail=text,
                    point=Point(lat=rate.latitude, lng=rate.longitude, system="WGS84")))
            ages="、".join(f"{age} 岁" for age in query.ages)
            party=f"{query.adults} 位成人" + (f"和 {len(query.ages)} 名儿童（{ages}）" if ages else "")
            note=f"{query.start} 至 {query.end}，按 {party} 查一间房全程价。"
            note+="优先比较可核人数和价格，再看距离。" if limit else "优先比较可核人数和距离。"
            if query.ages and any(g.first.source=="trivago" for g in picks):
                note+="trivago 未回显儿童年龄。"
            note+="房态、儿童同住和加收费用待核。" if query.ages else "房态与结算价待核。"
            if fx:
                note+=f"美元按{fx.source} {fx.day} 参考汇率折算。"
            return labels,note
    if p.require_breakfast or p.require_refund:
        return [],"未核实早餐或退改条款，没有替换成无条件房源。"
    hotels=await near_visit(city,place,blocked)
    return hotels,("没有取得同条件房价。" if query else "未向酒店平台发送入住条件。")+(
        "按离游览点的直线距离列出住宿位置。" if hotels else "没有核实到附近酒店。")
