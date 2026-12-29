"""将 CLI 的事实转成会话可展示的事件，避免把状态检查当作搜索完成。"""

import asyncio
from datetime import datetime, timezone

from travel_agent.agent_models import AgentEvent, AgentSession
from travel_agent.xhs_http import XhsHttpResearchProvider
from travel_agent.note_queries import NoteTarget, latest_link, search_terms
from travel_agent.models import TripRequest
from travel_agent.xhs_cli import NoteResearchResult, XhsCliResearchProvider


async def cli_research_event(
    provider: XhsCliResearchProvider | XhsHttpResearchProvider,
    session: AgentSession,
    request: TripRequest | NoteTarget,
) -> AgentEvent:
    # 同会话短期复用鉴权失败，用户重新登录后可自动恢复。复用记录不延长有效期。
    now = datetime.now(timezone.utc)
    tool = "xhs_http_search" if isinstance(provider, XhsHttpResearchProvider) else "xhs_cli_search"
    messages = [message.content for message in session.messages if message.role == "user"]
    from .briefing.sources import invalid_pick
    from .briefing.core import normalize

    link = latest_link(messages)
    query = link or search_terms(request, messages)
    from .briefing.sources import need_share

    if not link and need_share(normalize(messages)):
        return AgentEvent(
            event="agent.tool",
            session_id=session.id,
            data={
                "tool": tool,
                "status": "degraded",
                "outcome": "failed",
                "reason": "missing_link",
                "searched": False,
                "cached": False,
                "destination": request.destination,
                "notes": [],
                "output_summary": "请提供分享链接，本轮没有执行关键词搜索。",
            },
        )
    if not link and invalid_pick(normalize(messages)):
        return AgentEvent(
            event="agent.tool",
            session_id=session.id,
            data={
                "tool": tool,
                "status": "degraded",
                "outcome": "failed",
                "reason": "invalid_selection",
                "searched": False,
                "cached": False,
                "destination": request.destination,
                "notes": [],
                "output_summary": "指定笔记不存在，请补充链接或修改序号。",
            },
        )
    # 只复用相同地点和搜索意图的成功结果，同一个会话确认行程时不重复搜索。
    prior = next(
        (
            e
            for e in reversed(session.events)
            if e.data.get("tool") == tool
            and e.data.get("query") == query
            and e.data.get("destination") == request.destination
            and not e.data.get("cached")
            and e.data.get("notes")
        ),
        None,
    )
    # 主动刷新只对最近一条指令有效，不会永久关闭复用。
    from .briefing import resilience

    current = normalize(messages[-1:])
    # 只用实际抓取的时间。缓存事件本身不能让来源无限续期。
    ttl = resilience.age_limit(normalize(messages))
    if (
        prior
        and not resilience.independent(normalize(messages))
        and not resilience.refresh(current)
        and 0 <= (now - prior.created_at).total_seconds() < ttl
    ):
        kept = prior.data["notes"][: resilience.read_count(normalize(messages), len(prior.data["notes"]))]
        return AgentEvent(
            event="agent.tool",
            session_id=session.id,
            data={
                **prior.data,
                "notes": kept,
                "read_count": len(kept),
                "cached": True,
                "searched": False,
                "output_summary": f"复用 {int((now - prior.created_at).total_seconds() // 60)} 分钟前的 {len(kept)} 篇笔记，未重新检索。",
            },
        )
    last_check = next(
        (
            event
            for event in reversed(session.events)
            if event.event == "agent.tool" and event.data.get("tool") == tool and not event.data.get("cached")
        ),
        None,
    )
    cached = bool(
        last_check
        and last_check.data.get("outcome") == "not_authenticated"
        and (now - last_check.created_at).total_seconds() < 300
    )
    if resilience.relogin(current):
        cached = False
    # 连续失败短暂停止对相同查询的自动重放；不同主题和用户主动重试不受此限制。
    cooling = bool(
        last_check
        and last_check.data.get("outcome") == "failed"
        and last_check.data.get("reason") in {"timeout", "service_unavailable", "cli_unavailable"}
        and last_check.data.get("query") == query
        and 0 <= (now - last_check.created_at).total_seconds() < 45
        and not resilience.try_again(current)
        and not resilience.refresh(current)
    )
    if cooling:
        result = NoteResearchResult(outcome="failed", reason="cooling")
        cached = True
    elif cached:
        result = NoteResearchResult(outcome="not_authenticated", reason="not_authenticated")
    else:
        # 对整个可选来源设限，禁止状态、检索和多次详情调用串行耗尽会话时间。
        try:
            async with asyncio.timeout(resilience.deadline(normalize(messages))):
                result = await provider.research(request, messages)
        except TimeoutError:
            result = NoteResearchResult(outcome="failed", reason="timeout")
    # 当用户要多方印证时，保留首篇及出处，不把转载正文计作独立佐证。
    if resilience.independent(normalize(messages)):
        unique = {}
        for note in result.notes:
            content = "".join((note.excerpt or "").split())
            if content:
                unique.setdefault(content, note)
        result.notes = list(unique.values())
        if len(result.notes) < 2:
            result.outcome = "partial" if result.notes else result.outcome
            result.reason = result.reason or "insufficient_independent_sources"
    summaries = {
        "found": f"读取到 {len(result.notes)} 篇笔记正文。",
        "empty": "已搜索，没有可用的笔记候选。",
        "not_authenticated": "小红书检索渠道未登录，本轮未执行关键词搜索。",
        "failed": "小红书等待超时，已停止等待并继续规划。"
        if result.reason == "timeout"
        else "未能取得可信的小红书正文，继续使用其余允许的资料。",
        "partial": f"部分详情不可用，已保留 {len(result.notes)} 篇正文。",
    }
    if cooling:
        summaries["failed"] = "刚才渠道暂时不可用，已跳过重复请求。可以回复“重试小红书”。"
    if result.reason == "insufficient_independent_sources":
        summaries["partial"] = "只有一份独立正文，缺少交叉印证。"
    event = AgentEvent(
        event="agent.tool",
        session_id=session.id,
        data={
            "tool": tool,
            "query": query,
            "status": "completed" if result.outcome in ("empty", "found") else "degraded",
            "outcome": result.outcome,
            "searched": result.searched,
            "cached": cached,
            "destination": request.destination,
            "candidate_count": result.candidates,
            "read_count": len(result.notes),
            "reason": result.reason,
            "input_summary": f"查询{request.destination}的小红书资料。",
            "output_summary": summaries[result.outcome],
            "notes": [note.model_dump(mode="json") for note in result.notes],
        },
    )
    return event
