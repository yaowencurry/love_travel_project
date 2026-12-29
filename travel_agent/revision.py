"""改排相对于已交付版本验证。旧稿可回看，但只有新任务的真实安排可进入交付。"""
from __future__ import annotations

from dataclasses import dataclass

from .agent_models import AgentSession, ModelDecision, DecisionItem
from .budget_intent import BudgetState
from .activity_semantics import fulfills, reaches, round_trip_mode, round_trip_scheduled, transport_mode
# 旧版归档复核从 revision 导入该文本判断，保留公开入口，逻辑仍只在活动模块维护。
from .activity_semantics import scheduled as scheduled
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
            # 咨询只继承新权限，正式路线的日期、必去、禁去和截止时间保持原值。
            intent = current.intent.model_copy(update={
                "facts": prior.facts, "required_visits": prior.required_visits,
                "excluded_visits": prior.excluded_visits, "removed_places": prior.removed_places,
                "deadline": prior.deadline,
            }) if prior else current.intent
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
    # 继承的同一组约束不要求无意义地改写日程。依然核对新方案是否满足这些条件。
    changed = any(getattr(new, key) != getattr(session.intent, key, None)
                  for key in ("required_visits", "excluded_visits", "removed_places", "deadline")
                  if session.intent or getattr(new, key))
    return bool(session.requires_revision or new.revise_route or changed
                or (old and any(getattr(facts,k) and getattr(facts,k) != getattr(old,k)
                                for k in ("origin","destination","days")))
                or (prior and facts.start and prior.start and facts.start != prior.start))


def waiting_for(intent: TurnIntent | None) -> ModelDecision | None:
    """明确要求先问时直接给出一张可编辑题卡，不在用户回答前搜索、推进行程或重复请求模型。"""
    if not intent or not intent.ask_first:
        return None
    topic = intent.ask_first
    titles = {"travel_date":"请问哪天出发？", "budget":"这笔预算是每人还是所有人合计？",
              "arrival_station":"请问车票上的到达车站全名是什么？",
              "allergy":"请问同行者对哪些食物过敏？"}
    question = "请问哪天入住？" if topic=="check_in" else titles[topic]
    # 到达站不写成行程出发城市，避免随后补充酒店位置时污染已有城市。
    actual = {"allergy":"other","check_in":"travel_date","arrival_station":"other"}.get(topic,topic)
    item = DecisionItem(topic=actual, title=question)
    return ModelDecision(stage="requirements_review",message=question,summary="先确认你指定的条件。",
                         decision_title=question,decision_required=True,decision_items=[item])

@dataclass(frozen=True)
class RouteGaps:
    """改排判定和下一次模型纠正共用一份约束。禁止让模型自行判定是否放行。"""
    removed: tuple[str, ...]
    missing: tuple[RequiredVisit, ...]
    excluded: tuple[RequiredVisit, ...] = ()

    def instructions(self, origin: str | None = None) -> list[str]:
        """首稿和纠错共用实际验收条件。返回出发地是到达要求，不引导规划器增加游览。"""
        periods = {"morning": "上午", "afternoon": "下午", "evening": "晚上"}
        corrections = [f"从实际活动中移除「{name}」" for name in self.removed]
        for visit in self.excluded:
            day = f"第{visit.day}天" if visit.day else "每天"
            corrections.append(f"{day}{periods.get(visit.period, '全天')}不要安排「{visit.place}」，保留其他时段的必去安排")
        for visit in self.missing:
            day = f"第{visit.day}天" if visit.day else "合适日期"
            slot = periods.get(visit.period, "合适时段")
            if visit.place == origin:
                corrections.append(f"{day}{slot}写明返回{origin}，到达而非仅出发，不作为景点")
            elif mode := round_trip_mode(visit.place):
                corrections.append(f"去程写{mode}出发，返程另写{mode}返回{origin or '出发地'}，两段都要有乘车活动")
            elif transport_mode(visit.place):
                corrections.append(f"{day}{slot}写明实际交通「{visit.place}」，站名不算乘车")
            else:
                corrections.append(f"在{day}{slot}的活动正文中实际安排「{visit.place}」，保留原称呼并说明具体安排")
        return corrections


def revision_targets(intent: dict) -> str:
    """把已校验的本轮限制提前给首稿。只使用意图中的事实，不从旧日程推导新要求。"""
    required = tuple(RequiredVisit.model_validate(v) for v in intent.get("required_visits", []))
    excluded = tuple(RequiredVisit.model_validate(v) for v in intent.get("excluded_visits", []))
    targets = RouteGaps(tuple(intent.get("removed_places", [])), required, excluded)
    return "；".join(targets.instructions((intent.get("facts") or {}).get("origin")))


def _fulfilled(visit: RequiredVisit, slots: list[tuple[int, str, str]], decision: ModelDecision,
               *, forbidden: bool = False, origin: str | None = None) -> bool:
    """交通往返要有前后两个实际乘车时段。站名、否定句和只写去程都不能证明返程。"""
    scoped = [(day, key, value) for day, key, value in slots if (not visit.day or day == visit.day)
              and (not visit.period or key == visit.period)]
    # 返程城市会被规划器标为 transit。地名和用户指定的时段仍须同时出现在真实返程活动中。
    if visit.place == origin and not forbidden:
        return any(reaches(origin, text) for _, _, text in scoped)
    mode = round_trip_mode(visit.place)
    if not mode:
        return any(fulfills(visit.place, text, [m for m in decision.activity_marks
                   if m.day == day and m.period == key], forbidden=forbidden) for day, key, text in scoped)
    return round_trip_scheduled(mode, [text for _, _, text in scoped], origin)


def route_gaps(decision: ModelDecision, intent: dict) -> RouteGaps:
    """同一地点在其他日期、标题或否定句中出现，都不能满足本次指定条件。"""
    slots = [(d.day, key, getattr(d, key)) for d in decision.itinerary
             for key in ("morning", "afternoon", "evening")]
    excluded = [RequiredVisit.model_validate(item) for item in intent.get("excluded_visits", [])]
    removed = tuple(name for name in intent.get("removed_places", [])
                    if any(fulfills(name, value, [], forbidden=True) for _, _, value in slots))
    required = (RequiredVisit.model_validate(item) for item in intent.get("required_visits", []))
    origin = (intent.get("facts") or {}).get("origin")
    missing = tuple(visit for visit in required if not _fulfilled(visit, slots, decision, origin=origin))
    return RouteGaps(removed, missing, tuple(v for v in excluded if _fulfilled(v, slots, decision, forbidden=True)))


def stale_route(decision: ModelDecision, payload: dict) -> bool:
    """对比逐日三段而非标题。改期可以保留路线，但必须重新给出日程并匹配新日期。"""
    intent = payload.get("turn_intent") or {}
    # 草案通过后，最终确认仍要核实本轮明确的必去和禁去地点。允许不改内容的增量确认。
    if not payload.get("requires_revision") and not (
        decision.itinerary and (intent.get("removed_places") or intent.get("excluded_visits") or intent.get("required_visits"))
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
    return bool(gaps.removed or gaps.missing or gaps.excluded)
