"""换址的生效范围。只使用已解析的行程事实，不从对话里的地名推断是否换址。"""
from __future__ import annotations

from .activity_semantics import scheduled, transport_mode
from .agent_models import AgentSession, ChatMessage, DestinationUpdate, ModelDecision
from .turn_intent import TurnIntent


def replacement(session: AgentSession, intent: TurnIntent) -> str | None:
    """返回被替换的终点。比较、单项查询、同地改期和含原站的多城路线不作整趟换址。"""
    if intent.mode != "plan" or intent.lookup_only:
        return None
    old = session.intent.facts.destination if session.intent else None
    old = old or (session.trip_request.destination if session.trip_request else None)
    new = intent.facts.destination
    exploring = intent.destination_choice and intent.destination_choice.kind == "explore"
    if not old or (not new and not exploring) or old == new:
        return None
    if not intent.reset and old in intent.facts.route and len(set(intent.facts.route)) > 1:
        return None
    return old


def prepare_replacement(session: AgentSession, intent: TurnIntent, old: str) -> None:
    """保留与城市无关的条件。只清理从旧地点复制的目标，不擅自把旧查价授权转给新店。"""
    prior = session.intent
    facts = intent.facts
    if prior and not intent.reset:
        original = prior.facts
        if "profile" not in facts.model_fields_set and facts.travelers == original.travelers:
            facts.profile = original.profile
        # 用户显式传空意味着清除偏好。换城后不续用旧地名、景点和住宿偏好中的具体地点。
        if "preferences" not in facts.model_fields_set:
            locations = [old, *original.route, *(v.place for v in prior.required_visits if not transport_mode(v.place))]
            facts.preferences = [p for p in original.preferences if not any(place in p for place in locations)]
        if intent.sightseeing is None:
            intent.sightseeing = prior.sightseeing
    if facts.city == old:
        facts.city = None
    if intent.forecast_city == old:
        intent.forecast_city = None
    if intent.dining_city == old:
        intent.dining_city = intent.dining_area = None
    if intent.pricing.action == "history" or intent.pricing.destination == old:
        intent.pricing.action = "none"
        intent.pricing.destination = None
    session.planning_checkpoints.clear()
    # 已有的订单、对话和历史快照保留。请求由当前事实重新构造，避免残留旧目的地的确认状态。
    session.trip_request = None
    session.requires_revision = True


def start_destination(session: AgentSession, old: str) -> None:
    """只记录分界，实际生成日程或问题时才创建快照。重启后仍能区分历史和当前版本。"""
    intent = session.intent
    session.trip_request = intent.request(session)
    last = session.destination_update
    previous = last.previous if last and not intent.reset else []
    session.destination_update = DestinationUpdate(
        message_id=session.budget_state.through, snapshot_count=len(session.snapshots),
        previous=list(dict.fromkeys([*previous, old])), destination=intent.facts.destination,
        request=session.trip_request,
    )


def current_messages(session: AgentSession) -> list[ChatMessage]:
    """切换前的报价和对话只能回看。分界消息已被裁剪时，最多使用最后一条消息。"""
    if change := session.destination_update:
        history = session.messages
        start = next((i for i, m in enumerate(history) if m.id == change.message_id), len(history) - 1)
        return history[start:]
    return session.messages


def conflicts_with_destination(session: AgentSession, decision: ModelDecision) -> bool:
    """检查实际活动，不能只替换标题。保留旧地作为出发地、同城地标或明确途经站的合法用法。"""
    if not decision.itinerary or not session.intent or session.intent.mode != "plan":
        return False
    change = session.destination_update
    facts = session.intent.facts
    if not change or not facts.destination:
        return False
    periods = ("morning", "afternoon", "evening")
    slots = [getattr(day, period).strip() for day in decision.itinerary for period in periods]
    allowed = [facts.destination, facts.origin, facts.city, *facts.route,
               *(v.place for v in session.intent.required_visits)]
    # 连续 A → B → C 时两处旧地点都不再是目标。改回 A 时依据当前事实解除限制。
    retired = {name for name in change.previous if not any(target and name in target for target in allowed)}
    if decision._proposed_destination in retired:
        return True
    if any(scheduled(place, text) for text in slots for place in retired):
        return True
    # 仅在等待首份新稿时比对换址前的活动，避免把新城市后续的原样确认判为旧稿。
    if session.requires_revision and change.previous[-1] in retired:
        index = change.snapshot_count
        old = next((s for s in reversed(session.snapshots[:index]) if s.itinerary), None)
        if old and slots == [getattr(d, p).strip() for d in old.itinerary for p in periods]:
            return True
    return False
