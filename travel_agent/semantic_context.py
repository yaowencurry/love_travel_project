"""把单轮模型理解结果交给工具。自然语言只交给模型，工具只接收独立、有限的字段。"""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import TYPE_CHECKING
from .budget_intent import Reader
from .run_metrics import count, phase

from .agent_models import AgentSession, AgentStage, DecisionCard, DecisionItem, ModelDecision
from .dining_policy import dining_event, DINING_POLICY
from .domain import DestinationContext
from .destination_switch import current_messages, prepare_replacement, replacement, start_destination
from .harness.memory import Brief
from .note_queries import NOTE_LINK, NoteTarget
from .planning_control import pause_point
from .research import GuideTarget
from .source_pipeline import Sources, initial_sources
from .travel_context import DateRange, TemporalContext, TravelContextProvider, TravelEnvironmentContext
from .turn_intent import TurnIntent
from .weather import resolve_weather
from .xhs_cli import XhsCliResearchProvider
from .xhs_http import XhsHttpResearchProvider

if TYPE_CHECKING:
    from .context_builder import AgentContextBuilder, AgentStageContext

POLICY = (
    "turn_intent 是已理解的当前需求，facts 仅含用户确认的条件。以当前条件为准，旧草案、推荐值不算回答。"
    "mode 为 advice 时只答当前问题，不追问具体日期、不生成新行程，不改变已有计划。"
    "access 为各渠道权限，关闭的渠道不得引用或请求。只用本轮提供的真实工具结果。"
    "每题必须提供 topic，不从文案生成额外问题。未设预算不等于超支。"
    "用户已要求排出具体行程，且日期、人数、路线明确时，按偏好选择一条可行路线，"
    "把可选的节奏或线路差异放在正文，不为此停在草案或再问一轮。"
    "没有硬冲突或必须先问的问题时，一次输出完整日程，stage=final_confirmation，decision_required=false。"
    "用户只要离线日程时，已知人数即可安排动线；年龄、身高只影响票价或房型时标记待核实，不因此中止排程。"
)


def sync_facts(session: AgentSession, intent: TurnIntent) -> None:
    """覆盖旧版从题名得到的答案。未确定的字段不能由上轮推荐或卡片默认值补上。"""
    f = intent.facts
    answers = {"origin": f.origin, "destination": f.destination, "travelers": f.travelers, "duration": f.days}
    if f.start and f.end:
        answers["travel_date"] = f"{f.start} - {f.end}"
    session.answered_decisions = {key: str(value) for key, value in answers.items() if value}
    # 重新选址时，清除旧请求，历史快照只供回看，不能作为新地点的交付依据。
    if intent.mode == "plan" and intent.destination_choice and intent.destination_choice.kind == "explore":
        session.trip_request = None
        session.requires_revision = True
    if session.trip_request and not intent.reset:
        # 咨询中的假设不会进入 facts。部分修改也要同步旧行程，避免等待下一次规划时沿用旧值。
        fields = f.model_dump(include={"origin","destination","travelers","days"}, exclude_none=True)
        limit = session.budget_state.limit
        size = f.travelers or session.trip_request.travelers
        session.trip_request = session.trip_request.model_copy(update={**fields, "budget_cny":limit.total(size) if limit else None})
    if intent.reset:
        session.trip_request = None
        session.planning_checkpoints = []


