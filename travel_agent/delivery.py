"""行程交付与订单授权分开。纯生成路径没有预订工具，也不会推断用户选了默认报价。"""
from __future__ import annotations

from .agent_models import AgentSnapshot, ModelDecision
from .agent_loop import PlanningPaused
from . import review_questions as review
from .models import (AgentEvent, BudgetSummary, ItineraryPlan, MockBooking, QuoteOption,
                     TravelerProfile, TripPlanResult, TripRequest, TripSession)


def validate_delivery(decision: ModelDecision, request: TripRequest | None, previous: AgentSnapshot | None) -> None:
    """缺需求或天数不全时退回补充，禁止把半份草案作为最终行程交付。"""
    if decision.stage != "final_confirmation":
        return
    request = decision.extracted_request or request
    if not request:
        raise PlanningPaused([review.INCOMPLETE])
    from .destination_intent import is_area
    if is_area(request.destination):
        raise PlanningPaused([review.INCOMPLETE])
    days = decision.itinerary or (previous.itinerary if previous else [])
    # 增量交付同样不能沿用历史占位稿。
    from .visit_quality import empty_outline
    if not decision.itinerary and empty_outline(days):
        raise PlanningPaused([review.NO_VISIT])
    if sorted(d.day for d in days) != list(range(1, request.days + 1)):
        raise PlanningPaused([review.COVERAGE], expected_days=request.days)


def build_delivery(latest: AgentSnapshot, request: TripRequest, quotes: list[QuoteOption],
                   bookings: list[MockBooking]) -> tuple[AgentSnapshot, TripPlanResult]:
    """保留模型的行程摘要。无报价时不向旅行者显示虚构的零元总价。"""
    budget = BudgetSummary.from_quotes(quotes, request.budget_cny)
    summary = latest.summary
    if bookings:
        summary = f"方案已确认，已选报价合计 {budget.total_cny} 元，已生成 {len(bookings)} 个 mock 订单。"
    final = latest.model_copy(update={"stage": "completed", "bookings": bookings, "summary": summary})
    result = TripPlanResult(
        session_id=TripSession(request=request).id, stage="completed", requires_confirmation=False,
        travel_services=latest.travel_services,
        profile=TravelerProfile(travelers=request.travelers, interests=request.interests),
        itinerary=ItineraryPlan(destination=request.destination, days=latest.itinerary),
        transport_options=latest.transport_options, hotel_options=latest.hotel_options,
        attraction_options=latest.attraction_options,
        budget=budget,
        bookings=bookings, events=[AgentEvent(stage="completed", message=summary)], summary=summary,
    )
    return final, result
