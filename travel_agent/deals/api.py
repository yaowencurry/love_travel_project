"""手动查询和对话共用同一只读服务。"""

from datetime import date

from fastapi import APIRouter, HTTPException

from . import catalog
from .client import QuoteUnavailable, SearchError, provider
from .flight_links import FlightAlternative, flight_alternative
from .compare import Board, Review, Spec, View
from .models import Results, Search

router = APIRouter(prefix="/api/planning")


@router.post("/deals", response_model=Results | FlightAlternative)
async def lookup(query: Search, refresh: bool = False) -> Results | FlightAlternative:
    """无凭据搜索，失败不混入本地估价。"""
    if query.start < date.today():
        raise HTTPException(422, "日期已过，请重新选择。")
    try:
        return await provider.search(query, refresh)
    except QuoteUnavailable as exc:
        # 用户自行决定是否去外站继续查。无报价时不伪造库存或将搜索链接作为商品。
        if query.kind == "flight":
            return flight_alternative(query, str(exc))
        raise HTTPException(503, str(exc)) from None
    except SearchError as exc:
        raise HTTPException(503, str(exc)) from None


@router.get("/deals", response_model=list[Spec])
def options() -> list[Spec]:
    """只返回描述，业务规则留在领域层。"""
    return [r.spec for r in catalog.rules]


@router.post("/deals/review", response_model=View)
def review(request: Review) -> View:
    """无网络调用、无持久化的条件组合；前端可以删除任一项并重算。"""
    try:
        return Board(request).run(catalog.rules)
    except (ValueError, ArithmeticError, IndexError, StopIteration) as exc:
        msg = str(exc)
        raise HTTPException(
            422, msg if msg and not msg[0].isascii() else "数据不足，请核对条件。"
        ) from None
