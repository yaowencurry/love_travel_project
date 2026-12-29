"""已完成方案的局部修改、分项预算及地图查询。历史会话按需生成默认值。"""
from datetime import datetime, timezone
from typing import Literal
import json
import os
import re
from decimal import Decimal

import httpx
from pydantic import BaseModel, Field

from travel_agent.agent_models import AgentSession
from travel_agent.actual_expenses import ActualExpense, Category, update_expenses
from travel_agent.plan_view import blocks_from_snapshot
from travel_agent.llm import OpenAIChatClient

Period = Literal["morning", "afternoon", "evening"]
CATEGORIES = ("transport", "parking", "charging", "meal", "hotel", "attraction", "other")


from travel_agent.map_models import ChargingStop, Place, DriveRequest, DriveLeg


class CoordinateInputError(ValueError):
    """坐标文本格式或范围无效，调用方应提示纠正输入。"""


def _dms_pair(text: str) -> tuple[float, float]:
    """用半球字母辨认轴和正负方向，同时接受 Unicode 和键盘引号。"""
    axis = r"""([0-9]{1,3})\s*°\s*([0-9]{1,2})\s*['′]\s*([0-9]{1,2}(?:\.[0-9]+)?)\s*["″]\s*([NSEW])"""
    pair = re.fullmatch(axis + r"\s*[,，]?\s*" + axis, text, re.IGNORECASE | re.ASCII)
    if not pair:
        raise CoordinateInputError("请按 30°15′0″N 120°9′0″E 格式填写度分秒和方向。")

    def decimal(degrees: str, minutes: str, seconds: str, direction: str) -> float:
        if int(minutes) >= 60 or float(seconds) >= 60:
            raise CoordinateInputError("坐标的分和秒必须小于 60。")
        value = int(degrees) + int(minutes) / 60 + float(seconds) / 3600
        return -value if direction.upper() in "SW" else value

    first, second = pair.groups()[:4], pair.groups()[4:]
    if first[-1].upper() in "NS":
        first, second = second, first
    if first[-1].upper() not in "EW" or second[-1].upper() not in "NS":
        raise CoordinateInputError("请分别填写东西经和南北纬。")
    return decimal(*first), decimal(*second)


def coordinate_place(query: str) -> Place | None:
    """裸坐标沿用经纬顺序，geo URI 按纬经顺序，度分秒按方向辨认。"""
    text = query.strip()
    number = r"-?[0-9]+(?:\.[0-9]+)?"
    if text.lower().startswith("geo:"):
        # 路线只使用平面坐标；允许标准高度、WGS84 声明及不确定度，其他参数不猜测。
        uri = re.fullmatch(rf"geo:({number}),({number})(?:,{number})?(?:;crs=wgs84)?(?:;u=[0-9]+(?:\.[0-9]+)?)?", text, re.I)
        if uri is None:
            raise CoordinateInputError("请使用 geo:纬度,经度 格式的 WGS84 坐标。")
        lat, lon = map(float, uri.groups())
    elif re.match(r"^[+-]?[0-9]+\s*°", text) and ("′" in text or "'" in text or text.count("°") > 1):
        lon, lat = _dms_pair(text)
    else:
        pair = re.fullmatch(rf"({number})\s*[,，]\s*({number})", text)
        if pair is None:
            return None
        lon, lat = map(float, pair.groups())
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise CoordinateInputError("经度须在 -180 至 180 之间，纬度须在 -90 至 90 之间。")
    return Place(name=text, lon=lon, lat=lat)


