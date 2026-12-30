from __future__ import annotations

import fcntl
import json
import os
from tempfile import NamedTemporaryFile
from pathlib import Path
from typing import Iterator, Protocol

from pydantic import BaseModel

from travel_agent.browser_identity import device
from travel_agent.agent_models import AgentSession
from travel_agent.travel_context import DateRange


class PlanSummary(BaseModel):
    id: str
    title: str
    stage: str
    summary: str
    updated_at: str
    # 仅取和日程页一致的最新快照日期。未排期的任务不能用更新时间代替出发日。
    date_range: DateRange | None = None


class PlanDetail(BaseModel):
    id: str
    title: str
    summary: str
    session: AgentSession


class PlanStore(Protocol):
    def search_itineraries(self, query: str) -> list[str]:
        ...

    def save(self, session: AgentSession) -> None:
        ...

    def get(self, session_id: str) -> PlanDetail:
        ...

    def recent(self, limit: int | None = 3) -> list[PlanSummary]:
        ...


class PlanNotFoundError(KeyError):
    pass


class PlanArchiveUnreadable(RuntimeError):
    """已有文件无法作为归档使用，写入方必须保留它以供恢复。"""

    def __init__(self):
        super().__init__("行程归档无法读取，请从备份恢复后重试。")


def _itinerary_fields(session: AgentSession) -> Iterator[str]:
    """只查最新日程及已选地点、预订，不检索私密对话、支出用途和历史快照。"""
    if session.snapshots:
        for day in session.snapshots[-1].itinerary:
            yield from (day.title, day.morning, day.afternoon, day.evening)
    for place in session.slot_places.values():
        if isinstance(place.get("name"), str):
            yield place["name"]
    for stops in session.imported_stops.values():
        for stop in stops:
            yield stop.name
    for booking in session.reservations:
        yield booking.name
        yield booking.place.name
    for stop in session.charging_stops:
        yield stop.arrival.end.name


class JsonPlanStore:
    def __init__(self, path: Path | str = ".tmp/travel_agent_plans.json") -> None:
        self.path = Path(path)

    def search_itineraries(self, query: str) -> list[str]:
        """只读一遍归档。结果只返回编号，由现有摘要列表负责顺序和其他筛选。"""
        term = query.strip().casefold()
        if not term:
            return []
        result = []
        for record in self._read_records().values():
            session = AgentSession.model_validate(record)
            if any(term in field.casefold() for field in _itinerary_fields(session)):
                result.append(session.id)
        return result

    def _private(self) -> JsonPlanStore:
        # 单独存储，回滚旧版程序时也不会把新用户行程放进以前的共享列表。
        return JsonPlanStore(self.path.with_suffix(".private.json"))

    def owner(self, sid: str) -> str:
        record = self._private()._raw().get(sid)
        if record is None:
            return ""
        if not record.get("_device"):
            raise PlanArchiveUnreadable()
        return record["_device"]

    def save(self, session: AgentSession) -> None:
        owner = device.get()
        stored = self.owner(session.id)
        if stored and owner is not None and owner != stored:
            raise PlanNotFoundError(session.id)
        actual = stored or owner
        target = self._private() if actual else self
        target._save(session, actual)

    def _save(self, session: AgentSession, owner: str | None) -> None:
        # 归档共享一份 JSON。网页服务和后台任务同时保存不同方案时，
        # 需要锁住整个读改写过程；仅用临时文件替换会覆盖对方刚保存的记录。
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.with_suffix(self.path.suffix + ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            records = self._raw()
            if session.id in records and records[session.id].get("_device") != (owner or None):
                raise PlanNotFoundError(session.id)
            records[session.id] = session.model_dump(mode="json")
            if owner:
                records[session.id]["_device"] = owner
            self._write_records(records)

    def get(self, session_id: str) -> PlanDetail:
        records = self._read_records()
        if session_id not in records:
            raise PlanNotFoundError(session_id)
        session = AgentSession.model_validate(records[session_id])
        return PlanDetail(
            id=session.id,
            title=self._title(session),
            summary=self._summary(session),
            session=session,
        )

    def recent(self, limit: int | None = 3) -> list[PlanSummary]:
        sessions = [AgentSession.model_validate(record) for record in self._read_records().values()]
        sessions.sort(key=lambda session: session.updated_at, reverse=True)
        return [
            PlanSummary(
                id=session.id,
                title=self._title(session),
                stage=session.stage,
                summary=self._summary(session),
                updated_at=session.updated_at.isoformat(),
                date_range=(
                    session.snapshots[-1].temporal_context.date_range
                    if session.snapshots and session.snapshots[-1].temporal_context
                    else None
                ),
            )
            for session in sessions[:limit]
        ]

    def _read_records(self) -> dict[str, dict]:
        # 后台任务可逐条检查所有行程。请求只能看旧共享记录和自己的私有记录。
        records = self._raw()
        owner = device.get()
        if owner != "":
            for sid, record in self._private()._raw().items():
                if owner is None or record.get("_device") == owner:
                    records[sid] = {k: v for k, v in record.items() if k != "_device"}
        return records

    def _raw(self) -> dict[str, dict]:
        if not self.path.exists():
            return {}
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise PlanArchiveUnreadable() from exc
        # 只有文件尚未创建时才是空归档，损坏的已有文件不能当成首份归档覆盖。
        if not isinstance(payload, dict):
            raise PlanArchiveUnreadable()
        return payload

    def _write_records(self, records: dict[str, dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # 新档案先写到同目录临时文件，再整体替换，读取方不会读到半截 JSON。
        tmp = None
        try:
            with NamedTemporaryFile(mode="w", dir=self.path.parent, encoding="utf-8", delete=False) as stream:
                tmp = Path(stream.name)
                # 一次编码再写，缩短持锁时间。兼容原来的缩进 JSON，仍按原路径加锁并原子替换。
                stream.write(json.dumps(records, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
            os.replace(tmp, self.path)
        finally:
            if tmp:
                tmp.unlink(missing_ok=True)

    @staticmethod
    def _title(session: AgentSession) -> str:
        if session.display_name:
            return session.display_name
        request = session.trip_request
        if request:
            # 编辑后的最终行程可能增减过天数，列表标题与打开后的实际日程保持一致。
            itinerary = session.snapshots[-1].itinerary if session.stage == "completed" and session.snapshots else []
            return f"{request.origin} → {request.destination} {len(itinerary) or request.days} 天"
        # 重新选址中可能还没有完整请求，不能用首次输入的旧目的地作为标题。
        if session.destination_update:
            return session.destination_update.destination or "重新选择目的地"
        first_message = session.messages[0].content if session.messages else session.id
        return first_message[:28]

    @staticmethod
    def _summary(session: AgentSession) -> str:
        if session.awaiting_destination_snapshot:
            return "目的地已更新，等待新行程。"
        if session.snapshots:
            return session.snapshots[-1].summary
        if session.result:
            return session.result.summary
        return session.messages[-1].content if session.messages else ""
