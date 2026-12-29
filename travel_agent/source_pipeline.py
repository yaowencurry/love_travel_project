"""组合网页与笔记渠道；按用户的范围发起任务，任一可选来源无结果时保留另一方。"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from .agent_models import AgentEvent, AgentSession, XhsNoteExample
from .models import TripRequest
from .note_research import cli_research_event
from .note_queries import NoteTarget
from .research import TravelReference
from .research_policy import notes_allowed, web_allowed
from .xhs_cli import XhsCliResearchProvider
from .xhs_http import XhsHttpResearchProvider

WebSearch = Callable[[AgentSession, TripRequest, list[AgentEvent]], Awaitable[list[TravelReference]]]


@dataclass
class Sources:
    web: list[TravelReference] = field(default_factory=list)
    notes: list[XhsNoteExample] = field(default_factory=list)
    events: list[AgentEvent] = field(default_factory=list)
    explanation: str = ""


def inherited_notes(
    prior: AgentEvent | None, history: list[str], request: TripRequest | None
) -> list[XhsNoteExample]:
    "只有当前目的地和查询都一致时才能沿用，缓存副本的生成时间不延长原资料有效期。"
    from datetime import datetime, timezone

    from .briefing.controls import select_notes
    from .briefing.core import normalize
    from .briefing.resilience import age_limit, read_count
    from .note_queries import latest_link, search_terms

    if not prior or not request or prior.data.get("cached"):
        return []
    if prior.data.get("query") != (latest_link(history) or search_terms(request, history)):
        return []
    c = normalize(history)
    if not 0 <= (datetime.now(timezone.utc) - prior.created_at).total_seconds() < age_limit(c):
        return []
    notes = [XhsNoteExample.model_validate(n) for n in prior.data.get("notes", [])]
    return select_notes(c, notes)[: read_count(c, len(notes))]


async def parallel_sources(
    search: WebSearch,
    channel: XhsHttpResearchProvider | XhsCliResearchProvider,
    session: AgentSession,
    request: TripRequest,
    history: list[str],
) -> Sources:
    """只并发实际获准的渠道，任务取消时一并收回，资料按原来源独立传给模型。"""
    result = Sources()
    # 服务的首轮请求已入库；独立调用构建器时也使用相同的用户文本。
    from .agent_models import ChatMessage

    source_session = session.model_copy(
        update={"messages": [ChatMessage(role="user", content=m) for m in history]}
    )
    try:
        async with asyncio.TaskGroup() as group:
            web = group.create_task(search(session, request, result.events)) if web_allowed(history) else None
            notes = (
                group.create_task(cli_research_event(channel, source_session, request))
                if notes_allowed(history)
                else None
            )
    except ExceptionGroup as errors:
        # 单一异常保留原有诊断信息。TaskGroup 已收回另一任务，不会在取消后继续访问。
        if len(errors.exceptions) == 1:
            raise errors.exceptions[0] from errors
        raise
    if web:
        result.web = web.result()
    if notes:
        event = notes.result()
        result.events.append(event)
        result.notes = [XhsNoteExample.model_validate(note) for note in event.data.get("notes", [])]
    return apply_source_filters(result, history)


async def initial_sources(
    channel: XhsHttpResearchProvider | XhsCliResearchProvider,
    session: AgentSession,
    target: NoteTarget,
    history: list[str],
) -> Sources:
    """初次检索也经过同一套读取、缓存、正文过滤和失败语义。"""
    from .agent_models import ChatMessage

    current = session.model_copy(update={"messages": [ChatMessage(role="user", content=m) for m in history]})
    event = await cli_research_event(channel, current, target)
    result = Sources(
        events=[event], notes=[XhsNoteExample.model_validate(n) for n in event.data.get("notes", [])]
    )
    return apply_source_filters(result, history)


def apply_source_filters(result: Sources, history: list[str]) -> Sources:
    """已读取的结果按当前会话偏好筛选，过滤后的线索不能冒充官方结论。"""
    from .briefing.controls import select_notes
    from .briefing.core import normalize

    selected = select_notes(normalize(history), result.notes)
    if len(selected) < len(result.notes):
        result.events[-1].data["output_summary"] += f" 按筛选要求保留 {len(selected)} 篇供本次规划。"
    result.notes = selected
    if not result.notes:
        result.explanation = (
            "仅有网页材料，引用时给出网页出处，不能称为小红书实测。"
            if result.web
            else "本轮未获取外部正文，不要补造来源。按用户已有信息先给可执行草案，标明未核实项。"
        )
    elif not result.web:
        result.explanation = "目前仅有笔记线索，不宣称已经官方确认。"
    return result