async def places(query: str) -> list[Place]:
    """由用户选择同名地点，不将模型猜出的坐标交给路线引擎。"""
    # 地名库未覆盖的停车入口也可用经过确认的 WGS84 坐标查车程。
    point = coordinate_place(query)
    if point is not None:
        return [point]
    if os.getenv("AMAP_WEB_SERVICE_KEY", "").strip():
        from travel_agent import amap
        return await amap.search(query)
    async with httpx.AsyncClient(timeout=15, headers={"User-Agent": "TravelAgentLocal/1.0"}) as client:
        response = await client.get(os.getenv("TRAVEL_PHOTON_URL", "https://photon.komoot.io/api/"),
                                    params={"q": query, "limit": 2})
        response.raise_for_status()
        matches = []
        for feature in response.json()["features"]:
            props = feature["properties"]
            lon, lat = feature["geometry"]["coordinates"]
            label = " · ".join(dict.fromkeys(str(props[k]) for k in ("name", "city", "state", "country") if props.get(k)))
            if label:
                matches.append(Place(name=label[:240], lon=lon, lat=lat))
        return matches


async def drive(start: Place, end: Place) -> DriveLeg:
    """OSRM 按路网返回米和秒；限制吸附半径，远离道路时由用户换点。"""
    if os.getenv("AMAP_WEB_SERVICE_KEY", "").strip():
        from travel_agent import amap
        return await amap.route(start, end)
    if any(p.crs != "WGS84" for p in (start, end)):
        raise ValueError("此行程含高德坐标，请启用高德或重新选择地点。")
    base = os.getenv("TRAVEL_OSRM_URL", "https://routing.openstreetmap.de/routed-car").rstrip("/")
    coords = f"{start.lon},{start.lat};{end.lon},{end.lat}"
    async with httpx.AsyncClient(timeout=20) as client:
        reply = await client.get(f"{base}/route/v1/driving/{coords}",
                                 params={"overview": "false", "radiuses": "2000;2000"})
        if reply.status_code == 400:
            raise ValueError("两地之间没有可用的驾车路线，请换一个附近的道路入口。")
        reply.raise_for_status()
        route = reply.json()["routes"][0]
        return DriveLeg(start=start, end=end, km=round(route["distance"]/1000, 1),
                        minutes=round(route["duration"]/60))


class SlotEdit(BaseModel):
    departure: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    day: int = Field(ge=1)
    period: Period
    text: str = Field(min_length=1, max_length=4000)
    place: Place | None = None


from travel_agent.meal_budget import MealBudgetLine


from travel_agent.reservations import (
    BufferEdit, Reservation, ReservationEdit, add_reservation, edit_reservation, remove_reservation,
)


from travel_agent.activity_order import Move, remember_move, undo_last_move


class DayTitleEdit(BaseModel):
    """只针对指定行程日命名，不移动或改写当天的任何活动。"""
    day: int = Field(ge=1, le=30)
    title: str = Field(min_length=1, max_length=120)


class ImportedStopRemoval(BaseModel):
    """与笔记导入的去重规则一致，同一时段按笔记和地点的组合定位。"""
    day: int = Field(ge=1)
    period: Period
    note_id: str = Field(min_length=1)
    poi_id: str = Field(min_length=1)


class Adjustment(BaseModel):
    actual_expense: ActualExpense | None = None
    replace_expense_index: int | None = Field(default=None, ge=0, strict=True)
    remove_expense_index: int | None = Field(default=None, ge=0, strict=True)
    remove_imported_stop: ImportedStopRemoval | None = None
    display_name: str | None = Field(default=None, max_length=120)
    day_title: DayTitleEdit | None = None
    packing_items: list[str] | None = Field(default=None, max_length=100)
    packed_items: list[str] | None = Field(default=None, max_length=100)
    undo_order: bool = False
    move: Move | None = None
    reservation: Reservation | None = None
    reservation_edit: ReservationEdit | None = None
    reservation_buffer: BufferEdit | None = None
    # 索引来自用户打开的归档版本，不使用预订页按时间排序后的展示序号。
    remove_reservation_index: int | None = Field(default=None, ge=0, strict=True)
    charging_stop: ChargingStop | None = None
    # 序号对应客户端正在查看的归档版本；API 写入前会核对版本。
    remove_charging_index: int | None = Field(default=None, ge=0, strict=True)
    meal_budget_lines: list[MealBudgetLine] | None = Field(default=None, max_length=100)
    version: datetime
    slot: SlotEdit | None = None
    # 每项都是整个行程的人民币金额；None 表示移除用户覆盖并恢复来源默认值。
    costs: dict[Category, float | None] = Field(default_factory=dict)


