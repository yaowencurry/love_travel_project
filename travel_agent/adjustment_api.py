"""供真实前端及历史方案复用的修改接口。版本冲突时拒绝覆盖较新的保存。"""
from travel_agent import activity_order
from typing import Literal
from datetime import datetime, timezone
from uuid import UUID, uuid5, NAMESPACE_URL
from pydantic import BaseModel
import httpx
from travel_agent import amap, meal_budget
from fastapi.responses import HTMLResponse
from travel_agent.itinerary_export import render_itinerary
from travel_agent.model_access import model_access
from fastapi import APIRouter, HTTPException, Query
from travel_agent import plan_adjustments as plans
from travel_agent.plan_store import PlanNotFoundError


class CopyRequest(BaseModel):
    """每次复制意图有独立标识；重试同一请求只打开先前创建的副本。"""
    request_id: UUID
    version: datetime


def adjustment_router(service):
    router = APIRouter()

    @router.get("/api/map/restaurants", response_model=list[meal_budget.RestaurantPrice])
    async def restaurant_prices(q: str = Query(min_length=1, max_length=160)):
        try:
            return await meal_budget.restaurants(q)
        except (ValueError, httpx.HTTPError, KeyError):
            raise HTTPException(503, "暂时无法获取高德餐饮参考价。")

    @router.get("/api/map/places")
    async def search(q: str = Query(min_length=1, max_length=160)):
        try:
            return await plans.places(q)
        except plans.CoordinateInputError as exc:
            raise HTTPException(422, str(exc)) from exc
        except (httpx.HTTPError, KeyError, ValueError, IndexError):
            raise HTTPException(503, "地图地点查询暂不可用，请稍后重试。")

    @router.post("/api/map/nearby", response_model=list[plans.Place])
    async def nearby(center: plans.Place, category: Literal["停车场", "充电站"]):
        try:
            return await amap.nearby(center, category)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        except (httpx.HTTPError, KeyError, IndexError):
            raise HTTPException(503, "周边地点查询暂不可用。")

    @router.post("/api/map/charging", response_model=list[plans.ChargingStop])
    async def charging(req: plans.DriveRequest):
        from travel_agent.charging import compare
        try:
            return await compare(req)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        except (httpx.HTTPError, KeyError, IndexError):
            raise HTTPException(503, "高德沿途查询暂不可用，请重试。")

    @router.post("/api/map/drive")
    async def route(req: plans.DriveRequest):
        try:
            return await plans.drive(req.start, req.end)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        except (httpx.HTTPError, KeyError, IndexError):
            raise HTTPException(503, "车程服务暂不可用，请稍后重试。")

    def archived(sid):
        try:
            return service.plan_store.get(sid).session
        except PlanNotFoundError:
            raise HTTPException(404, "计划不存在。")

    @router.post("/api/plans/{sid}/copy", status_code=201)
    async def copy_plan(sid: str, body: CopyRequest):
        original = archived(sid)
        # 不同浏览器复制同一份旧行程时，幂等键也按设备隔离。
        from .browser_identity import device
        prefix = (device.get() + "/") if device.get() else ""
        new_id = "agent_" + uuid5(NAMESPACE_URL, f"travel-notes/{prefix}{sid}/{body.request_id}").hex
        try:
            return {"id": service.plan_store.get(new_id).id}
        except PlanNotFoundError:
            pass
        if original.stage != "completed" or not original.snapshots or original.updated_at != body.version:
            raise HTTPException(409, "请打开最新的已完成行程后再复制。")
        # 复制当前方案及相关业务数据；原任务的对话、执行日志、撤销记录只属于原会话。
        now = datetime.now(timezone.utc)
        clone = original.model_copy(deep=True)
        clone.id = new_id
        clone.created_at = clone.updated_at = now
        name = original.display_name or (original.trip_request.destination if original.trip_request else "我的行程")
        clone.display_name = name[:116] + "（副本）"
        clone.messages, clone.events, clone.answered_decisions = [], [], {}
        # 新方案沿用计划预算，原行程的实付流水只留在原归档。
        clone.actual_expenses = []
        # 复用清单内容，打包进度属于原旅行。
        clone.packed_items = []
        clone.undo_move = clone.pending_decision = None
        clone.snapshots = clone.snapshots[-1:]
        if clone.result:
            clone.result.session_id = new_id
        service.plan_store.save(clone)
        return {"id": new_id}

    @router.get("/api/plans/{sid}/export", response_class=HTMLResponse)
    async def export_plan(sid: str, include_budget: bool = True):
        # 每次下载都重新读取归档，以便导出刚保存的活动和预算。
        session = archived(sid)
        if session.stage != "completed" or not session.snapshots:
            raise HTTPException(409, "请先完成行程。")
        # 默认下载保持原文件名，同行版使用不同前缀，方便转发前辨认。
        prefix = "itinerary" if include_budget else "itinerary-no-budget"
        return HTMLResponse(render_itinerary(session, include_budget=include_budget), headers={
            "Content-Disposition": f'attachment; filename="{prefix}-{session.id}.html"',
            "Cache-Control": "no-store",
        })

    @router.get("/api/plans/{sid}/costs")
    async def costs(sid: str):
        session = archived(sid)
        if not session.snapshots:
            raise HTTPException(409, "当前还没有可核算的方案。")
        return plans.budget_rows(session)

    @router.post("/api/plans/{sid}/slot-suggestion", dependencies=[model_access])
    async def suggest(sid: str, req: plans.Suggestion):
        session = archived(sid)
        if session.stage != "completed":
            raise HTTPException(409, "请先完成方案。")
        try:
            return {"text": await plans.suggest_slot(session, req)}
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        except Exception:
            raise HTTPException(503, "模型暂时无法生成建议，仍可手动调整时段。")

    @router.post("/api/plans/{sid}/activity-order", response_model=list[activity_order.OrderedActivity])
    async def preview_order(sid: str, move: activity_order.Move):
        session = archived(sid)
        if session.stage != "completed" or not session.snapshots:
            raise HTTPException(409, "请先完成行程。")
        try:
            return activity_order.preview(session, move)
        except ValueError as exc:
            raise HTTPException(422, str(exc))

    @router.patch("/api/plans/{sid}/adjustments")
    async def adjust(sid: str, patch: plans.Adjustment):
        # 单进程本地服务内，读取、版本校验、保存之间无异步切换。
        session = archived(sid)
        if session.stage != "completed" or patch.version != session.updated_at:
            raise HTTPException(409, "方案已更新或尚未完成，请刷新后重试。")
        try:
            plans.apply_adjustment(session, patch)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        service.plan_store.save(session)
        if sid in service.sessions:
            service.sessions[sid] = session
        return session

    return router
