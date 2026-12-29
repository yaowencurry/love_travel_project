"""将一次咨询与继续执行分开。只判断本轮范围，不读取往轮的限制或模型生成的文字。"""
from __future__ import annotations

import re

from travel_agent.agent_models import AgentStage, DecisionCard, DecisionItem, ModelDecision

# 模型负责理解一般咨询意图。明确禁止制定行程时还需服务端保护，兼容没有范围字段的旧响应。
# 限定动词和宾语，避免把“不用预订”“不要做高强度规划”等局部偏好扩大到整个任务。
_HOLD = re.compile(
    r"(?:不要|不用|别|不必|暂不|先不|停止|无需)(?:再|急着|继续|直接|现在)?"
    r"(?:做|给出|生成|制定|展开|编排|输出|安排|写)?(?:整份|整个|完整|具体|详细|正式|全程)?"
    r"(?:的)?(?:旅行计划|行程规划|行程单|行程表|行程|规划|方案)(?=$|[\s，。！？、,.!？?；;])"
)


def advice_only(message: str, decision: ModelDecision) -> bool:
    """直接答复后才暂停，工具请求本身还不是给用户的回答。"""
    return decision.requested_tool is None and (decision.advice_only or bool(_HOLD.search(message)))


def continuation_card(stage: AgentStage) -> DecisionCard:
    """保留直接回复入口。即使咨询前处于最终确认，继续时也必须先复核方案。"""
    resume: AgentStage = "plan_draft" if stage == "final_confirmation" else stage
    item = DecisionItem(
        title="接下来怎么安排？",
        summary="可以继续追问，也可以开始排具体行程。",
        recommended_option="继续规划",
        options=["继续规划"],
        placeholder="例如：如果想留出午休呢？",
    )
    return DecisionCard(
        stage=resume, title=item.title, summary=item.summary or "",
        recommended_action=item.recommended_option, options=item.options, decision_items=[item],
    )


# 咨询的后续操作已由“继续规划”入口提供。仅处理独立的尾段邀约，保留正文中的
# 逐日比较、天气风险、缺报说明和用户明确要求的规划问题，不生成替代天气文案。
_DATE_QUESTION = re.compile(r"哪几?天|几号|何时|几月|哪一[天日]|日期|出行时间|玩几天|待几天|具体时间")
_WEATHER_TOPIC = re.compile(r"天气|气温|气象|降水|下雨|下雪|预报|冷不冷|热不热|穿什么")
_PLANNING_REQUEST = re.compile(r"帮我安排|帮我规划|制定行程|规划一下|做个行程|查价|查票|预订")


def finish_week_advice(question: str, answer: str, has_week_forecast: bool) -> str:
    """已取得自然周预报且模型已选择只咨询时，移除末尾额外索要出行日期的邀请。"""
    if not has_week_forecast or not _WEATHER_TOPIC.search(question) or _PLANNING_REQUEST.search(question):
        return answer
    body, _, closing = answer.rstrip().rpartition("\n")
    if not body.strip() or not re.search(r"℃|°C|度|降水|晴|雨|雪", body):
        return answer
    # 有数值或天气证据的段落仍是答案的一部分，禁止截断或改写其中的事实。
    if re.search(r"\d|℃|°C|降水|预报|晴|雨|雪", closing):
        return answer
    if _DATE_QUESTION.search(closing) and re.search(r"[？?]|告诉我|请提供", closing):
        return body.rstrip()
    return answer