def expense_evidence(session: AgentSession) -> dict:
    """仅从已核验且最终行程实际引用的原句展示费用依据，不把单价或封顶价直接计入总额。"""
    keywords = {"parking": "停车", "charging": "充电", "transport": "车费",
                "meal": "餐", "hotel": "住宿", "attraction": "门票"}
    evidence = {}
    for day in session.snapshots[-1].itinerary:
        for citation in day.citations:
            # 修改行程后，原活动的历史收费记录不再自动充当新活动的费用依据。
            if day.revised_periods and (citation.period is None or citation.period in day.revised_periods):
                continue
            if not citation.url.startswith("https://www.xiaohongshu.com/"):
                continue
            for line in citation.quote.splitlines():
                if not re.search(r"免费|[0-9.]+\s*元|[¥￥]\s*[0-9]", line):
                    continue
                for category, keyword in keywords.items():
                    if keyword in line and category not in evidence:
                        evidence[category] = {"text": line, "url": citation.url}
                        # 同一句可能同时提到停车费和充电桩，不重复标为充电报价。
                        break
    return evidence


def budget_rows(session: AgentSession) -> list[dict]:
    """报价按已选项目汇总。未知项保留空值；手填零元与缺报价有区别。"""
    amounts = {}
    sources = {}
    snapshot = session.snapshots[-1]
    selected = set(snapshot.selected_quote_ids)
    for q in [*snapshot.transport_options, *snapshot.hotel_options, *snapshot.attraction_options]:
        # 候选列表中互斥的酒店不可相加，仅选中的报价计入默认费用。
        if q.id not in selected:
            continue
        amounts[q.kind] = amounts.get(q.kind, 0) + q.price_cny
        label = "工具估价" if q.metadata.get("is_estimate") else "工具报价"
        sources[q.kind] = label if q.kind not in sources or sources[q.kind] == label else "报价含估价"
    evidence = expense_evidence(session)
    rows = []
    for category in CATEGORIES:
        manual = category in session.cost_overrides
        amount = session.cost_overrides.get(category, amounts.get(category))
        # 手填餐费与逐餐预算互斥，避免把原有整趟餐费重复加一次。
        if category == "meal" and session.meal_budget_lines:
            rows.append({"category": category, "amount": float(sum(line.amount() for line in session.meal_budget_lines)),
                         "source": "高德人均参考价估算", "evidence": evidence.get(category)})
            continue
        rows.append({"category": category, "amount": amount,
                     "source": "手填预算" if manual else sources.get(category, "待补充"),
                     "evidence": evidence.get(category)})
    return rows


