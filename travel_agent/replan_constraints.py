"""在查天气、报价和复核前统一解析行程变更。旧任务无需迁移或改写历史消息。"""
from __future__ import annotations

import re
from datetime import timedelta

from .agent_models import AgentSession, ChatMessage
from .briefing.limits_update import revise
from .decision_policy import DecisionPolicy
from .models import TripRequest
from .travel_context import TravelContextProvider, TravelEnvironmentContext
from .trip_duration import trip_duration_days


def _budget_message(text: str) -> str:
    """把明确的整团预算转成预览已有的金额格式。原消息仍原样交给模型。"""
    # 旧版“重新规划”只有一个自由输入框。仅兼容卡片内的独立金额，不猜普通聊天、
    # 选项序号、酒店房价或孩子身高。新卡片直接标明总预算，允许填写元或纯数字。
    for title, value in DecisionPolicy.parse_decision_message(text):
        if title in {"重新规划", "总预算", "预算上限", "预算偏好", "预算金额"}:
            amount = re.fullmatch(r"([1-9]\d{0,6})\s*元?", value)
            if amount and (title != "重新规划" or int(amount[1]) >= 100):
                return f"{text}\n总预算改为{amount[1]}元"
    # 兼容“预算改成5000”省略元的写法。只认独立的预算要求，不截取分项或单位。
    return re.sub(
        r"(^|[，。！,、\s：:])(?:总)?预算\s*(?:改成|改为|调整为|提高到|降到|控制在|为|是|：|:)?\s*"
        r"([1-9]\d{0,6})(?:\s*元)?(?=$|[，。！,、\s])",
        r"\1总预算改为\2元", text,
    )


def _pending_messages(session: AgentSession, text: str) -> list[ChatMessage]:
    """上一次成功回复前的变更已入库。只重放之后因暂停而未被采纳的输入。"""
    pending = []
    for message in reversed(session.messages):
        if message.role == "assistant":
            break
        if message.role == "user":
            pending.append(message)
    pending.reverse()
    if text and (not pending or pending[-1].content != text):
        pending.append(ChatMessage(role="user", content=text))
    return pending


def resolve_constraints(
    provider: TravelContextProvider, session: AgentSession, request: TripRequest | None,
    history: list[str], text: str,
) -> tuple[TripRequest | None, TravelEnvironmentContext]:
    """同一条消息以明确起止日为准。之后单改天数则保留出发日，重算结束日期。"""
    pending = _pending_messages(session, text)
    if request:
        # 按时间顺序合并，旧卡片金额不能覆盖用户随后改过的总预算或人均预算。
        # 归一化历史中的卡片和简写，避免新金额在回答下一题后又被更早的完整写法覆盖。
        if session.budget_state is not None:
            # 联网对话中，只有模型核对过的用户指令能够改预算。人数仍复用原有计算，
            # 仅预览/未接入模型的独立调用保留旧卡片的确定性计算。
            from .briefing.limits_update import revised_people
            size = revised_people(request, history)
            limit = session.budget_state.limit
            request = request.model_copy(update={"travelers": size, "budget_cny": limit.total(size) if limit else None})
        else:
            request = revise(request, [_budget_message(message) for message in history[-16:]])

    environment = provider.build(user_message=text, request=request)
    duration = None
    # 追问“下周呢”时已有新的查询范围，不能回退到上次的日期。重放历史也保留原消息的自然周。
    if not environment.temporal_context.weather_dates:
        # 从新到旧找最近的出发日。相对日期以原消息发送时间为准，跨周重试不漂移。
        for message in reversed(pending):
            if message.content != text:
                environment = provider.build(user_message=message.content, request=request,
                                             reference_time=message.created_at)
                if environment.temporal_context.weather_dates:
                    break
            # 天数题允许直接填数字。其他题的号码、金额不作为天数。
            for title, value in DecisionPolicy.parse_decision_message(message.content):
                if title == "行程天数" and value.isdecimal():
                    duration = duration or trip_duration_days(value + "天")
            duration = duration or trip_duration_days(message.content)
        else:
            # 旧行程只提供日期锚点，避免把已交付方案之前的天数再次作为新要求。
            for prior in reversed(session.messages):
                if prior.role != "user" or prior in pending:
                    continue
                old = provider.build(user_message=prior.content, request=request, reference_time=prior.created_at)
                if old.temporal_context.weather_dates:
                    environment = old
                    duration = duration or (request.days if request else None)
                    break
    dates = environment.temporal_context.date_range
    if duration and dates and (dates.end - dates.start).days + 1 != duration:
        # 用明确日期重新构建，保证日期说明、节假日、天气及复核共享同一时间段。
        end = dates.start + timedelta(days=duration - 1)
        start_period = "下午" if dates.start_period == "afternoon" else "上午"
        end_period = "上午" if dates.end_period == "morning" else "下午"
        environment = provider.build(user_message=f"{dates.start} {start_period} - {end} {end_period}",
                                     request=request)
    if dates and not duration:
        duration = (dates.end - dates.start).days + 1
    if request and duration and 1 <= duration <= 30:
        request = request.model_copy(update={"days": duration})
    return request, environment