async def prepare_turn(session: AgentSession, pending: DecisionCard | None, reader: Reader,
                       progress: Callable[[int], None] | None = None) -> None:
    """意图和用户消息版本原子提交。取消、暂停、消息被替换时绝不启动旧任务的工具。"""
    from .budget_intent import interpret_budget

    # 首轮识别也可能等待较久，真实等待时才发送进度。暂停、切换要求或取消时一起回收子任务。
    task = asyncio.create_task(interpret_budget(session, pending, reader))
    try:
        tick = 0
        while progress and not task.done():
            done, _ = await asyncio.wait({task}, timeout=5)
            if not done:
                await pause_point()
                tick += 1
                progress(tick)
        state = await task
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    await pause_point()
    if asyncio.current_task().cancelling() or state.through != next(
        (m.id for m in reversed(session.messages) if m.role == "user"), ""
    ):
        raise asyncio.CancelledError
    # 系统自动推进复用之前的理解，不把已经成功应用的改排要求再次当成新修改。
    old = None
    if state.intent and (not session.budget_state or session.budget_state.through != state.through):
        from .revision import revision_required
        session.requires_revision = revision_required(session, state.intent)
        old = replacement(session, state.intent)
        if old:
            prepare_replacement(session, state.intent, old)
    session.budget_state = state
    if state.intent:
        sync_facts(session, state.intent)
        if old:
            start_destination(session, old)


def questions(session: AgentSession, decision: ModelDecision) -> list[DecisionItem]:
    """模型决定问什么，代码仅按题型去重和验证依据，不扫描标题、说明、选项或建议。"""
    # 用户要求先问当前条件时，即使历史版本已有答案，也要停在该题等待新的选择。
    if session.intent.ask_first:
        return decision.decision_items[:1]
    known = set(session.answered_decisions)
    if session.origin_hint:
        known.add("origin")
    if session.budget_state.limit and not session.budget_state.pending_amount:
        known.add("budget")
    if session.intent.facts.flexible and session.intent.mode == "advice":
        known.add("travel_date")
    items = decision.decision_items
    if any(i.topic == "travel_date" or i.input_type == "date_range" for i in items):
        known.add("duration")
    allowed = []
    for item in items:
        # 餐费是否纳入不影响排路线。用户点名要选时才问，不让未报价或模型自报的取舍阻断改排。
        # 旅行起终点、人数、天数和日期已明确，且不查房价时，普通节奏和档次可在草案上修改。
        facts = session.intent.facts
        if (item.topic in {"pace", "hotel"} and item.topic not in session.intent.choose_first
                and facts.start and session.intent.request(session) and session.intent.mode == "plan"
                and session.intent.pricing.action == "none" and not session.intent.hotel_required):
            continue
        if (item.topic == "child" and session.intent.facts.profile != "family_with_kids"
                and session.intent.mode == "plan" and not session.intent.pricing.kinds):
            continue
        if item.topic == "meal_budget" and not session.intent.ask_meal_budget:
            continue
        topic = {"tradeoff": "budget_tradeoff", "set_limit": "budget"}.get(item.budget_purpose, item.topic)
        if topic in known:
            continue
        if topic == "budget_tradeoff" and not (
            session.budget_state.limit and decision.plan_evaluation
            and decision.plan_evaluation.budget_status == "over_budget"
        ):
            continue
        if topic and topic not in ("other", "child"):
            known.add(topic)
        allowed.append(item)
    # 未分类的问题可能既有机场等缺失事实，又有可推荐的偏好。先等无默认答案的问题，
    # 下一轮再根据用户回答决定是否还需偏好，不能把推荐值当作已选。预算取舍仍独立保留。
    if session.intent.mode == "plan" and not session.intent.choose_first and any(
        i.topic == "other" and i.budget_purpose == "none" and not i.recommended_option for i in allowed
    ):
        return [i for i in allowed if not (
            i.topic == "other" and i.budget_purpose == "none" and i.recommended_option in i.options
            and i.recommended_option
        )]
    return allowed


