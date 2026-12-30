from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

from travel_agent import review_questions as review
from travel_agent.draft_review import draft_issues
from .schedule_checks import Deadline, connection_issues, deadline_issues
from .revision import route_gaps, stale_route
from .destination_switch import conflicts_with_destination
from .run_metrics import count
from travel_agent.planning_control import pause_point
from travel_agent.travel_context import DateRange, WeatherContext
from travel_agent.weather_review import weather_issues
from travel_agent.agent_models import AgentSession, AgentStage, DecisionCard, DecisionItem, ModelDecision, PlanningTool, PlanBlock


DecisionFn = Callable[[dict], Awaitable[ModelDecision]]
ThinkingFn = Callable[..., None]


class PlanningPaused(Exception):
    """达到决策上限时保留上一版，交还用户选择，禁止把冲突草稿当作已确认方案。"""

    def __init__(self, message: str | list[review.ReviewIssue], *, expected_dates: DateRange | None = None,
                 expected_days: int | None = None, expected_budget: int | None = None) -> None:
        # 兼容已存的纯文本错误；新复核始终带着结构化问题进入暂停卡。
        self.issues = review.archived_issues(message) if isinstance(message, str) else message
        super().__init__("。".join(issue.explanation for issue in self.issues))
        self.expected_dates = expected_dates
        self.expected_days = expected_days
        self.expected_budget = expected_budget

    def card(self, stage: AgentStage) -> DecisionCard:
        """重试卡与最终确认卡分开，避免用户点击重试却直接生成订单。"""
        # 如果复核后仍有日期冲突，直接给出可编辑的日期题，避免重复发送相同的重试指令。
        if self.expected_dates:
            dates = self.expected_dates
            summary = f"你之前选的是 {dates.start} 至 {dates.end}，草案日期不同。请重新选择出发和返回的日期、时段。"
            action = "请选择出行时间"
            item = DecisionItem(title="出行时间", summary=summary, input_type="date_range",
                                recommended_option=action, options=[])
            return DecisionCard(stage=stage, title="请核对出行时间", summary=summary,
                                recommended_action=action, options=[], decision_items=[item])
        # 显示发生冲突的具体值，复用已有逐题确认交互，不再让用户盲目重试。
        items = []
        if self.expected_days:
            value = f"{self.expected_days} 天"
            items.append(DecisionItem(title="行程天数", summary=f"你之前说的是 {value}，草案的天数不同。可以沿用原天数，也可以改。",
                                      recommended_option="", options=[value], placeholder="例如 2 天"))
        if self.expected_budget:
            value = f"{self.expected_budget} 元"
            items.append(DecisionItem(title="总预算", summary=f"你之前的总预算是 {value}，草案用了不同的金额。这里填所有人的全程总花费。",
                                      recommended_option="", options=[value], placeholder="例如 1800"))
        if items:
            return DecisionCard(stage=stage, title="请核对行程要求", summary=str(self),
                                recommended_action=items[0].recommended_option, decision_items=items)
        question = review.review_question(self.issues)
        options = list(question.options)
        item = DecisionItem(title=question.title, summary=question.summary, options=options,
                            recommended_option=options[0], placeholder=question.placeholder)
        return DecisionCard(stage=stage, title=item.title, summary=question.summary,
                            recommended_action=options[0], options=options, decision_items=[item])


