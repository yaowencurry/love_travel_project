from __future__ import annotations

from datetime import datetime
import re

from pydantic import BaseModel, Field

from travel_agent.models import QuoteOption, TripRequest


class DestinationContext(BaseModel):
    poi_name: str
    city: str
    origin: str
    trip_type: str
    transport_suggestion: str
    # 规则命中并没有概率分数。旧记录提供的值仍然允许回读。
    confidence: float | None = Field(default=None, ge=0, le=1)
    constraint_completeness: str


class DomainKnowledge(BaseModel):
    poi_name: str
    region: str
    recommended_duration: str
    tips: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    lodging_suggestions: list[str] = Field(default_factory=list)
    pricing_note: str = "仅提供目的地知识，不提供实时价格、库存或预订承诺。"
    # 读取静态知识的时刻不能冒充资料的实际更新时间。
    updated_at: datetime | None = None


class CandidatePlan(BaseModel):
    id: str
    title: str
    strategy: str
    estimated_total_cny: int
    tradeoff: str
    summary: str


class PlanEvaluation(BaseModel):
    recommended_plan_id: str
    budget_status: str
    budget_gap_cny: int
    total_estimate_cny: int
    scores: dict[str, dict[str, int | str]]
    recommendation_reason: str
    risks: list[str] = Field(default_factory=list)


class DestinationResolver:
    def resolve(self, *, request: TripRequest | None, user_text: str) -> DestinationContext | None:
        text = f"{request.origin if request else ''} {request.destination if request else ''} {user_text}"
        if not self._looks_like_hello_kitty(text):
            return None
        origin = self._origin_from_text(user_text) or (request.origin if request else "")
        return DestinationContext(
            poi_name="安吉 Hello Kitty 乐园",
            city="湖州安吉",
            origin=origin,
            trip_type="亲子周边短途" if "两大一小" in text or "亲子" in text else "主题乐园",
            transport_suggestion="根据实际出发地比较公共交通和自驾的换乘及耗时。",
            constraint_completeness="已识别目的地，同行人、交通和预算以用户提供的信息为准。",
        )

    def request_from_text(self, user_text: str) -> TripRequest | None:
        if not self._looks_like_hello_kitty(user_text):
            return None
        budget_match = re.search(r"预算\s*(\d+)", user_text)
        # 仅信息完整时才能提前生成结构化请求，避免给未指定的用户套用某个家庭的资料。
        from .trip_duration import trip_duration_days
        origin = self._origin_from_text(user_text)
        days = trip_duration_days(user_text)
        if not (origin and days and "两大一小" in user_text and budget_match and int(budget_match[1]) > 0):
            return None
        return TripRequest(origin=origin, destination="安吉 Hello Kitty 乐园", days=days, travelers=3,
                           budget_cny=int(budget_match[1]), interests=["亲子", "主题乐园"])

    def request_with_context(self, request: TripRequest, context: DestinationContext | None) -> TripRequest:
        if context is None:
            return request
        interests = list(dict.fromkeys([*request.interests, "主题乐园"]))
        return request.model_copy(
            update={
                "origin": context.origin or request.origin,
                "destination": context.poi_name,
                "interests": interests,
            }
        )

    @staticmethod
    def _looks_like_hello_kitty(text: str) -> bool:
        normalized = text.lower()
        return ("hello kitty" in normalized or "hellokitty" in normalized or "凯蒂" in text) and "乐园" in text

    @staticmethod
    def _origin_from_text(text: str) -> str | None:
        if "富阳出发" in text:
            return "杭州富阳"
        match = re.search(r"([\u4e00-\u9fa5A-Za-z]{2,12})出发", text)
        return match.group(1) if match else None


class TravelDomainKnowledgeProvider:
    def lookup(self, context: DestinationContext | None) -> DomainKnowledge | None:
        if context is None or context.poi_name != "安吉 Hello Kitty 乐园":
            return None
        return DomainKnowledge(
            poi_name="安吉 Hello Kitty 乐园",
            region="浙江湖州安吉，主题乐园位于安吉县递铺街道周边。",
            recommended_duration="乐园建议安排 1 天；两天一晚适合搭配抵达休整、亲子酒店或安吉轻量周边。",
            tips=[
                "第一天下午入住或周边轻松活动，第二天整天留给乐园更稳。",
                "低预算下优先保留门票和基础住宿，减少额外景点。",
            ],
            risks=[
                "儿童身高会影响门票价格和可玩项目，需确认身高档位。",
                "周末和节假日排队风险较高，热门项目建议早入园。",
                "自驾需预留油费、过路费和停车费估算空间。",
            ],
            lodging_suggestions=[
                "预算优先：递铺镇或安吉县城基础亲子房。",
                "轻松优先：乐园周边亲子酒店或民宿，减少第二天通勤。",
                "体验优先：主题或度假型酒店，费用以实际查询为准。",
            ],
        )


class CandidatePlanFactory:
    def build(
        self,
        request: TripRequest,
        quotes: dict[str, list[QuoteOption]],
        knowledge: DomainKnowledge | None,
    ) -> list[CandidatePlan]:
        # 只比较供应商实际返回的组合。没有覆盖所需类别时，不能把局部价格当作全程预算。
        from .models import verified_quotes
        required = ["transport_options", "attraction_options"]
        if request.days > 1:
            required.append("hotel_options")
        groups = [verified_quotes(quotes.get(key, [])) for key in required]
        if not all(groups):
            return []
        selected = [min(items, key=lambda q: q.price_cny) for items in groups]
        return [CandidatePlan(
            id="budget", title="已查最低价组合", strategy="按各类已查报价选取最低价",
            estimated_total_cny=sum(option.price_cny for option in selected),
            tradeoff="只计算列出的项目，餐饮及其他未报价费用另计。",
            summary="、".join(option.name for option in selected),
        )]


class PlanEvaluator:
    def evaluate(self, request: TripRequest, candidates: list[CandidatePlan],
                 knowledge: DomainKnowledge | None) -> PlanEvaluation | None:
        """只计算可复核的报价差额，未测量的舒适度、路线或风险不生成分数。"""
        if not candidates or request.budget_cny is None:
            return None
        best = min(candidates, key=lambda item: item.estimated_total_cny)
        gap = max(best.estimated_total_cny - request.budget_cny, 0)
        return PlanEvaluation(
            recommended_plan_id=best.id, budget_status="over_budget" if gap else "within_budget",
            budget_gap_cny=gap, total_estimate_cny=best.estimated_total_cny, scores={},
            recommendation_reason=f"已查项目合计 {best.estimated_total_cny} 元，未报价项目另计。",
            risks=knowledge.risks if knowledge else [],
        )