def apply_adjustment(session: AgentSession, patch: Adjustment) -> None:
    """只写目标时段或费用项，旧阶段事件保留为过程记录，重建最终展示区块。"""
    snap = session.snapshots[-1]
    if patch.packed_items is not None:
        # 进度必须对应同一版已保存清单，不接受陌生名称，也不连带改动其他字段。
        checked = set(patch.packed_items)
        if patch.model_fields_set != {"version", "packed_items"} or checked.difference(session.packing_items):
            raise ValueError("请按已保存的行李清单单独更新打包进度。")
        session.packed_items = [name for name in session.packing_items if name in checked]
    if patch.reservation_edit is not None:
        if patch.model_fields_set != {"version", "reservation_edit"}:
            raise ValueError("预订修改需要单独保存。")
        edit_reservation(session, patch.reservation_edit)
    if patch.actual_expense is not None or patch.remove_expense_index is not None or patch.replace_expense_index is not None:
        # 记账不能覆盖分项预算或连带提交其他未保存修改。
        if patch.model_fields_set - {"version", "actual_expense", "remove_expense_index", "replace_expense_index"}:
            raise ValueError("实际支出需要单独保存。")
        update_expenses(session.actual_expenses, patch.actual_expense, patch.remove_expense_index,
                        patch.replace_expense_index)
    if patch.remove_reservation_index is not None:
        # 在其余字段发生任何变更前校验，防止组合请求顺带修改预算或其他预订。
        if patch.model_fields_set != {"version", "remove_reservation_index"}:
            raise ValueError("移除预订需要单独提交。")
        remove_reservation(session, patch.remove_reservation_index)
    if removal := patch.remove_imported_stop:
        # 只移除附加记录，绝不复用修改主地点的分支，也不提交编辑器里的未保存草稿。
        if patch.model_fields_set - {"version", "remove_imported_stop"}:
            raise ValueError("移除追加地点需要单独提交。")
        key = f"{removal.day}/{removal.period}"
        stops = session.imported_stops.get(key, [])
        target = next((stop for stop in stops if stop.note_id == removal.note_id
                       and stop.poi_id == removal.poi_id), None)
        if target is None:
            raise ValueError("找不到这条追加地点，请刷新行程。")
        stops.remove(target)
        if not stops:
            session.imported_stops.pop(key)
    if any(x is not None and (not 0 <= x <= 100000000 or Decimal(str(x)).as_tuple().exponent < -2) for x in patch.costs.values()):
        raise ValueError("费用必须是 0 到 1 亿之间的金额，最多两位小数。")
    if patch.display_name is not None:
        name = patch.display_name.strip()
        if not name or len(name.splitlines()) != 1:
            raise ValueError("请填写单行行程名称。")
        session.display_name = name
    if rename := patch.day_title:
        day = next((item for item in snap.itinerary if item.day == rename.day), None)
        title = rename.title.strip()
        if day is None or not title or len(title.splitlines()) != 1:
            raise ValueError("请选择已有行程日，并填写单行标题。")
        day.title = title
        if session.result:
            session.result.itinerary.days = snap.itinerary
    if patch.packing_items is not None:
        # 空列表明确清空；统一去空行和重复项，保留物品首次出现的顺序。
        items = list(dict.fromkeys(item.strip() for item in patch.packing_items if item.strip()))
        if any(len(item) > 120 or len(item.splitlines()) > 1 for item in items):
            raise ValueError("每件物品限一行，最多 120 个字符。")
        session.packing_items = items
        # 按名称保留勾选，重新排序不影响状态，删掉或改名的物品不再沿用旧状态。
        session.packed_items = [item for item in items if item in session.packed_items]
    if edit_buffer := patch.reservation_buffer:
        if patch.model_fields_set != {"version", "reservation_buffer"}:
            raise ValueError("调整提前到达时间需要单独提交。")
        if edit_buffer.index >= len(session.reservations):
            raise ValueError("找不到这条预订，请刷新。")
        # 保留车次、地点、日期和日历事件标识，仅修改用户预留的时间。
        updated = session.reservations[edit_buffer.index].model_copy(update={"buffer_minutes": edit_buffer.minutes})
        if any(i != edit_buffer.index and booking == updated for i, booking in enumerate(session.reservations)):
            raise ValueError("调整后会与已有预订重复。")
        session.reservations[edit_buffer.index] = updated
    if patch.remove_charging_index is not None:
        # 取消操作只影响选中的经停，不更改其他路段和用户手填的充电预算。
        if patch.model_fields_set - {"version", "remove_charging_index"}:
            raise ValueError("取消充电经停需要单独提交。")
        if patch.remove_charging_index >= len(session.charging_stops):
            raise ValueError("这段充电经停已不存在，请刷新行程。")
        session.charging_stops.pop(patch.remove_charging_index)
    if patch.undo_order:
        if patch.model_fields_set - {"undo_order", "version"}:
            raise ValueError("撤销调序需要单独提交。")
        undo_last_move(session)
    if patch.move:
        remember_move(session, patch.move)
    if patch.reservation:
        add_reservation(session, patch.reservation)
    if stop := patch.charging_stop:
        if (stop.arrival.start != stop.direct.start or stop.onward.end != stop.direct.end
                or stop.arrival.end != stop.onward.start or not stop.arrival.end.poi_id):
            raise ValueError("充电站与所选路段不匹配。")
        # 起终点按已确认坐标识别。同一路段换站只替换这一项。
        def endpoints(item):
            return [(p.crs, p.lon, p.lat) for p in (item.direct.start, item.direct.end)]
        session.charging_stops = [item for item in session.charging_stops if endpoints(item) != endpoints(stop)] + [stop]
    if patch.slot:
        edit = patch.slot
        day = next((d for d in snap.itinerary if d.day == edit.day), None)
        if day is None or not edit.text.strip():
            raise ValueError("请选择已有日期并填写时段安排。")
        if getattr(day, edit.period) != edit.text.strip() and edit.period not in day.revised_periods:
            day.revised_periods.append(edit.period)
        setattr(day, edit.period, edit.text.strip())
        key = f"{day.day}/{edit.period}"
        # 手动核对的离开时间跟随时段保存。旧客户端不传此字段时保留已有值。
        if "departure" in edit.model_fields_set:
            if edit.departure:
                session.slot_departures[key] = edit.departure
            else:
                session.slot_departures.pop(key, None)
        if edit.place:
            session.slot_places[key] = edit.place.model_dump()
        elif "place" in edit.model_fields_set:
            # PATCH 省略地点表示沿用，显式传 null 才撤销已确认地点。
            session.slot_places.pop(key, None)
        if session.result:
            session.result.itinerary.days = snap.itinerary
    if patch.meal_budget_lines is not None:
        if "meal" in patch.costs:
            raise ValueError("请选择逐餐估算或手填餐费。")
        session.meal_budget_lines = patch.meal_budget_lines
        session.cost_overrides.pop("meal", None)
    if "meal" in patch.costs:
        session.meal_budget_lines = []
    for category, value in patch.costs.items():
        if value is None:
            session.cost_overrides.pop(category, None)
        else:
            session.cost_overrides[category] = value
    # 充电经停独立归档；只改路段时保留原有全部模型区块。
    # 手工换景点或调序后不能把旧票价贴到新地点，单独记账不影响行程资料。
    if patch.undo_order or patch.move or patch.slot:
        snap.travel_services = None
        if session.result:
            session.result.travel_services = None
    if patch.day_title or patch.undo_order or patch.move or patch.slot or patch.costs or patch.meal_budget_lines is not None:
        snap.blocks = blocks_from_snapshot(snap, existing=[])
    session.updated_at = datetime.now(timezone.utc)