class AgentLoopRefiner:
    refine_stages: set[AgentStage] = {"plan_draft", "budget_tradeoff", "final_confirmation"}
    max_iterations = 3

    async def refine(
        self,
        *,
        session: AgentSession,
        stage: AgentStage,
        payload: dict,
        decision: ModelDecision,
        decide: DecisionFn,
        emit_thinking: ThinkingFn,
        observe: Callable[[PlanningTool], Awaitable[None]] | None = None,
        emit_block: Callable[[AgentSession, PlanBlock], None] | None = None,
    ) -> ModelDecision:
        """工具请求和纠错共享阶段预算。每次复核最新输出，未通过前不提交快照。"""
        available = list(payload.get("available_tools", []))
        observations: list[str] = []
        for iteration in range(1, self.max_iterations + 1):
            if asyncio.current_task().cancelling():
                raise asyncio.CancelledError
            # 模型不能替用户确认，也不能通过修改阶段名跳过本阶段复核。
            if decision.stage == "completed":
                decision.stage = "final_confirmation"
            tool = decision.requested_tool
            if tool:
                issues = [review.TOOLS]
            else:
                review_stage = decision.stage if decision.stage in self.refine_stages else stage
                issues = self.review_issues(review_stage, payload, decision)
                # 换址冲突独立于引用检查，最后一次清理引用也不能使旧地点通过复核。
                conflict = conflicts_with_destination(session, decision)
                # 引用可以无损移除。最后一次仅保留可逐字验证的来源，再检查剩余冲突。
                if iteration == self.max_iterations and issues:
                    sources = {note.get("note_id"): note.get("excerpt") or "" for note in payload.get("note_sources", [])}
                    for day in decision.itinerary:
                        day.citations = [item for item in day.citations if item.quote.strip()
                                         and item.quote in sources.get(item.note_id, "")]
                    issues = self.review_issues(review_stage, payload, decision)
                if conflict and review.STALE_ROUTE not in issues:
                    issues.append(review.STALE_ROUTE)
                if not issues:
                    return decision
                if iteration == 1 and emit_block and decision.itinerary and review.STALE_ROUTE not in issues and review.NO_VISIT not in issues:
                    emit_block(session, PlanBlock(stage=review_stage, kind="itinerary", title="行程草案",
                        summary="正在核对：" + "。".join(i.explanation for i in issues),
                        payload={"itinerary": [day.model_dump(mode="json", exclude={"citations"})
                                               for day in decision.itinerary]}))
            if iteration == self.max_iterations:
                dates = (payload.get("temporal_context") or {}).get("date_range")
                expected = DateRange.model_validate(dates) if review.DATES in issues and dates else None
                request = payload.get("resolved_request") or {}
                raise PlanningPaused(
                    issues, expected_dates=expected,
                    expected_days=request.get("days") if review.DAYS in issues else None,
                    expected_budget=request.get("budget_cny") if review.BUDGET in issues else None,
                )
            count("plan.tool" if tool else "plan.refine")
            # 对外进度不展示工具名和纠错命令。模型仍会收到原始指令及查询结果。
            instructions = [issue.instruction for issue in issues]
            evidence = [issue.explanation for issue in issues]
            if tool and tool in available and observe:
                available.remove(tool)
                try:
                    await asyncio.wait_for(observe(tool), timeout=15)
                    evidence = ["已补查资料，正在核对行程"]
                    instructions = [f"已查询 {tool}，依据返回结果重新规划，空结果需注明"]
                except (TimeoutError, OSError, RuntimeError):
                    evidence = ["暂时查不到更多资料，正在核对已有信息"]
                    instructions = [f"{tool} 暂不可用，请说明缺口并依据已有资料规划"]
                # 下一次纠错也要记住前一次工具失败，避免模型在第三轮填补虚构来源。
                observations.extend(instructions)
                # 放在工具的 wait_for 之外，避免用户暂停导致已完成的补查被判超时。
                await pause_point()
            if asyncio.current_task().cancelling():
                raise asyncio.CancelledError
            emit_thinking(session, stage=stage, phase="loop_refine", iteration=iteration + 1,
                          title="补查资料并复核方案" if tool else "复核方案",
                          summary="。".join(evidence), evidence=evidence, status="running")
            # 最后一次只能提交结论，避免查完工具却没有剩余决策次数。
            followup = self.refine_payload(payload, decision, instructions, iteration + 1)
            followup["agent_loop"]["observations"] = observations.copy()
            followup["available_tools"] = available.copy() if iteration + 1 < self.max_iterations else []
            decision = await decide(followup)

    def review_issues(self, stage: AgentStage, payload: dict, decision: ModelDecision) -> list[review.ReviewIssue]:
        """只为可定位的矛盾追加模型调用。增量阶段可以继承上一版的行程。"""
        if stage not in self.refine_stages:
            return []
        issues = draft_issues(decision)
        # 空行程由下方缺失检查处理。已有活动的游览任务须在交付前补齐可核验的具体去处。
        from .visit_quality import needs_visits
        intent = payload.get("turn_intent") or {}
        if intent.get("sightseeing") is not False and needs_visits(
            decision, sightseeing=bool(intent.get("sightseeing")), destination=(intent.get("facts") or {}).get("destination")
        ):
            issues.append(review.NO_VISIT)
        # 仅使用当前工具证据，复用已有纠错上限，不让模型用自报的晴天跳过复核。
        # 查询整周天气时，周一并不等于出行第一天，不能把这几天按序套用到未定日期的行程。
        week_only = (payload.get("temporal_context") or {}).get("forecast_range")
        if payload.get("weather_context") and decision.itinerary and not week_only:
            issues.extend(weather_issues(WeatherContext.model_validate(payload["weather_context"]), decision))
        previous = payload.get("latest_snapshot") or {}
        request = payload.get("resolved_request") or {}
        days = decision.itinerary
        # 在发布前检查同日冲突、接驳时长和用户明确的时间限制，标题或摘要不能代替实际安排。
        slots = {d.day: (d.morning, d.afternoon, d.evening) for d in days}
        issues.extend(connection_issues(slots, decision.connections))
        if days and (limit := (payload.get("turn_intent") or {}).get("deadline")):
            issues.extend(deadline_issues([Deadline.model_validate(limit)], decision.connections, slots))
        if stale_route(decision, payload):
            issues.append(review.STALE_ROUTE)
        if not days and not previous.get("itinerary"):
            issues.append(review.MISSING)
        expected_days = request.get("days") or (decision.extracted_request.days if decision.extracted_request else None)
        day_numbers = [day.day for day in days] or [day["day"] for day in previous.get("itinerary", [])]
        # 同时校验需求字段和每天的编号，否则模型可能交出两天的日程却在需求里写一天。
        wrong_count = bool(day_numbers and expected_days and sorted(day_numbers) != list(range(1, expected_days + 1)))
        wrong_request = decision.extracted_request and expected_days and decision.extracted_request.days != expected_days
        if wrong_count or wrong_request:
            issues.append(review.DAYS)
        dates = (payload.get("temporal_context") or {}).get("date_range")
        proposed = decision.temporal_context and decision.temporal_context.date_range
        if dates and proposed and (str(proposed.start), str(proposed.end)) != (dates["start"], dates["end"]):
            issues.append(review.DATES)
        # 人均口径要按本轮模型确认的人数换算，不能用更新人数前的乘积反向要求用户改预算。
        expected_budget = request.get("budget_cny")
        limit = payload.get("budget_state")
        if limit and limit["scope"] == "per_person" and decision.extracted_request:
            expected_budget = limit["amount"] * decision.extracted_request.travelers
        if expected_budget and decision.extracted_request and decision.extracted_request.budget_cny != expected_budget:
            issues.append(review.BUDGET)
        if "quotes" in payload:
            allowed = {quote["id"] for options in payload["quotes"].values() if isinstance(options, list)
                       for quote in options if isinstance(quote, dict) and "id" in quote}
            if set(decision.selected_quote_ids) - allowed:
                issues.append(review.QUOTE)
        sources = {note.get("note_id"): note.get("excerpt") or "" for note in payload.get("note_sources", [])}
        if any(not c.quote.strip() or c.quote not in sources.get(c.note_id, "") for d in days for c in d.citations):
            issues.append(review.NOTE)
        return issues

    def refine_payload(self, payload: dict, decision: ModelDecision, issues: list[str], iteration: int) -> dict:
        refined = dict(payload)
        # 给出可执行的目标值，避免模型把上一版快照当成当前要求再修回去。
        request = payload.get("resolved_request") or {}
        corrections = issues.copy()
        if review.STALE_ROUTE.instruction in issues:
            # 同样的泛化指令反复发给模型无法解释究竟错在哪个时段。只反馈仍未满足的条件。
            gaps = route_gaps(decision, payload.get("turn_intent") or {})
            # 只记录固定分类，不保存被拒的模型草稿、景点名称、时间或用户原文。
            for reason, items in (("missing", gaps.missing), ("removed", gaps.removed), ("excluded", gaps.excluded)):
                if items:
                    count("route." + reason)
            if not (gaps.missing or gaps.removed or gaps.excluded):
                count("route.unchanged" if decision.itinerary else "route.empty")
            origin = ((payload.get("turn_intent") or {}).get("facts") or {}).get("origin")
            corrections.extend(gaps.instructions(origin))
            if request.get("destination"):
                corrections.append(f"以{request['destination']}为目的地核对实际游览地点，不能只改标题")
        if review.DAYS.instruction in issues and request.get("days"):
            corrections.append(f"按 {request['days']} 天逐日排列，并同步行程天数")
        if review.BUDGET.instruction in issues and request.get("budget_cny"):
            corrections.append(f"全程预算上限为 {request['budget_cny']} 元")
        refined["agent_loop"] = {
            "iteration": iteration,
            "max_iterations": self.max_iterations,
            "instruction": "仅修正以下问题：" + "；".join(corrections),
            "previous_itinerary": [day.model_dump(mode="json") for day in decision.itinerary],
            "previous_decision_summary": decision.summary,
            "previous_selected_quote_ids": decision.selected_quote_ids,
        }
        return refined
