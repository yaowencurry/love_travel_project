"""在有范围、未选目的地时只交付比较和单选题，后续规划仍走原有行程链路。"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING

from .agent_models import AgentSession, DecisionItem, ModelDecision
from .destination_intent import is_area
from .planning_guard import PlanningStalled

if TYPE_CHECKING:
    from .agent import AgentService
    from .context_builder import AgentStageContext

POLICY = (
    "本轮仅比较目的地，禁止排逐日行程、填 extracted_request、查价、推荐商户或住宿片区。"
    "考虑季节、同行人、预算使用优先级和出发地，说明为何首推它。不代用户确认出发城市。"
    "stage=requirements_review，message 用一两句说明针对这个家庭或同行人的筛选原则。"
    "destination_options 给出 3 个不同的具体目的地（用户限定范围时仅比较他指定的选项），首个是首推。"
    "每项 name 为可直接选的地名，highlight 为代表景点全名，reason 具体解释在那里能做什么、为何适合本次需求，"
    "tradeoff 说最影响选择的一个缺点。用户想换一批则排除 offered。不要在正文重复列表。"
    "优先依据资料，也可以用稳定地理知识给出待核实的建议。不可伪造已查证、开放、预约、天气、价格和准确车程。"
    "summary 简述本轮目的。不需要 decision_items，程序根据实际候选生成单选。"
)


def discovery_context(session: AgentSession, ctx: AgentStageContext) -> str:
    """只用地理范围搜公开攻略，零结果时改用更聚焦的文旅查询。不得外发原对话或预算。"""
    intent = session.intent
    area = intent.destination_choice.region
    origin = intent.facts.origin or session.origin_hint
    if not area or area in {"附近", "周边", "未定", "待定", "不限"}:
        area = f"{origin}周边" if origin else ""
    ctx.payload.update(interaction_policy=POLICY, latest_snapshot=None, travel_references=[],
                       destination_discovery=True, available_tools=[])
    # 范围必须来自公开地名字段。未确定地理范围时先问出发地，避免查询空字串。
    return area if re.fullmatch(r"[a-zA-Z\u3400-\u9fff· -]{2,32}", area) else ""


def destination_question(session: AgentSession, decision: ModelDecision, *, researched: bool) -> ModelDecision | None:
    """重新构造待选消息，丢弃模型越过决策阶段输出的日程、推荐商户和隐含选择。"""
    choice = session.intent.destination_choice
    options = decision.destination_options
    names = [o.name.strip() for o in options]
    if (not 2 <= len(names) <= 4 or len(set(names)) != len(names)
            or any(not n or is_area(n) for n in names)
            or (choice.refresh and set(names).intersection(choice.offered))
            or any(not all(v.strip() for v in [o.highlight, o.reason, o.tradeoff]) for o in options)):
        return None
    # 越级生成的逐日正文不能在比较阶段泄露，只展示通过证据审核的候选内容。
    paragraphs = [] if decision.itinerary or decision.extracted_request else [decision.message.strip()]
    for index, option in enumerate(options, 1):
        label = "（首推）" if index == 1 else ""
        paragraphs.append(f"{index}. {option.name}{label} · {option.highlight}\n{option.reason}\n{option.tradeoff}")
    if not researched:
        paragraphs.append("这些是选址建议，开放安排、预约和费用还没核实。")
    choices = [*names, "换一批目的地", "你帮我决定"]
    question = DecisionItem(topic="destination", title="你更想去哪儿？", options=choices,
                            summary="选好后再安排每天怎么玩，也可以直接说其他地方。",
                            recommended_option=names[0], placeholder="也可以写下你想去的地方或新的要求")
    choice.offered = names
    return ModelDecision(stage="requirements_review", message="\n\n".join(paragraphs),
                         summary=question.summary, decision_title=question.title, recommended_action=names[0],
                         options=choices, decision_items=[question], decision_required=True)


async def propose(service: AgentService, session: AgentSession, ctx: AgentStageContext) -> ModelDecision:
    """独立决策边界。模型跳过推荐时只纠正一次，失败也不能把空计划发布为完成。"""
    payload = ctx.payload
    if not (session.intent.destination_choice.region or session.intent.facts.origin or session.origin_hint):
        title = "你打算从哪里出发？"
        return ModelDecision(stage="requirements_review", message="先定出发地，我再按路程和偏好推荐几个去处。",
                             summary="先确认出发城市", decision_title=title, options=[], recommended_action="",
                             decision_items=[DecisionItem(topic="origin", title=title)])
    for _ in range(2):
        decision = await service._decide_with_progress(session, stage="requirements_review", payload=payload)
        researched = bool(payload.get("travel_references") or payload.get("note_sources"))
        if question := destination_question(session, decision, researched=researched):
            return question
        payload = {**payload, "interaction_policy": POLICY + "上次缺少有效候选。请补齐不同地名、代表景点、理由和取舍。"}
    raise PlanningStalled("暂时没找到足够的可比较目的地。可以换个范围，或直接告诉我想去的地方。")
