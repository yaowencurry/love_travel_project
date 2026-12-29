"""提供自动改排结果和开关。查询保持只读，前端不需要一直开着。"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress
from typing import Literal

from fastapi import APIRouter, FastAPI, HTTPException
from pydantic import BaseModel, ValidationError

from .departure_policy import DepartureReport
from .departure_service import Action, DepartureService
from .plan_store import PlanNotFoundError


class Command(BaseModel):
    action: Literal["pause", "resume", "run"]


def departure_lifespan(service: DepartureService):
    """服务退出时回收唯一的复查任务，不留下独立进程或额外端口。"""
    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        task = asyncio.create_task(service.run(), name="departure-weather")
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
    return lifespan


def departure_router(service: DepartureService) -> APIRouter:
    router = APIRouter(prefix="/api/plans")

    async def handle(sid: str, action: Action) -> DepartureReport | None:
        try:
            return await service.check(sid, action)
        except PlanNotFoundError:
            raise HTTPException(404, "行程不存在")
        except (ValidationError, OSError):
            raise HTTPException(503, "暂时无法读取复查记录，请稍后重试")

    @router.get("/{sid}/departure")
    async def read(sid: str) -> DepartureReport | None:
        return await handle(sid, "read")

    @router.post("/{sid}/departure")
    async def change(sid: str, command: Command) -> DepartureReport | None:
        return await handle(sid, command.action)

    return router
