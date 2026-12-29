"""在回复发布前执行有依据的检查。发生冲突时丢弃来源不明的声明和对应建议。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from travel_agent.agent_models import AgentSession, ModelDecision
from travel_agent.coach.context import current_hints
from travel_agent.deals.compare import money
from travel_agent.deals.models import Offer, Results

from .models import Check
from ..run_metrics import count


@dataclass
class Review:
    session: AgentSession
    decision: ModelDecision
    results: Results | None
    checks: list[Check] = field(default_factory=list)
    correction: str = ""

    @property
    def text(self) -> str:
        """保留原文供各项检查独立评估，避免前一项纠正掩盖其他问题。"""
        return self.decision.message

    @property
    def request(self) -> str:
        return next((m.content for m in reversed(self.session.messages) if m.role == "user"), "")

    @property
    def offers(self) -> list[Offer]:
        hints = current_hints.get()
        ignored = set(hints.avoid) if hints else set()
        return (
            [
                o
                for o in self.results.offers
                if o.title not in ignored
                and not o.mismatch
                and o.total is not None
                and o.availability.upper() not in {"UNAVAILABLE", "SOLD_OUT", "售罄"}
                and (o.kind != "hotel" or o.availability in {"AVAILABLE", "QUOTED"})
            ]
            if self.results
            else []
        )

    def verified_summary(self) -> str:
        """只展示对应的商品口径，不把单人起价、缓存或未知库存当作实付承诺。"""
        if not self.results or not self.offers:
            return "缺少能核实的报价，请先核对查询条件。"
        q = self.results.query
        label = "上次查询" if self.results.cached else "本次查询"
        rows = sorted(self.offers, key=lambda o: o.total)[:3]

        def describe(o: Offer) -> str:
            # 交通纠正后保留真实的站点、航站楼和跨日时刻，避免用户还需找回原始错误消息。
            label = f"{o.title} {money(o.total)}（{o.basis}）"
            if o.kind == "hotel":
                # 纠正错价时保留同一候选的供应商事实。查询人数只描述请求，不证明同房条件。
                if self.session.intent and self.session.intent.hotel_required:
                    evidence = "、".join(o.labels[:8]) or "未返回设施或房型标签"
                    return f"{label}，来源标注「{evidence}」"
                return label
            start = " ".join(filter(None, [o.departure, o.terminal if o.kind == "flight" else "", o.leave]))
            end = " ".join(
                filter(None, [o.arrival, o.arrival_terminal if o.kind == "flight" else "", o.reach])
            )
            return f"{label} {start} → {end}" if start and end else label

        prices = "；".join(describe(o) for o in rows)
        dates = str(q.start) + (f" 至 {q.end}" if q.end else "")
        qualification = ""
        if q.kind == "hotel" and self.session.intent and self.session.intent.hotel_required:
            qualification = "以上是查询结果，不能仅凭人数和价格确认房型、可住人数或设施符合要求，暂不作推荐。"
        if q.kind == "hotel" and q.ages:
            # 只回显供应商原价。即便来源接受查询人数，也不能替酒店承诺同住或儿童收费政策。
            from ..deals.hotel_request import stay_summary
            return (f"{label}的 {self.results.source} 参考价，{stay_summary(q)}。\n{prices}。\n"
                    "房型、儿童同住政策和额外费用尚待酒店确认，暂不作入住推荐。价格与库存请在预订前复核。")
        return f"{label}的 {self.results.source} 参考价如下。{q.destination}，{dates}，{q.adults} 位成人。\n{prices}。\n{qualification}价格与库存请在商品页复核，尚未预订。"

    def add(self, key: str, title: str, detail: str, level: str = "notice"):
        if not any(c.key == key for c in self.checks):
            self.checks.append(Check(key=key, title=title, detail=detail[:600], level=level))

    def block(self, key: str, title: str, detail: str, answer: str = ""):
        """任何一次阻断都不会保留模型编造的团费、预订状态或原始跳转链接。"""
        self.add(key, title, detail, "corrected")
        if not self.correction:
            self.correction = answer or self.verified_summary()


Policy = Callable[[Review], None]


def examine(session: AgentSession, decision: ModelDecision, results: Results | None) -> Review:
    from .catalog import policies

    review = Review(session, decision, results)
    if decision._evidence_refused:
        review.add("merchant_evidence_refused", "商户依据不足", "未发布无法核实的吃住建议。")
    for rule in policies:
        previous = (len(review.checks), review.correction)
        rule(review)
        # 分开统计执行与产生可见结果。没有改动不能据此断定是冗余策略。
        key = getattr(rule, "__name__", type(rule).__name__)
        count("executed." + key)
        if previous != (len(review.checks), review.correction):
            count("changed." + key)
    # 审核拒绝的是缺依据的推荐。对本轮亲子查价，仍可单独回答已核实的全程价格。
    # 保留其他规则已有的拦截结论；有硬条件、历史报价或无授权时不新增商户展示。
    intent = session.intent
    if (decision._evidence_refused and not review.correction and intent and intent.access.prices
            and intent.pricing.action == "search" and intent.pricing.kinds == ["hotel"]
            and intent.mode == "advice" and not intent.hotel_required and not intent.max_distance_km
            and results and results.query.kind == "hotel" and results.query.ages and review.offers):
        review.correction = review.verified_summary()
    return review
