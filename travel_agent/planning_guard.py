"""跨轮检查规划是否仍有进展。一次模型调用的复核次数由 AgentLoopRefiner 单独控制。"""
from __future__ import annotations

from .agent_models import AgentSession, DecisionCard, ModelDecision, PlanningCheckpoint
from .consultation import continuation_card
from .decision_policy import DecisionPolicy


class PlanningStalled(Exception):
    """保留上次有效快照，交还文字输入框，不能再用原来的按钮重复发送。"""


def check_progress(session: AgentSession, card: DecisionCard, *, repair: bool = False) -> None:
    """只比较题意和可选内容，不依赖随机 ID、推荐顺序、模型的解释文案。"""
    # 分类只使用题名。摘要或选项里提到住宿、餐饮，不代表问题本身是住宿或餐饮。
    topics = sorted((item.topic or item.title) if session.intent else DecisionPolicy.topic(item.title) for item in card.decision_items)
    choices = sorted({option.strip() for item in card.decision_items for option in item.options})
    request = session.trip_request
    constraints = ((request.origin, request.destination, request.days, request.travelers, request.budget_cny)
                   if request else None)
    current = PlanningCheckpoint(stage=card.stage, topics=topics or [card.title], choices=choices, repair=repair,
                                 answered_topics=sorted(session.answered_decisions), constraints=constraints,
                                 travel_date=session.answered_decisions.get("travel_date"))
    recent = session.planning_checkpoints
    # 不只检查紧邻的上一题。相同条件下，最近三次之内又回到原题也算重复。
    repeated = current in recent
    # 连续换推荐措辞不能绕过上限。若用户修改了日期、预算或其他已确认条件，重新计数。
    rephrased = len(recent) == 3 and all(
        item.model_copy(update={"choices": choices}) == current for item in recent
    )
    # 即使模型每轮换一种错误，也不能无休止地让用户代替模型纠错。
    exhausted = repair and len(recent) >= 2 and all(item.repair for item in recent[-2:])
    if repeated or rephrased or exhausted:
        detail = card.summary if repair else "、".join(item.title for item in card.decision_items)
        raise PlanningStalled(f"规划没有继续推进，已停止重复提问。尚未解决的问题是「{detail or card.title}」。"
                              "已保留之前的内容，请直接写下需要调整的要求。")
    # 只保留最近三次。重启后仍能识别，完成或失败后开始新一轮。
    session.planning_checkpoints = [*recent[-2:], current]


def next_card(session: AgentSession, decision: ModelDecision, policy: DecisionPolicy,
              *, consultation: bool) -> DecisionCard | None:
    """决定是否真的需要用户回答。交付、自动推进、咨询和模型纠错共用同一处判断。"""
    if consultation:
        card = continuation_card(session.stage)
        # 语义识别只说明本轮想做什么，不能证明执行已经有进展。旧版和新版都核对上次入口。
        _check_continuation(session, card, evidence_refused=decision._evidence_refused)
        return card
    if decision.stage == "error":
        raise PlanningStalled("本轮未生成可用行程，请补充或修改要求。")
    if decision.stage == "final_confirmation" or not decision.decision_required:
        return None
    card = policy.decision_card(decision, session)
    if card:
        check_progress(session, card)
    return card


def _check_continuation(session: AgentSession, card: DecisionCard, *, evidence_refused: bool) -> None:
    """允许反复咨询。只有用户选择继续规划，模型却再次停在同一入口时才结束等待。"""
    message = next((m.content.strip() for m in reversed(session.messages) if m.role == "user"), "")
    # 单独的“继续规划”也可能是一次全新的要求，只有上一题确实是继续入口才拦截。
    previous = next((e for e in reversed(session.events)
                     if e.event in {"agent.decision_required", "agent.completed", "agent.error"}), None)
    if not previous or previous.data.get("title") != card.title:
        return
    if (message == card.recommended_action
            or (card.title, card.recommended_action) in DecisionPolicy.parse_decision_message(message)):
        if evidence_refused:
            # 不展示未经核实的推荐或模型原稿，给出可直接输入的恢复方式。
            raise PlanningStalled("吃住建议未通过核实，暂时没能生成可单独使用的路线。"
                                  "已停止重复确认，你可以直接回复“只排游玩和交通”。")
        raise PlanningStalled("你已选择继续规划，但还没有生成新行程。已停止重复确认，请直接补充或修改要求。")
