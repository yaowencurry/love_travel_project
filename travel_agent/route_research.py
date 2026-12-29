"""已核对路线的附加查询。等待异步工具时不写会话，避免旧结果覆盖新的用户要求。"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from .activity_semantics import ActivityMark, scheduled
from . import dining_location, meal_planning, meal_routes
from .agent_models import AgentSession, ModelDecision
from .coach.context import current_hints
from .deals.route_stays import stays
from .planning_control import pause_point
from .public_references import restaurants, ticket
from .trip_references import ReferenceItem, TravelReferences, VisitReference, scope


def verified_marks(decision: ModelDecision) -> list[ActivityMark]:
    """按真实日期及活动时段核对逐字引文，取消、仅路过、备用和重复地点不查票。"""
    days={d.day:d for d in decision.itinerary}
    targets=[]
    for mark in decision.activity_marks:
        if mark.kind!="visit" or mark.day not in days or mark.place not in mark.quote:
            continue
        slot=getattr(days[mark.day],mark.period)
        if mark.quote in slot and scheduled(mark.place,slot) and scheduled(mark.place,mark.quote):
            targets.append(mark)
    return targets


def visits(decision: ModelDecision) -> list[tuple[int, str]]:
    """门票按天去重，餐饮则保留同一天的时段和原文位置。"""
    return sorted({(m.day, m.place) for m in verified_marks(decision)})


async def enrich(session: AgentSession, decision: ModelDecision) -> TravelReferences | None:
    """只处理有明确授权、已选目的地的单城行程。渠道限制先于勾选项，不自动从旧回复恢复。"""
    intent=session.intent
    requested=scope.get()
    if not requested or not intent or intent.mode!="plan" or decision.stage!="final_confirmation":
        return None
    f=intent.facts
    city=f.city or f.destination
    info=TravelReferences(checked=datetime.now(ZoneInfo("Asia/Shanghai")))
    if not city or len(set(f.route))>1 or not decision.itinerary:
        info.ticket_note="尚未定位到单一目的地，未跨城套用吃住或门票信息。"
        return info
    targets=visits(decision)
    # 选中具体景区后，保留门票和行程使用的全名，只对需要行政区的工具换用地图核实的市县。
    if intent.access.web and (intent.access.dining or intent.access.prices) and any(
            name == city for _, name in targets):
        city = await dining_location.visit_city(city) or city
        await pause_point()
    avoid=tuple(h.avoid) if (h:=current_hints.get()) else ()
    # 每个通道单独超时。失败只影响本项，不能误报没有房间、没有餐馆或景区免费。
    async def lodging():
        if f.days==1 or not intent.access.web or not intent.access.prices:
            return
        info.stay_note="暂未取得可核实住宿信息。"
        async with asyncio.timeout(34):
            info.stays,info.stay_note=await stays(session.budget_state,city,targets[0][1] if targets else "",
                                                   requested=="rates",avoid)

    # 最终行程可能比早期意图保留了更完整的出行方式、出发城市。只提取公开城市，不使用设备定位。
    request = decision.extracted_request or session.trip_request
    preferences = [*f.preferences, *(request.interests if request else [])]
    driving = meal_routes.driving_requested(preferences, [
        value for day in decision.itinerary for value in (day.morning, day.afternoon, day.evening)])
    verified_shops: list[ReferenceItem] = []
    points: dict[str, dining_location.Coordinates] = {}
    places = list(dict.fromkeys(name for _, name in targets))

    async def meals():
        """与酒店同时查门店，等待住宿完成后再合并本次路线，消除返回先后对结果的影响。"""
        if not intent.access.dining or not intent.access.web or decision.meal_recommendations:
            return
        if (intent.food or intent.dining_area or intent.dining_required or (intent.dining_city and intent.dining_city != city)
                or intent.max_distance_km or intent.dining_time):
            info.dining_note="公开资料不足以核实指定的餐饮条件。"
            return
        info.dining_note="未取得同城大众点评门店和人均信息。"
        async with asyncio.timeout(47):
            targeted = await dining_location.nearby_names(city, places) if driving else []
            shops = await restaurants(city, avoid, tuple(places), nearby_names=tuple(targeted))
            limit = intent.dining_max_per_person
            if limit:
                shops = [s for s in shops if s.per_person and s.per_person <= limit]
            if not shops:
                return
            points.update(await dining_location.positions(city, places, shops))
            verified_shops.extend(shops)

    async def admission(day: int, place: str):
        # 只用用户明确的成人数在本地做乘法，不把孩子当成人，不推测儿童身高。
        entry=VisitReference(day=day,place=place)
        info.tickets.append(entry)
        async with asyncio.timeout(36):
            # 多个景点并行发现页面时可能遭遇限流。只重试缺失项，不重复已有报价。
            for attempt in range(2):
                if attempt:
                    await asyncio.sleep(min(1.5, 0.4 * day))
                    await pause_point()
                adults=f.adults or (f.travelers-len(f.child_ages) if f.child_ages and f.travelers else None)
                visit_date = f.start + timedelta(days=day - 1) if f.start and not f.flexible else None
                found = await ticket(day, city, place, adults, visit_date=visit_date, retry=bool(attempt))
                if found.offer:
                    entry.offer=found.offer
                    break

    tasks=[lodging(),meals()]
    if intent.access.web and intent.access.prices:
        tasks.extend(admission(day,place) for day,place in targets[:5])
        if len(targets)>5:
            info.ticket_note="此次仅查前 5 个游览点，其他地点待核价。"
        elif not targets:
            info.ticket_note="没有可核对到具体时段的景点，未查门票。"

    async def isolated(job):
        try:
            await job
        except (TimeoutError,ValueError,KeyError,TypeError,httpx.HTTPError,ArithmeticError):
            # 每项开始前已写入缺口，取消异常必须继续交给主任务。
            return
    await asyncio.gather(*(isolated(job) for job in tasks))
    await pause_point()
    info.tickets.sort(key=lambda entry:entry.day)
    if verified_shops:
        # 票务、住宿和点评都已结束，避免并发先后决定了是否使用住宿或场馆点。
        hotels = await dining_location.hotels(info.stays)
        await pause_point()
        for entry in info.tickets:
            point = entry.offer.point if entry.offer else None
            if point and point.system == "GCJ02":
                points.setdefault(entry.place, (point.lat, point.lng))
        if driving:
            origin = f.origin or (request.origin if request else None)
            slots = meal_planning.windows(decision.itinerary, verified_marks(decision),
                                          f.model_copy(update={"origin": origin}))
            last = decision.itinerary[-1]
            returns = meal_routes.returns_home(last, origin)
            home = None
            if origin and (returns or (not hotels and not slots[0].before)):
                home = await meal_routes.city_center(origin)
            roads = await meal_routes.road_pools(slots, verified_shops, points, hotels,
                                                  home, last.day if returns else None)
            info.meals = meal_planning.allocate(slots, verified_shops, points, hotels, roads=roads)
            info.dining_note = ("高德驾车估算，绕行与两站直达比较，不含停车、用餐和排队。"
                                "大众点评人均仅供参考，营业及儿童座椅待核。")
        elif not hotels and not any(name in points for name in places):
            info.dining = verified_shops[:3]
            info.dining_note = "尚未核实相对位置，仅列同城备选。营业、儿童座椅和排队情况待核。"
        else:
            slots = meal_planning.windows(decision.itinerary, verified_marks(decision), f)
            info.meals = meal_planning.allocate(slots, verified_shops, points, hotels)
            info.dining_note = "距离为地图直线参考，人均来自大众点评。营业时间、儿童座椅及排队情况待核。"
    return info


async def attach_references(service, session: AgentSession, decision: ModelDecision) -> None:
    """核价结果紧跟实际回复进入当前快照。模型审核或数据权限不允许的条目不会从旧档补回。"""
    if not scope.get() or decision.stage!="final_confirmation" or not session.intent:
        return
    await pause_point()
    service._emit_thinking(session,stage=session.stage,phase="context",title="核对吃住与门票",
        summary="正在按已排好的路线核对公开信息和获准的报价。", evidence=["本轮查询选择"],status="running")
    info=await enrich(session,decision)
    if not info or asyncio.current_task().cancelling():
        return
    decision._services=info
    counts=[]
    if info.stays:
        counts.append(f"{len(info.stays)} 家住宿")
    covered = [m for m in info.meals if m.options]
    if covered:
        unique = {s.name for m in covered for s in m.options}
        counts.append(f"{len(covered)} 餐共 {len(unique)} 家餐厅")
    elif info.dining:
        counts.append(f"{len(info.dining)} 家同城餐厅")
    priced=sum(t.offer is not None for t in info.tickets)
    if priced:
        counts.append(f"{priced} 处景点的票务信息")
    if counts:
        decision.message+="\n\n逐日行程已附上 "+"、".join(counts)+"。价格仅供参考，未下单。"
    elif info.stay_note or info.dining_note or info.ticket_note or info.tickets:
        decision.message+="\n\n吃住或门票还没有可核实的结果，具体缺口见逐日行程。"
    service._emit_thinking(session,stage=session.stage,phase="context",title="吃住与门票核对结束",
        summary="、".join(counts) or "本次没有可展示的价格或门店。",evidence=["逐日行程"],status="completed")
