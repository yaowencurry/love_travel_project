"""出发前后台复查。线上为单进程，按会话串行计算，重启后从独立文件恢复检查时间。"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Callable, Literal

from pydantic import BaseModel

from .agent_models import AgentSession
from .departure_policy import BEIJING, DepartureReport, departure_time, next_check, replan
from .plan_store import JsonPlanStore
from .travel_context import DateRange, TravelContextProvider, TravelEnvironmentContext
from .weather import permitted, resolve_weather
from .weather_provider import OpenMeteo

logger = logging.getLogger(__name__)
Action = Literal["read", "run", "pause", "resume", "scheduled"]


class SavedReport(BaseModel):
    # 只有版本完全匹配，才能把改排应用于视图。暂停开关跨行程编辑保留。
    version: datetime
    report: DepartureReport


class ReportFiles:
    """与原行程归档分离。文件名使用摘要，原子替换且默认仅服务账号可读写。"""
    def __init__(self, archive: Path):
        self.directory = archive.parent / (archive.stem + "_departures")

    def path(self, sid: str) -> Path:
        return self.directory / (sha256(sid.encode()).hexdigest() + ".json")

    def load(self, sid: str) -> SavedReport | None:
        try:
            return SavedReport.model_validate_json(self.path(sid).read_bytes())
        except FileNotFoundError:
            return None

    def save(self, session: AgentSession, report: DepartureReport) -> None:
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        data = SavedReport(version=session.updated_at, report=report)
        with NamedTemporaryFile(dir=self.directory, delete=False) as stream:
            temp = Path(stream.name)
            try:
                stream.write(data.model_dump_json().encode())
                stream.flush()
                temp.replace(self.path(session.id))
            finally:
                temp.unlink(missing_ok=True)


def schedule(session: AgentSession) -> DateRange | None:
    """缺少行程或明确日期时不安排复查，禁止用会话创建日期补全。"""
    if not session.snapshots or not session.snapshots[-1].itinerary:
        return None
    temporal = session.snapshots[-1].temporal_context
    return temporal.date_range if temporal else None


def _context(session: AgentSession, dates: DateRange, now: datetime) -> TravelEnvironmentContext:
    """使用最初给出的日期范围与时段，不重新解析对话中出现过的相对日期。"""
    source = TravelContextProvider(now_provider=lambda: now)
    env = source.build(user_message="", request=session.trip_request)
    env.temporal_context.date_range = dates
    env.weather_context.date_range = dates
    previous = session.snapshots[-1].weather_context
    if previous and previous.destination and not session.trip_request:
        env.weather_context.destination = previous.destination
    return env


class DepartureService:
    def __init__(self, store: JsonPlanStore, provider: OpenMeteo,
                 clock: Callable[[], datetime] = lambda: datetime.now(BEIJING)):
        self.store, self.provider, self.clock = store, provider, clock
        self.files = ReportFiles(store.path)
        self.locks = [asyncio.Lock() for _ in range(32)]

    async def check(self, sid: str, action: Action = "read") -> DepartureReport | None:
        """页面读取不触发外部请求。定时、手动和开关操作共用同一版本校验。"""
        async with self.locks[hash(sid) % len(self.locks)]:
            session = (await asyncio.to_thread(self.store.get, sid)).session
            dates = schedule(session)
            if not dates:
                return None
            now = self.clock()
            departure = departure_time(session, dates)
            saved = self.files.load(sid)
            history = [m.content for m in session.messages if m.role == "user"]
            previous = session.snapshots[-1].weather_context
            # 历史版本未授权过天气查询时需要用户主动启用，明确禁止联网时连手动刷新也不放行。
            enabled = saved.report.enabled if saved else bool(previous and (previous.route or previous.days))
            if not (session.intent.access.weather if session.intent else permitted(history)):
                return DepartureReport(enabled=False, status="blocked", departure=departure)
            if action == "pause":
                report = DepartureReport(enabled=False, status="paused", departure=departure)
                self.files.save(session, report)
                return report
            if not enabled and action != "resume":
                return DepartureReport(enabled=False, status="paused", departure=departure)
            report = DepartureReport(enabled=True, status="scheduled", departure=departure,
                                     next_check=max(now, departure - timedelta(hours=72)))
            if saved and saved.version == session.updated_at and enabled:
                report = saved.report
            if now >= departure:
                return report.model_copy(update={"status": "ended", "next_check": None})
            due = report.next_check is not None and report.next_check <= now
            if action == "read" or (action != "run" and not due):
                if action == "resume":
                    self.files.save(session, report)
                return report
            # 同一时刻的多次手工点击复用结果，天气适配器还会按城市共享短期缓存。
            if report.checked_at and now - report.checked_at < timedelta(minutes=1):
                return report
            return await self._refresh(session, history, dates, now, departure)

    async def _refresh(self, session: AgentSession, history: list[str], dates: DateRange,
                       now: datetime, departure: datetime) -> DepartureReport | None:
        snapshot = session.snapshots[-1]
        original = snapshot.weather_context
        # 复用确认过的路线。旧归档没有 route，仍可从历史消息和每日标题恢复。
        route = original.route if original and original.date_range == dates and len(set(original.route)) > 1 and all(original.route) else None
        weather = await resolve_weather(_context(session, dates, now), history, self.provider,
                                        titles={d.day: d.title for d in snapshot.itinerary}, fixed_route=route, intent=session.intent)
        current = (await asyncio.to_thread(self.store.get, session.id)).session
        if current.updated_at != session.updated_at or self.clock() >= departure:
            # 取预报期间用户可能改期、撤回联网许可或更换城市，丢弃过期结果。
            return None
        status = "unavailable" if not weather.days else "partial" if weather.missing_dates else "ready"
        report = DepartureReport(enabled=True, status=status, departure=departure, checked_at=now,
                                 next_check=next_check(now, departure, retry=status != "ready"),
                                 weather=weather, revision=replan(session, weather, history))
        self.files.save(session, report)
        return report

    async def scan(self) -> None:
        """只对临近出发的计划加载详情。一个城市或一份旧记录失败不阻塞其他行程。"""
        today = self.clock().date()
        for summary in await asyncio.to_thread(self.store.recent, None):
            if not summary.date_range or not today <= summary.date_range.start <= today + timedelta(days=3):
                continue
            try:
                await self.check(summary.id, "scheduled")
            except Exception as exc:
                # 记录类型即可，日志中不保存任何用户对话、行程或请求地址。
                logger.warning("天气复查跳过单条行程 %s", type(exc).__name__)

    async def run(self) -> None:
        """仅在 API 进程存活时运行。启动后尽快补查错过的窗口，停止时由 lifespan 取消。"""
        await asyncio.sleep(5)
        while True:
            try:
                await self.scan()
            except Exception as exc:
                logger.warning("天气复查暂不可用 %s", type(exc).__name__)
            await asyncio.sleep(300)