def environment(provider: TravelContextProvider, intent: TurnIntent) -> TravelEnvironmentContext:
    """已选日期与仅供查询的预报窗口分开。起止日、节假日和天气共享同一本地日历。"""
    f = intent.facts
    trip = DateRange(start=f.start, end=f.end, start_period=f.start_period, end_period=f.end_period) if f.start and f.end else None
    forecast = None
    if intent.forecast_start:
        forecast = DateRange(start=intent.forecast_start, end=intent.forecast_end)
    elif f.start and not trip:
        forecast = DateRange(start=f.start, end=f.start)
    period = trip or forecast
    description = ("出行日期" if trip else "天气查询范围") + f"为 {period.start} 至 {period.end}。" if period else "具体日期未定。"
    temporal = TemporalContext(current_time=provider._now(), timezone=provider.timezone_name,
                               date_range=trip, forecast_range=forecast, explanation=description)
    weather = provider.resolve_weather_context(request=None, temporal=temporal)
    weather.destination = intent.forecast_city or f.city or f.destination or "目的地"
    return TravelEnvironmentContext(temporal_context=temporal, holiday_context=provider.resolve_holiday_context(temporal),
                                    weather_context=weather)


async def sources(builder: AgentContextBuilder, session: AgentSession, ctx: AgentStageContext, current: str,
                  *, discovery_area: str = "") -> None:
    """按模型选择读取资料。笔记工具不再接收聊天历史，只传用户给过的白名单链接或公开主题。"""
    intent = session.intent
    f, access = intent.facts, intent.access
    city = discovery_area or f.destination or f.city
    p = ctx.payload
    p.update(travel_references=[], note_sources=[], photo_spots=[], available_tools=[])
    links = [url for m in current_messages(session) if m.role == "user" for url in NOTE_LINK.findall(m.content)]
    pick = intent.note_index
    note = links[pick-1] if pick and pick <= len(links) else ""
    cache = builder.research_cache.for_turn(session.id, session.budget_state.through, intent, note)
    channel = builder.xhs_research_provider
    # 每个来源只写自己的结果。全部结束并通过暂停点后，按固定顺序提交缓存与事件。
    web_result, note_result = Sources(), Sources()
    web_allowed = bool(access.web and intent.web_query and city)
    notes_allowed = access.notes and intent.notes_query and isinstance(channel, (XhsCliResearchProvider, XhsHttpResearchProvider))
    if notes_allowed and pick and pick > len(links):
        p["interaction_policy"] += "未找到指定的笔记，不能改搜其他内容。"
        notes_allowed = False

    async def web() -> None:
        await pause_point()
        if cache.web is not None:
            count("reuse.web")
            web_result.web = cache.web
        else:
            with phase("web"):
                web_result.web = await builder._search_travel_references(
                    session, GuideTarget(destination=city, days=f.days or 1), web_result.events)
                # 泛搜无结果时换成目的地文旅资料。原授权的笔记任务独立保留，失败不会吞掉另一渠道。
                if not web_result.web and (discovery_area or intent.destination_choice):
                    await pause_point()
                    web_result.web = await builder._search_travel_references(
                        session, GuideTarget(destination=f"{city} 文旅局 特色景点", days=f.days or 1), web_result.events)

    async def notes() -> None:
        nonlocal note_result
        await pause_point()
        if cache.notes is not None:
            count("reuse.notes")
            note_result.notes, note_result.explanation = cache.notes, cache.explanation
        else:
            target = NoteTarget(city or "用户分享的笔记", [intent.note_topic] if intent.note_topic else [])
            with phase("notes"):
                note_result = await initial_sources(channel, session, target, [note] if note else [])

    try:
        async with asyncio.TaskGroup() as group:
            if web_allowed:
                group.create_task(web())
            if notes_allowed and (city or pick):
                group.create_task(notes())
    except ExceptionGroup as errors:
        if len(errors.exceptions) == 1:
            raise errors.exceptions[0] from errors
        raise
    await pause_point()
    if web_allowed:
        cache.web = web_result.web
        ctx.events.extend(web_result.events)
        p["travel_references"] = [r.model_dump(mode="json") for r in cache.web]
    if notes_allowed and (city or pick):
        cache.notes, cache.explanation = note_result.notes, note_result.explanation
        ctx.events.extend(note_result.events)
        p["note_sources"] = [n.model_dump(mode="json") for n in cache.notes]
        p["interaction_policy"] += cache.explanation
    if access.dining and intent.dining_city:
        await pause_point()
        with phase("dining"):
            event = await dining_event(builder.dianping, session, [], current, [], intent.dining_city)
        if event:
            p["dianping"] = event.data["dianping"]
            p["interaction_policy"] += DINING_POLICY + event.data["output_summary"]
            if current:
                ctx.events.append(event)


