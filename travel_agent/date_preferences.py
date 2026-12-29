"""区分咨询阶段的出行偏好与真正确定的旅行日期。"""
from __future__ import annotations

import re

from travel_agent.agent_models import AgentSession, DecisionItem

# 只根据用户自己的明确表达放宽日期要求。普通“周末出行”仍可由日历继续确认。
_DEFER = re.compile(
    r"(?:日期|日子|时间|哪天)(?:目前|暂时|暂|还|先|尚|都|也|具体|以后|之后|再|晚点)*"
    r"(?:没(?:有)?(?:定|确定|想好)|不(?:定|确定|选|填|知道)|未(?:定|确定)|待定|再定|回头定|均可|灵活)"
    r"|(?:先不|暂不|还没|尚未|不用|不急着)(?:确定|选|定|填)(?:具体)?(?:日期|时间|哪天)"
)


def defers_dates(session: AgentSession | None) -> bool:
    """仅针对本轮追问。已有具体答案时不把日期回退为模糊偏好。"""
    if session is None or session.answered_decisions.get("travel_date"):
        return False
    latest = next((m.content for m in reversed(session.messages) if m.role == "user"), "")
    return bool(_DEFER.search(latest))


def flexible_window() -> DecisionItem:
    """只收集粗略偏好，不能把“暂不确定”作为已确认的起止日期记账。"""
    return DecisionItem(
        title="出行时段偏好",
        summary="可以先比较不同安排，日期确定后再核对车次和房价。",
        recommended_option="暂不确定",
        options=["工作日", "周末", "暂不确定"],
        placeholder="例如：下个月，尽量避开节假日",
    )
