"""改排相对于已交付版本验证。旧稿可回看，但只有新任务的真实安排可进入交付。"""
from __future__ import annotations

from dataclasses import dataclass
import re

from .agent_models import AgentSession, ModelDecision, DecisionItem
from .budget_intent import BudgetState
from .models import TripRequest, TripPlanResult
from .turn_intent import RequiredVisit, TurnIntent


@dataclass(frozen=True)
class Published:
    """重开已交付会话时保存引用。咨询成功后恢复原始结果，不重新下单或伪造一次完成。"""
    result: TripPlanResult
    request: TripRequest
    budget: BudgetState | None
    answers: dict[str, str]

    @classmethod
    def capture(cls, session: AgentSession) -> Published | None:
        if session.stage == "completed" and session.result and session.trip_request:
            return cls(session.result, session.trip_request, session.budget_state, session.answered_decisions.copy())
        return None

    def restore(self, session: AgentSession) -> None:
        """咨询没有用户授权修改已交付的事实；仍须保留本轮用户收紧的访问权限。"""
        current = session.budget_state
        if current and current.intent and self.budget:
            prior = self.budget.intent
            intent = current.intent.model_copy(update={"facts":prior.facts}) if prior else current.intent
            session.budget_state = self.budget.model_copy(update={"through":current.through,"intent":intent})
        session.result, session.trip_request = self.result, self.request
        session.answered_decisions = self.answers
        session.stage = "completed"
        session.pending_decision = None


def revision_required(session: AgentSession, new: TurnIntent) -> bool:
    """当前修改改变路线或日期时，不得套用旧稿。任务暂停、跨阶段及重启不丢此标志。"""
    if not session.snapshots:
        return False
    if new.reset:
        return True
    if new.mode == "advice":
        return session.requires_revision
    old = session.trip_request
    prior = session.intent.facts if session.intent else None
    facts = new.facts
    return bool(session.requires_revision or new.revise_route or new.removed_places or new.required_visits
                or (old and any(getattr(facts,k) and getattr(facts,k) != getattr(old,k)
                                for k in ("origin","destination","days")))
                or (prior and facts.start and prior.start and facts.start != prior.start))


def waiting_for(intent: TurnIntent | None) -> ModelDecision | None:
    """明确要求先问时直接给出一张可编辑题卡，不在用户回答前搜索、推进行程或重复请求模型。"""
    if not intent or not intent.ask_first:
        return None
    topic = intent.ask_first
    titles = {"travel_date":"请问哪天出发？", "budget":"这笔预算是每人还是所有人合计？",
              "allergy":"请问同行者对哪些食物过敏？"}
    question = "请问哪天入住？" if topic=="check_in" else titles[topic]
    actual = {"allergy":"other","check_in":"travel_date"}.get(topic,topic)
    item = DecisionItem(topic=actual, title=question)
    return ModelDecision(stage="requirements_review",message=question,summary="先确认你指定的条件。",
                         decision_title=question,decision_required=True,decision_items=[item])

def scheduled(place: str, text: str) -> bool:
    """仅核对活动中的肯定提及，排除明确取消的行程和同名车站。无法确认时留给复核。"""
    for clause in re.split(r"[，,。；;\n]", text):
        for match in re.finditer(re.escape(place), clause):
            before, after = clause[:match.start()], clause[match.end():]
            if re.search(r"(?:取消|跳过|不去|不再去|不安排|避开|不含|略过|不前往|不进|不参观|改掉|不游览)(?:原定的|了|游览)?$", before):
                continue
            if re.match(r"(?:[东南西北]?(?:站|地铁站|火车站|高铁站)|不去|取消|不再安排|不参观)", after):
                continue
            return True
    return False


@dataclass(frozen=True)
class RouteGaps:
    """改排判定和下一次模型纠正共用一份约束。禁止让模型自行判定是否放行。"""
    removed: tuple[str, ...]
    missing: tuple[RequiredVisit, ...]

    def instructions(self) -> list[str]:
        """将漏掉的具体时段、地点反馈给规划器，不向用户输出内部字段。"""
        periods = {"morning": "上午", "afternoon": "下午", "evening": "晚上"}
        corrections = [f"从实际活动中移除「{name}」" for name in self.removed]
        for visit in self.missing:
            day = f"第{visit.day}天" if visit.day else "合适日期"
            slot = periods.get(visit.period, "合适时段")
            corrections.append(f"在{day}{slot}的活动正文中实际安排「{visit.place}」，保留原称呼并说明具体安排")
        return corrections


def route_gaps(decision: ModelDecision, intent: dict) -> RouteGaps:
    """同一地点在其他日期、标题或否定句中出现，都不能满足本次指定条件。"""
    slots = [(d.day, key, getattr(d, key)) for d in decision.itinerary
             for key in ("morning", "afternoon", "evening")]
    removed = tuple(name for name in intent.get("removed_places", [])
                    if any(scheduled(name, value) for _, _, value in slots))
    required = (RequiredVisit.model_validate(item) for item in intent.get("required_visits", []))
    missing = tuple(visit for visit in required if not any(
        (visit.day is None or visit.day == day) and (visit.period is None or visit.period == key)
        and scheduled(visit.place, value) for day, key, value in slots))
    return RouteGaps(removed, missing)


def stale_route(decision: ModelDecision, payload: dict) -> bool:
    """对比逐日三段而非标题。改期可以保留路线，但必须重新给出日程并匹配新日期。"""
    intent = payload.get("turn_intent") or {}
    # 草案通过后，最终确认仍要核实本轮明确的必去和禁去地点。允许不改内容的增量确认。
    if not payload.get("requires_revision") and not (
        decision.itinerary and (intent.get("removed_places") or intent.get("required_visits"))
    ):
        return False
    previous = payload.get("latest_snapshot") or {}
    old = previous.get("itinerary") or []
    slots = ("morning", "afternoon", "evening")
    current = [(d.day, key, getattr(d, key).strip()) for d in decision.itinerary for key in slots]
    if not current:
        return True
    unchanged = [value for _, _, value in current] == [d.get(k, "").strip() for d in old for k in slots]
    if payload.get("requires_revision") and unchanged:
        old_date = ((previous.get("temporal_context") or {}).get("date_range") or {}).get("start")
        new_date = (intent.get("facts") or {}).get("start")
        if not old_date or not new_date or old_date == new_date:
            return True
    gaps = route_gaps(decision, intent)
    return bool(gaps.removed or gaps.missing)
