from __future__ import annotations

import json
import os
from pathlib import Path
import re

from travel_agent.model_access import model_access
from travel_agent.ip_city import router as ip_city_router
from travel_agent.browser_identity import browser_scope, enabled as browser_accounts
from travel_agent.source_accounts import router as account_router
from fastapi import Depends, Body, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from travel_agent.deals.api import router as deals_router
from travel_agent.briefing.api import router as briefing_router
from travel_agent.note_import import note_import_router
from travel_agent.adjustment_api import adjustment_router
from travel_agent.agent import AgentService
from travel_agent.weather import weather_tool
from travel_agent.dianping import Dianping
from travel_agent.departure_api import departure_lifespan, departure_router
from travel_agent.departure_service import DepartureService
from travel_agent.coach.context import with_hints
from travel_agent.trip_references import with_research
from travel_agent.coach.user_tools import ToolPlan, ToolRequest, choose_tools
from travel_agent.agent_models import AddMessageRequest, CreateSessionRequest
from travel_agent.config import load_runtime_env
from travel_agent.models import TripRequest
from travel_agent.plan_store import PlanArchiveUnreadable, PlanNotFoundError
from travel_agent.workflow import TravelAgentWorkflow


load_runtime_env()
workflow = TravelAgentWorkflow()
# 仅在线 API 允许缺少本机连接器时调用同一搜索上游；离线 Agent 测试不隐式访问公网。
from travel_agent.research import AgentReachResearchProvider
agent_service = AgentService(research_provider=AgentReachResearchProvider(allow_direct=True))
# 只在服务端装配真实天气。查价和行程预览不持有任何天气密钥。
agent_service.context_builder.weather_provider = weather_tool
# 线上只认当前浏览器的独立授权。开发机沿用原有的显式开关。
if browser_accounts() or os.getenv("TRAVEL_DIANPING_ENABLED") == "1":
    agent_service.context_builder.dianping = Dianping()
# 复查与 Agent 共用当前归档和天气缓存，原始会话始终由 Agent 独占写入。
departure_service = DepartureService(agent_service.plan_store, weather_tool)
app = FastAPI(title="Travel Agent V1", lifespan=departure_lifespan(departure_service),
              dependencies=[Depends(browser_scope)])
app.include_router(account_router)
app.include_router(departure_router(departure_service))
app.include_router(briefing_router)
app.include_router(ip_city_router)
app.include_router(deals_router)
from travel_agent.coach.api import router as coach_router
app.include_router(coach_router)
app.include_router(adjustment_router(agent_service))
app.include_router(note_import_router(agent_service))

app.mount("/static", StaticFiles(directory="web"), name="static")


@app.exception_handler(PlanArchiveUnreadable)
async def unreadable_archive(_request: Request, exc: PlanArchiveUnreadable):
    """暂时无法读写时提示恢复归档，保留文件内容以便修复。"""
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    index_path = Path("web/dist/index.html")
    if not index_path.exists():
        index_path = Path("web/index.html")
    html = index_path.read_text(encoding="utf-8")
    if index_path.parts[-2:] == ("dist", "index.html"):
        html = re.sub(r'(/static/dist/assets/[^"?]+)', r"\1?v=travel-agent-v2", html)
    return html


@app.post("/api/agent/sessions/context", response_model_exclude_unset=True, dependencies=[model_access])
async def plan_user_tools(request: ToolRequest) -> ToolPlan:
    """预处理不创建行程。仅返回模型选择，实际读取在当前浏览器中执行。"""
    try:
        return await choose_tools(request)
    except Exception:
        raise HTTPException(503, "未能选择旅行资料，本次可仅按输入规划。") from None


@app.get("/api/map/origin-cities")
def origin_cities() -> dict[str, tuple[float, float]]:
    """只下发公开的参考点。坐标匹配在浏览器完成，服务端不接收用户经纬度。"""
    from travel_agent.weather_provider import POINTS
    return POINTS


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/plans/recent")
def recent_plans():
    return agent_service.plan_store.recent(limit=3)


@app.get("/api/plans")
def list_plan_summaries():
    """仅提供归档摘要供本机筛选；完整对话和行程在点选后加载。"""
    return agent_service.plan_store.recent(limit=None)


@app.post("/api/plans/search")
def search_itineraries(query: str = Body(embed=True, min_length=1, max_length=120)) -> list[str]:
    """检索词放在请求体内，避免将车次及地点写入访问日志的 URL。"""
    return agent_service.plan_store.search_itineraries(query)


@app.get("/api/plans/{session_id}")
def get_plan(session_id: str):
    try:
        return agent_service.plan_store.get(session_id)
    except PlanNotFoundError as exc:
        raise HTTPException(status_code=404, detail="计划不存在。") from exc


@app.post("/api/agent/sessions", dependencies=[model_access])
async def create_agent_session(request: CreateSessionRequest):
    try:
        with with_hints(request.travel_hints), with_research(request.research_scope):
            if request.origin_hint:
                return await agent_service.create_session(request.message, origin_hint=request.origin_hint)
            return await agent_service.create_session(request.message)
    except PlanArchiveUnreadable:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/agent/sessions/{session_id}")
def get_agent_session(session_id: str):
    try:
        return agent_service.get_session(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/agent/sessions/{session_id}/pause/{message_id}")
async def pause_planning(session_id: str, message_id: str, token: str | None = None):
    """暂停当前任务，控制事件通过原订阅同步到各个标签页。"""
    try:
        return agent_service.pause_planning(session_id, message_id, token)
    except KeyError as exc:
        raise HTTPException(404, "找不到这份行程") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/api/agent/sessions/{session_id}/resume/{token}")
async def resume_planning(session_id: str, token: str):
    """只消费当前暂停令牌。原请求上下文仍在任务里，不重新接收模型密钥。"""
    try:
        return agent_service.resume_planning(session_id, token)
    except KeyError as exc:
        raise HTTPException(404, "找不到这份行程") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/api/agent/sessions/{session_id}/retry/{token}")
async def retry_model_step(session_id: str, token: str):
    # 当前模型请求的短期令牌由 SSE 下发，前端无需重发旅行要求或重新建任务。
    if not agent_service.model_runner.retry(session_id, token):
        raise HTTPException(409, "当前步骤已结束或正在重试。")
    return {"accepted": True}


@app.post("/api/agent/sessions/{session_id}/messages", dependencies=[model_access])
async def add_agent_message(session_id: str, request: AddMessageRequest):
    try:
        with with_hints(request.travel_hints), with_research(request.research_scope):
            return await agent_service.add_message(
                session_id,
                message=request.message,
                action=request.action,
                decision_id=request.decision_id,
            )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except PlanArchiveUnreadable:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/agent/sessions/{session_id}/events")
async def stream_agent_events(session_id: str, replay: bool = False):
    try:
        session = agent_service.get_session(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    async def events():
        if replay:
            for event in session.events:
                payload = event.model_dump(mode="json")
                yield f"event: {event.event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
            return
        async for event in agent_service.subscribe(session_id):
            payload = event.model_dump(mode="json")
            yield f"event: {event.event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


@app.post("/api/trips/plan")
async def plan_trip(request: TripRequest):
    return await workflow.run(request)


@app.post("/api/trips/stream")
async def stream_trip(request: TripRequest):
    result = await workflow.run(request)

    async def events():
        for event in result.events:
            yield f"data: {event.model_dump_json()}\n\n"
        yield f"data: {json.dumps({'stage': result.stage, 'summary': result.summary}, ensure_ascii=False)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")