async def build_context(builder: AgentContextBuilder, session: AgentSession, stage: AgentStage,
                        ctx: AgentStageContext, current: str) -> AgentStageContext:
    """正式规划的独立入口。旧预览与离线适配器的文字规则不参与模型上下文。"""
    intent = session.intent
    f = intent.facts
    request = intent.request(session)
    p = ctx.payload
    # 换址前的助手建议仅用于历史回看。旧选项、天气和报价不能充当新目的地的依据。
    history = current_messages(session)
    if session.destination_update:
        if session.awaiting_destination_snapshot:
            p.update(latest_snapshot=None, pending_decision=None)
        p["interaction_policy"] += "只按当前目的地重新安排，不沿用换址前的景点或报价。"
    brief = Brief(current, history)
    brief.limit()
    p["messages"] = [m.model_dump(mode="json", exclude={"results","checks","suggestions"}) for m in brief.history]
    ctx.checks = brief.checks
    if intent.reset:
        p.update(latest_snapshot=None, pending_decision=None, messages=p["messages"][-1:])
    ctx.resolved_request = request
    if request:
        p["resolved_request"] = request.model_dump(mode="json")
    p["turn_intent"] = intent.model_dump(mode="json", exclude={"reopen","pricing"}, exclude_none=True)
    if intent.pricing.max_cny is not None:
        p["turn_intent"]["price_cap_cny"] = intent.pricing.max_cny
    if intent.mode == "plan" and intent.destination_choice and intent.destination_choice.kind == "explore":
        from .destination_discovery import discovery_context
        if area := discovery_context(session, ctx):
            await sources(builder, session, ctx, current, discovery_area=area)
        return ctx
    p["interaction_policy"] += POLICY
    if session.requires_revision:
        p["requires_revision"] = True
        p["interaction_policy"] += "本轮必须重新提供完整逐日安排。不得仅修改摘要或复制上次活动。"

    if intent.access_comparison:
        p["interaction_policy"] += (
            "只比较 access_comparison 中各地出发的接驳、行李、换乘风险与取舍，指出交通更方便的一方。"
            "不作住哪里或商户推荐，不填 suggestions，不猜班次、价格、准确时长。"
        )
    p["traveler_profile"] = f.profile
    if f.destination and f.city:
        place = DestinationContext(poi_name=f.destination, city=f.city, origin=f.origin or session.origin_hint or "",
            trip_type=f.profile, transport_suggestion="", constraint_completeness="以本轮已确认条件为准")
        p["destination_context"] = place.model_dump(mode="json")
        if knowledge := builder.knowledge_provider.lookup(place):
            p["domain_knowledge"] = knowledge.model_dump(mode="json")
    env = environment(builder.travel_context_provider, intent)
    with phase("weather"):
        env.weather_context = await resolve_weather(env, [], builder.weather_provider, intent=intent)
    p.update(env.model_dump(mode="json"))
    for tool, key, summary in [
        ("time_resolve", "temporal_context", env.temporal_context.explanation),
        ("holiday_check", "holiday_context", "；".join(env.holiday_context.notes)),
        ("weather_check", "weather_context", env.weather_context.summary),
    ]:
        status = "degraded" if tool == "weather_check" and not env.weather_context.days else "completed"
        ctx.events.append(builder._tool_event(session, {"tool":tool, "status":status, key:p[key],
            "input_summary":"核对本轮行程条件", "output_summary":summary}))
    await sources(builder, session, ctx, current)
    return ctx
