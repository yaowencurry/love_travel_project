"""用户主动开始草稿预览时调用当前模型；旧版离线计算器仅为兼容保留。"""

from fastapi import APIRouter, HTTPException
from travel_agent.model_access import model_access

from . import build_basis
from .semantic import PriorBudget
from .core import PlanBasis, PreviewInput
from travel_agent.travel_context import TravelContextProvider, WeatherContext
from travel_agent.weather import resolve_weather, weather_tool

router = APIRouter(prefix="/api/planning")


class DraftInput(PreviewInput):
    # 旧调用方默认只计算本地规则，新版用户主动预览后才查询天气。
    include_weather: bool = False
    previous_budget: PriorBudget | None = None


class DraftPreview(PlanBasis):
    weather: WeatherContext | None = None
    budget: PriorBudget | None = None


@router.post("/preview", response_model_exclude_none=True, dependencies=[model_access])
async def model_preview(request: DraftInput) -> DraftPreview:
    """所有 HTTP 预览统一走模型；上游不可用时保留草稿，不回退到离线语义。"""
    from .semantic import read_preview, signals, reconcile
    from ..semantic_context import environment

    try:
        reading = await read_preview(request.text, request.previous_budget)
        budget = reconcile(request.text, reading, request.previous_budget)
        result = DraftPreview(signals=signals(request.text, reading), budget=budget)
    except Exception:
        raise HTTPException(503, "暂时无法核对旅行要求，草稿已保留。") from None
    if request.include_weather:
        env = environment(TravelContextProvider(), reading.intent)
        if env.temporal_context.weather_dates:
            result.weather = await resolve_weather(env, [], weather_tool, intent=reading.intent)
    return result


async def preview(request: DraftInput) -> DraftPreview:
    """仅供旧版离线 SDK 调用，未注册为 HTTP 路由。"""
    result = DraftPreview(signals=build_basis([request.text]).signals)
    if request.include_weather:
        env = TravelContextProvider().build(user_message=request.text, request=None)
        if env.temporal_context.weather_dates:
            result.weather = await resolve_weather(env, [request.text], weather_tool)
    return result


from pydantic import BaseModel

from . import registry


class BasisExample(BaseModel):
    """公开的合成输入样例，不包含真实行程或历史会话。"""

    section: str
    title: str
    sample: str


@router.get("/examples")
def examples() -> list[BasisExample]:
    return [
        BasisExample(section=area.label, title=rule.title, sample=rule.sample)
        for area in registry.areas
        for rule in area.rules
        if rule.sample
    ]
