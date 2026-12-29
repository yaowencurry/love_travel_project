"""超时仅报告可恢复的真实状态，不追加行程、照片、餐费或报价。"""
from .agent_models import AgentSession


def timeout_reason(session: AgentSession) -> str:
    """只有快照确实包含日程时才能告诉用户草案仍然可用。"""
    saved = "已有行程草案" if any(s.itinerary for s in session.snapshots) else "已提交的旅行要求"
    return f"模型调用超时，未生成新方案。已保留{saved}，请稍后重试。"