class Suggestion(BaseModel):
    day: int = Field(ge=1)
    period: Period
    instruction: str = Field(min_length=1, max_length=1000)


async def suggest_slot(session: AgentSession, req: Suggestion) -> str:
    """只生成单个时段的候选文案，用户点击保存才会改动归档。"""
    itinerary = session.snapshots[-1].itinerary
    if not any(d.day == req.day for d in itinerary):
        raise ValueError("该日期不存在。")
    model = OpenAIChatClient()
    context = {
        "trip": session.trip_request.model_dump() if session.trip_request else {},
        "fixed_reservations": [r.model_dump(mode="json") for r in session.reservations if r.day == req.day],
        "days": [day.model_dump(exclude={"citations"}) for day in itinerary],
        "day": req.day, "period": req.period, "instruction": req.instruction,
    }
    try:
        answer = await model.client.with_options(timeout=90, max_retries=0).chat.completions.create(
            model=model.resolved_config.model,
            messages=[{"role":"system","content":"你是旅行规划助手。仅改写指定日期和时段，衔接相邻安排，保留已确认的预订地点、时间和提前到达要求。只返回该时段的中文安排，不加标题。未查证的时间、价格、开放条件请标为待核实。"},
                      {"role":"user","content":json.dumps(context, ensure_ascii=False)}])
        text = (answer.choices[0].message.content or "").strip()
        if not text or len(text) > 4000:
            raise RuntimeError("模型没有返回可用的时段建议。")
        return text
    finally:
        await model.client.close()
