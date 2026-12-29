from __future__ import annotations

from datetime import datetime, timezone
from .trip_references import TravelReferences
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator


Stage = Literal[
    "collect_requirements",
    "generate_itinerary",
    "quote_transport",
    "quote_hotels",
    "quote_attractions",
    "optimize_budget",
    "awaiting_confirmation",
    "mock_booking",
    "completed",
]


class TravelerProfile(BaseModel):
    travelers: int = Field(default=1, ge=1, le=20)
    interests: list[str] = Field(default_factory=list)
    pace: Literal["relaxed", "balanced", "intensive"] = "balanced"


class TripRequest(BaseModel):
    origin: str = Field(min_length=1)
    destination: str = Field(min_length=1)
    days: int = Field(ge=1, le=30)
    travelers: int = Field(default=1, ge=1, le=20)
    # 缺省表示未设上限。没有用户依据时，不能把平台推荐值写成预算。
    budget_cny: int | None = Field(default=None, ge=1)
    interests: list[str] = Field(default_factory=list)
    confirmed: bool = False

    @field_validator("origin", "destination")
    @classmethod
    def strip_city(cls, value: str) -> str:
        return value.strip()


class TripSession(BaseModel):
    id: str = Field(default_factory=lambda: f"trip_{uuid4().hex[:12]}")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    request: TripRequest


class NoteCitation(BaseModel):
    # 模型只选择笔记和逐字引文，原文链接必须经服务端验证后回填。
    note_id: str
    quote: str
    # 历史行程只有日期。新行程在具体时段展示来源，全天通用的条件仍可省略时段。
    period: Literal["morning", "afternoon", "evening"] | None = None
    url: str = ""


class OvernightStay(BaseModel):
    """晚间落脚区域与推荐理由。酒店名只从该晚关联的真实报价取，不让模型填写。"""
    area: str = Field(min_length=1, description="当晚的城市及建议住宿片区，不含酒店名、价格和预订状态")
    reason: str = Field(default="", description="结合当日收尾和次日出发地点简述选址理由")
    hotel_quote_id: str | None = Field(default=None, description="仅限本次已查到且该晚适用的酒店报价 ID")


class DayPlan(BaseModel):
    # 多城旅行按夜保存，不能把整趟的酒店候选复制到每天。旧归档缺省为空。
    overnight: OvernightStay | None = None
    # 小红书引文按天保存；局部修改后需提示引文属于原方案，避免给新活动背书。
    revised_periods: list[Literal["morning", "afternoon", "evening"]] = Field(default_factory=list)
    citations: list[NoteCitation] = Field(default_factory=list)
    day: int
    title: str
    morning: str
    afternoon: str
    evening: str


class ItineraryPlan(BaseModel):
    destination: str
    days: list[DayPlan]


class QuoteOption(BaseModel):
    id: str
    kind: Literal["transport", "hotel", "attraction"]
    name: str
    provider: str
    price_cny: int = Field(ge=0)
    refundable: bool = True
    requires_confirmation: bool = False
    metadata: dict[str, str | int | bool] = Field(default_factory=dict)


def verified_quotes(items: list[QuoteOption]) -> list[QuoteOption]:
    """读取旧档时排除已知模板估价，兼容真实供应商的历史报价。"""
    return [q for q in items if q.provider != "hotel_price_research_provider"
            and not q.metadata.get("is_estimate") and not q.id.startswith("hotel_anji_")]


class BudgetSummary(BaseModel):
    # 无已选报价时总价未知，真实的零元报价仍能和缺价区分。
    total_cny: int | None = Field(ge=0)
    budget_cny: int | None = Field(ge=1)
    status: Literal["within_budget", "over_budget", "unverified"]
    savings_hint: str | None = None

    @classmethod
    def from_quotes(cls, quotes: list[QuoteOption], budget: int | None) -> "BudgetSummary":
        """主对话与旧版工作流共用价格口径，禁止空集合求和后显示预算充足。"""
        if not quotes:
            return cls(total_cny=None, budget_cny=budget, status="unverified", savings_hint="暂无已选报价，费用待核实。")
        total = sum(q.price_cny for q in quotes)
        if budget is None:
            return cls(total_cny=total, budget_cny=None, status="unverified", savings_hint="未设置总预算。")
        return cls(total_cny=total, budget_cny=budget,
                   status="over_budget" if total > budget else "within_budget",
                   savings_hint="已选报价超出预算，请调整方案。" if total > budget else None)


class MockBooking(BaseModel):
    id: str = Field(default_factory=lambda: f"mock_{uuid4().hex[:10]}")
    quote_id: str
    kind: Literal["transport", "hotel", "attraction"]
    status: Literal["mock_confirmed", "blocked"]
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    note: str


class AgentEvent(BaseModel):
    stage: Stage
    message: str
    skill: str | None = None
    tool: str | None = None


class TripPlanResult(BaseModel):
    travel_services: TravelReferences | None = None
    _prices = field_validator("hotel_options", "transport_options", "attraction_options")(verified_quotes)
    session_id: str
    stage: Stage
    requires_confirmation: bool
    profile: TravelerProfile
    itinerary: ItineraryPlan
    transport_options: list[QuoteOption]
    hotel_options: list[QuoteOption]
    attraction_options: list[QuoteOption]
    budget: BudgetSummary
    bookings: list[MockBooking]
    events: list[AgentEvent]
    summary: str

