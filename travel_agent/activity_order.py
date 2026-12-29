"""支持插入顺移和两端互换。固定预订始终属于原日期。"""
from typing import Literal
from pydantic import BaseModel, Field, model_validator
from travel_agent.map_models import Place

Period = Literal["morning", "afternoon", "evening"]
PERIODS = ("morning", "afternoon", "evening")
OrderMode = Literal["insert", "swap"]


class Move(BaseModel):
    # 旧版请求沿用插入顺移，只有明确指定互换时才固定中间活动。
    mode: OrderMode = "insert"
    source: str
    target: str
    departure: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    # 旧客户端省略或传 null 均表示沿用，只有主动清空才移除原时刻。
    clear_departure: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def check_departure(self) -> "Move":
        if self.clear_departure and self.departure is not None:
            raise ValueError("不能同时指定和清空离开时间。")
        return self


class UndoMove(BaseModel):
    """逆向移动所需的最小记录；新一次调序会替换上一条。"""
    mode: OrderMode = "insert"
    source: str
    target: str
    previous_departure: str | None
    applied_departure: str | None
    cleared_departure: bool = False
    # 逆移后按原来的时段排列引文。相同时段内 apply_move 保持相对顺序。
    citation_periods: dict[int, list[str | None]]
    revised_periods: dict[int, list[str]]


class OrderedActivity(BaseModel):
    key: str
    original: str
    text: str
    place: Place | None
    departure: str | None


def preview(session, move: Move) -> list[OrderedActivity]:
    itinerary = session.snapshots[-1].itinerary
    texts = {f"{day.day}/{p}": getattr(day,p) for day in itinerary for p in PERIODS}
    keys = list(texts)
    if move.source == move.target or any(k not in texts for k in (move.source, move.target)):
        raise ValueError("请选择两个不同的已有时段。")
    order = keys.copy()
    source = keys.index(move.source)
    target = keys.index(move.target)
    # 预览与写入共用这份排列，以便引用、坐标、离开时间也只交换两端。
    if move.mode == "swap":
        order[source], order[target] = order[target], order[source]
    else:
        order.insert(target, order.pop(source))
    return [OrderedActivity(key=key, original=old, text=texts[old], place=session.slot_places.get(old),
                            departure=session.slot_departures.get(old)) for key,old in zip(keys,order)]


def apply_move(session, move: Move):
    rows = preview(session, move)
    days = {d.day:d for d in session.snapshots[-1].itinerary}
    # 先从原位置收齐引用、修改标记和附加字段，避免顺移时读到刚写过的活动。
    changed = {row.original:row.key for row in rows if row.original != row.key}
    citations = []
    revised = []
    for day in days.values():
        keep = []
        for citation in day.citations:
            target = changed.get(f"{day.day}/{citation.period}")
            if target:
                n,p = target.split("/")
                citations.append((int(n), citation.model_copy(update={"period":p})))
            else:
                keep.append(citation)
        day.citations = keep
        for p in day.revised_periods.copy():
            if target := changed.get(f"{day.day}/{p}"):
                day.revised_periods.remove(p)
                n,period = target.split("/")
                revised.append((int(n),period))
    for n,citation in citations:
        days[n].citations.append(citation)
    for n,p in revised:
        days[n].revised_periods.append(p)
    for values in (session.slot_places, session.slot_departures, session.imported_stops):
        moved = {target:values.pop(old) for old,target in changed.items() if old in values}
        values.update(moved)
    for row in rows:
        if row.original in changed:
            n,p = row.key.split("/")
            setattr(days[int(n)],p,row.text)
    if move.clear_departure:
        session.slot_departures.pop(move.target, None)
    elif move.departure is not None:
        session.slot_departures[move.target] = move.departure
    if session.result:
        session.result.itinerary.days = session.snapshots[-1].itinerary

def remember_move(session, move: Move):
    days = session.snapshots[-1].itinerary
    undo = UndoMove(mode=move.mode, source=move.source, target=move.target, applied_departure=move.departure,
                    cleared_departure=move.clear_departure,
                    previous_departure=session.slot_departures.get(move.source),
                    citation_periods={d.day:[c.period for c in d.citations] for d in days},
                    revised_periods={d.day:list(d.revised_periods) for d in days})
    apply_move(session, move)
    session.undo_move = undo


def undo_last_move(session):
    """仅逆转活动排列；后来加入的笔记和局部编辑仍随对应活动移动。"""
    record = session.undo_move
    if record is None:
        raise ValueError("当前没有可撤销的调序。")
    # 清空后若用户另填了新时刻，撤销调序仍应保留新时刻。
    restore_time = ((record.applied_departure is not None or record.cleared_departure)
                    and session.slot_departures.get(record.target) == record.applied_departure)
    apply_move(session, Move(mode=record.mode, source=record.target, target=record.source))
    if restore_time:
        if record.previous_departure is None:
            session.slot_departures.pop(record.source, None)
        else:
            session.slot_departures[record.source] = record.previous_departure
    for day in session.snapshots[-1].itinerary:
        # 只恢复旧条目的展示顺序，不丢弃后来产生的修改标记或引用。
        remaining = day.citations.copy()
        ordered = []
        for period in record.citation_periods.get(day.day, []):
            match = next((i for i,c in enumerate(remaining) if c.period == period), None)
            if match is not None:
                ordered.append(remaining.pop(match))
        day.citations = ordered + remaining
        old = record.revised_periods.get(day.day, [])
        day.revised_periods = [p for p in old if p in day.revised_periods] + [p for p in day.revised_periods if p not in old]
    session.undo_move = None
