from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import datetime, timezone
import os

from travel_agent import plan_view, planning_lifecycle
from travel_agent.planning_control import PlanningRun, PlanningTasks, pause_point
from travel_agent.harness.review import examine
from travel_agent.recommendation_policy import Sources, bind_recommendations
from travel_agent.budget_intent import apply_budget
from travel_agent.harness.models import Check
from travel_agent.deals.dialogue import decide_with_prices
from travel_agent.deals.models import Results
from travel_agent.deals.hotel_discovery import ReviewLink
from travel_agent.deals.nearby_stays import HotelPlace
from travel_agent.booking import BookingProvider, MockBookingProvider
from travel_agent.review_questions import STALLED
from travel_agent.agent_loop import AgentLoopRefiner, PlanningPaused
from travel_agent.planning_guard import PlanningStalled, check_progress, next_card
from travel_agent.agent_models import (
    AgentAction,
    AgentEvent,
    AgentSession,
    AgentSnapshot,
    AgentStage,
    ChatMessage,
    DecisionCard,
    ModelDecision,
    PlanBlock,
)
from travel_agent.consultation import advice_only
from travel_agent.context_builder import AgentContextBuilder
from travel_agent.decision_policy import DecisionPolicy
from travel_agent.delivery import build_delivery, validate_delivery
from .stage_context import finish_advice, prepare_context, refine_plan, requested_question
from .run_metrics import answer_published
from travel_agent.revision import Published
from travel_agent.eventing import AgentEventPublisher
from travel_agent.llm import FallbackModelClient, OpenAIChatClient
from travel_agent.model_runner import ModelDecisionTimeoutError, ModelRunner
from travel_agent.models import (
    QuoteOption,
    TripRequest,
)
from travel_agent.plan_store import JsonPlanStore, PlanStore
from travel_agent.research import TravelResearchProvider
from travel_agent.timeout_fallback import timeout_reason
from travel_agent.tools import TravelTools
from travel_agent.xhs import XhsResearchProvider


NEXT_STAGE: dict[AgentStage, AgentStage] = {
    "requirements_review": "plan_draft",
    "plan_draft": "budget_tradeoff",
    "budget_tradeoff": "final_confirmation",
    "final_confirmation": "completed",
}

ACTION_LABELS = {
    AgentAction.CONFIRM: "确认继续",
    AgentAction.ACCEPT: "采纳推荐",
    AgentAction.REVISE: "要求调整",
}

class AgentService:
    _final_confirmation_card = staticmethod(DecisionPolicy.final_confirmation_card)

    def __init__(
        self,
        model_client: OpenAIChatClient | None = None,
        tools: TravelTools | None = None,
        research_provider: TravelResearchProvider | None = None,
        xhs_research_provider: XhsResearchProvider | None = None,
        booking_provider: BookingProvider | None = None,
        plan_store: PlanStore | None = None,
        progress_interval_seconds: float = 2.0,
    ) -> None:
        self.model_client = model_client or FallbackModelClient()
        self.tools = tools or TravelTools()
        self.context_builder = AgentContextBuilder(
            tools=self.tools,
            research_provider=research_provider,
            xhs_research_provider=xhs_research_provider,
        )
        self.loop_refiner = AgentLoopRefiner()
        self.decision_policy = DecisionPolicy()
        self.event_publisher = AgentEventPublisher()
        self.booking_provider = booking_provider or MockBookingProvider()
        self.plan_store = plan_store or JsonPlanStore()
        self.progress_interval_seconds = float(os.getenv("TRAVEL_AGENT_PROGRESS_INTERVAL_SECONDS", str(progress_interval_seconds)))
        self.model_timeout_seconds = float(os.getenv("TRAVEL_AGENT_MODEL_TIMEOUT_SECONDS", "120"))
        self.model_runner = ModelRunner(
            model_client=self.model_client,
            timeout_seconds=self.model_timeout_seconds,
            progress_interval_seconds=self.progress_interval_seconds,
        )
        self.sessions: dict[str, AgentSession] = {}
        self.subscribers: dict[str, list[asyncio.Queue[AgentEvent]]] = {}
        self.planning = PlanningTasks()
        self.tasks = self.planning.tasks  # 保留现有服务调用方按会话等待任务的接口。

    async def create_session(self, message: str, *, origin_hint: str | None = None) -> AgentSession:
        session = AgentSession(origin_hint=origin_hint, messages=[ChatMessage(role="user", content=message)])
        self.sessions[session.id] = session
        self._emit(session, "session.created", {"session_id": session.id})
        self._persist(session)
        self.planning.schedule(session, self._run_stage(session, "requirements_review", user_message=message))
        return deepcopy(session)

    def get_session(self, session_id: str) -> AgentSession:
        return deepcopy(self._require_session(session_id))

    async def add_message(
        self,
        session_id: str,
        *,
        message: str,
        action: AgentAction | None = None,
        decision_id: str | None = None,
    ) -> AgentSession:
        session = self._require_session(session_id)
        if decision_id and (session.pending_decision is None or decision_id != session.pending_decision.id):
            raise ValueError("决策项已过期，请刷新会话后重试。")

        self.planning.cancel(session)
        user_text = message or ACTION_LABELS.get(action, "补充建议")
        user_message = ChatMessage(role="user", content=user_text)
        session.messages.append(user_message)
        # 旧适配器没有结构化意图。正式对话等待模型读取，不提前解析卡片或执行预订。
        legacy = not callable(getattr(self.model_client, "read_budget", None))
        if legacy:
            self.decision_policy.record_user_decision(session, user_text)
        self._emit(session, "agent.message", user_message.model_dump(mode="json"))

        decision_context = session.pending_decision
        session.pending_decision = None
        self._touch(session)
        self._persist(session)
        if (
            legacy and session.stage == "final_confirmation"
            and decision_context is not None
            and self.decision_policy.looks_like_final_confirmation(user_text)
        ):
            self._complete_session(session, confirmed=True)
            return deepcopy(session)
        self.planning.schedule(
            session,
            self._run_stage(session, session.stage, user_message=user_text, pending_decision=decision_context),
        )
        return deepcopy(session)

    def pause_planning(self, session_id: str, message_id: str, token: str | None = None) -> AgentEvent:
        """兼容旧暂停地址。新客户端同时校验阶段令牌，防止迟到请求暂停后续阶段。"""
        session = self._require_session(session_id)
        planning_lifecycle.check_message(session, message_id)
        return self._control(session, True, token)

    def resume_planning(self, session_id: str, token: str) -> AgentEvent:
        """只唤醒已暂停的原任务，不添加用户消息、不重新执行阶段，也不代表确认方案。"""
        return self._control(self._require_session(session_id), False, token)

    def _control(self, session: AgentSession, pause: bool, token: str | None) -> AgentEvent:
        run = self.planning.current.get(session.id)
        if not run or session.id in self.model_runner.retry_windows:
            raise ValueError("规划已更新，请查看当前步骤")
        return run.change(session, pause=pause, token=token, save=self._persist,
                          subscribers=self.subscribers.get(session.id, []))

    def _hold(self, session: AgentSession, card: DecisionCard) -> DecisionCard:
        """沿用确认卡协议。即使中断发生在最终确认，也必须先重新规划，不可直接下单。"""
        session.stage = card.stage
        session.pending_decision = card
        self._touch(session)
        self._emit(session, "agent.decision_required", card.model_dump(mode="json"))
        self._persist(session)
        return card

    async def wait_for_idle(self) -> None:
        while True:
            pending = [task for tasks in self.tasks.values() for task in tasks if not task.done()]
            if not pending:
                return
            await asyncio.gather(*pending, return_exceptions=True)

    def subscribe(self, session_id: str):
        """恢复卡在首次订阅时发布，不自动重放模型调用、用户确认或订单。"""
        session = self._require_session(session_id)
        if planning_lifecycle.interrupted(session, self.tasks.get(session.id, ())):
            self._hold(session, planning_lifecycle.hold_card(session, "规划意外中断，可以继续"))
        return planning_lifecycle.subscribe_events(session, self.subscribers.setdefault(session_id, []))

    async def _run_stage(
        self,
        session: AgentSession,
        stage: AgentStage,
        *,
        user_message: str,
        pending_decision: DecisionCard | None = None,
    ) -> None:
        # 已交付后重新规划时，超时不能把旧行程直接当成修改结果重新交付。
        await pause_point()
        published = Published.capture(session)
        previous_request = session.trip_request
        reopened = stage in {"completed", "error"}
        if reopened:
            # 用户主动重开归档或重试失败的规划，不能再次执行旧的预订。
            stage = "plan_draft" if session.snapshots else "requirements_review"
            session.result = None
        session.stage = stage
        session.pending_decision = None
        self._touch(session)
        self._persist(session)
        self._emit(session, "agent.stage", {"stage": stage, "control_id": self.planning.current[session.id].token})
        self._emit_event(self.event_publisher.make_plan_event(session, stage))
        self._emit_thinking(
            session,
            stage=stage,
            phase="stage_start",
            title="开始阶段处理",
            summary=f"进入{stage}阶段，先整理公开上下文和下一步目标。",
            evidence=["用户消息", "当前会话快照", "阶段计划"],
            status="running",
        )

        try:
            if question := await requested_question(self, session, stage, user_message, pending_decision):
                self._apply_decision(session, question)
                return
            stage_context = await prepare_context(self, session, stage, user_message, pending_decision, NEXT_STAGE.get(stage))
            if stage_context.payload.get("destination_discovery"):
                # 未选址时只发布一个问题，禁止进入报价、排程及自动完成的分支。
                from .destination_discovery import propose
                question = await propose(self, session, stage_context)
                self._apply_decision(session, question)
                return
            reply = await decide_with_prices(session, stage, user_message, stage_context, self._decide_with_progress, self._emit_thinking)
            await pause_point()
            reply.checks.extend(stage_context.checks)
            decision = reply.decision
            # 咨询只更新约束和对话。不要因没有必答题自动触发草案、报价或下一轮模型调用。
            if reply.consultation or (decision.advice_only if session.intent else advice_only(user_message, decision)):
                finish_advice(session, user_message, decision, stage_context, published)
                self._apply_decision(session, decision, consultation=True, results=reply.results, checks=reply.checks,
                                     nearby_hotels=reply.nearby_hotels, review_links=reply.review_links)
                return
            decision = await refine_plan(self, session, stage, stage_context, decision)
            if reply.price_notice and reply.price_notice not in decision.message:
                decision.message = reply.price_notice + decision.message
            previous = session.snapshots[-1] if session.snapshots and not session.requires_revision else None
            validate_delivery(decision, session.trip_request, previous)
            # 只在日程已通过复核后发起勾选的查询，避免候选目的地或被否决草稿产生外部请求。
            from .route_research import attach_references
            await attach_references(self, session, decision)
            # 即使决策项全部被去重，自动推进也只允许前进，防止阶段间无限往返。
            if decision.stage in NEXT_STAGE and tuple(NEXT_STAGE).index(decision.stage) < tuple(NEXT_STAGE).index(stage):
                if not decision.decision_required or not self.decision_policy.decision_card(decision, session):
                    raise PlanningPaused([STALLED])
        except PlanningPaused as pause:
            await pause_point()
            if not asyncio.current_task().cancelling():
                session.stage = "plan_draft" if stage == "final_confirmation" else stage
                card = pause.card(session.stage)
                try:
                    check_progress(session, card, repair=True)
                except PlanningStalled as stalled:
                    self._fail_stage(session, stage, stalled)
                    return
                self._hold(session, card)
            return
        except Exception as exc:
            await pause_point()
            if not asyncio.current_task().cancelling():
                if isinstance(exc, ModelDecisionTimeoutError) and (reopened or previous_request != session.trip_request):
                    exc = PlanningStalled("模型响应超时，尚未生成符合新要求的行程。已保留原方案和修改要求，可稍后继续。")
                self._fail_stage(session, stage, exc)
            return
        # 外部客户端即使吞掉取消并迟到返回，也不能提交过期快照。
        if not asyncio.current_task().cancelling():
            self._apply_decision(session, decision, consultation=advice_only(user_message, decision), results=reply.results, checks=reply.checks)

    async def _decide_with_progress(self, session: AgentSession, *, stage: AgentStage, payload: dict) -> ModelDecision:
        # 所有首次决策、查价后的解读与循环复核都经过这里。停在两端才能沿用同一份返回值。
        await pause_point()
        self.model_runner.timeout_seconds = self.model_timeout_seconds
        self.model_runner.progress_interval_seconds = self.progress_interval_seconds
        decision = await self.model_runner.decide(
            session=session,
            stage=stage,
            payload=payload,
            emit=self._emit,
            emit_thinking=self._emit_thinking,
        )
        await pause_point()
        if session.intent:
            session.intent.apply(decision)
        apply_budget(decision, session.budget_state)
        # 所有适配器共用同一个结构校验，覆盖首次咨询、工具回填和中间草案。
        bind_recommendations(decision, Sources.from_context(payload))
        return decision

    def _apply_decision(self, session: AgentSession, decision: ModelDecision, *, consultation: bool = False,
                        results: Results | None = None, checks: list[Check] | None = None,
                        nearby_hotels: list[HotelPlace] | None = None,
                        review_links: list[ReviewLink] | None = None) -> None:
        """咨询只发布答复，不替换当前方案快照，也不接受模型自行跳到下一阶段。"""
        # 有矛盾时仅发布纠正后的答复。不得把错误决策携带的行程、推荐和交易选项写入快照。
        review = examine(session, decision, results)
        if review.correction:
            consultation = True
            decision = decision.model_copy(update={"message": review.correction, "suggestions": []})
        # 在写入正文和快照之前拦截重复卡片。失败走现有中断交互，保留可用的输入框。
        deliver = not consultation and decision.stage == "final_confirmation"
        try:
            card = next_card(session, decision, self.decision_policy, consultation=consultation)
        except PlanningStalled as stalled:
            self._fail_stage(session, session.stage, stalled)
            return
        # 已过滤的可选偏好不能在正文追问。没有新的行程或工具结论时直接推进，不发布空白快照。
        if (session.intent and not consultation and not card and decision.decision_required
                and decision.decision_items and not decision.itinerary and not results
                and decision.stage == session.stage == "requirements_review"):
            self.planning.schedule(session, self._run_stage(session, "plan_draft", user_message=""))
            return
        if not review.correction:
            if not consultation:
                session.stage = decision.stage
            # 假设比较仅由语义层保存用户明确的变更，不能让咨询回复中的假设人数覆盖现有行程。
            if decision.extracted_request and not (session.intent and consultation):
                session.trip_request = self.decision_policy.normalize_decision_request(session, decision)
        assistant_message = ChatMessage(
            nearby_hotels=[] if review.correction else nearby_hotels or [],
            review_links=[] if review.correction else review_links or [],
            role="assistant", content=decision.message, results=results, checks=[*review.checks, *(checks or [])],
            suggestions=[s for s in decision.suggestions if s.name.strip() and s.name in decision.message],
        )
        session.messages.append(assistant_message)
        answer_published()
        if consultation and session.stage == "completed" and session.result:
            self._touch(session)
            self._emit(session, "agent.message", assistant_message.model_dump(mode="json"))
            self._emit(session, "agent.stage", {"stage":"completed","restored":True})
            self._persist(session)
            return
        if consultation and card:
            self._emit(session, "agent.message", assistant_message.model_dump(mode="json"))
            self._hold(session, card)
            return
        snapshot = self._snapshot_from_decision(session, decision)
        if not consultation and decision.itinerary:
            session.requires_revision = False
        session.snapshots.append(snapshot)
        # 最终阶段的完整日程自动交付，真实的业务取舍仍留在此前的需求或预算阶段。
        session.pending_decision = card
        self._touch(session)
        self._emit(session, "agent.message", assistant_message.model_dump(mode="json"))
        for block in snapshot.blocks:
            if block.status == "completed" and not plan_view.has_emitted_block(session, block):
                self._emit_block(session, block)
        self._emit(session, "agent.snapshot", snapshot.model_dump(mode="json"))
        self._emit_thinking(
            session,
            stage=decision.stage,
            phase="model_decision",
            title="形成模型结论",
            summary=decision.summary,
            evidence=["用户约束", "当前方案快照", "工具返回的公开摘要"],
            status="completed",
        )
        if session.pending_decision:
            self._emit(session, "agent.decision_required", session.pending_decision.model_dump(mode="json"))
        self._emit_event(self.event_publisher.make_rationale_event(session, decision, snapshot))
        if decision.stage in {"budget_tradeoff", "final_confirmation"} and (
            not session.intent or session.intent.access.prices
        ):
            self._emit_events(self.event_publisher.make_quote_trace_events(session, snapshot))
        if deliver:
            self._complete_session(session)
            return
        if not session.pending_decision and decision.stage in NEXT_STAGE:
            # 空输入代表系统推进，不能伪造“确认继续”让模型误以为用户已选中方案。
            self.planning.schedule(session, self._run_stage(session, NEXT_STAGE[decision.stage], user_message=""))
        # 持久化最后发出的决策卡事件，重启重放与内存中的待确认状态保持一致。
        self._persist(session)

    def _snapshot_from_decision(self, session: AgentSession, decision: ModelDecision) -> AgentSnapshot:
        previous = session.snapshots[-1] if session.snapshots and not session.requires_revision and not (session.intent and session.intent.reset) else None
        transport_options = previous.transport_options if previous else []
        # 酒店仅呈现当前查询的可核实结果，历史价格保留在对应的旧消息。
        hotel_options: list[QuoteOption] = []
        attraction_options = previous.attraction_options if previous else []

        trip_request = self._trip_request_from_session(session, decision)
        if session.intent and not session.intent.access.prices:
            # 禁止查价时连旧报价和查询轨迹也不生成。已有行程仍可单独回看。
            transport_options, attraction_options = [], []
        elif trip_request and decision.stage in {"plan_draft", "budget_tradeoff", "final_confirmation"}:
            quotes = self.context_builder.quote_payload(trip_request)
            transport_options = [QuoteOption.model_validate(item) for item in quotes["transport_options"]]
            hotel_options = [QuoteOption.model_validate(item) for item in quotes["hotel_options"]]
            attraction_options = [QuoteOption.model_validate(item) for item in quotes["attraction_options"]]

        return plan_view.snapshot_from_decision(decision, previous, transport_options, hotel_options, attraction_options)

    def _complete_session(self, session: AgentSession, *, confirmed: bool = False) -> None:
        latest, request = session.snapshots[-1], self._trip_request_from_session(session)
        if request is None:
            raise RuntimeError("缺少已确认的旅行需求，无法完成方案。")
        # 仅旧版归档明确提交确认后允许走原有模拟预订；自动生成绝不选用默认订单。
        selected_quotes = plan_view.selected_quotes(latest) if confirmed or latest.selected_quote_ids else []
        bookings = self.booking_provider.create_bookings(quotes=selected_quotes, confirmed=True) if confirmed and selected_quotes else []
        final_snapshot, session.result = build_delivery(latest, request, selected_quotes, bookings)
        session.planning_checkpoints.clear()
        session.stage = "completed"
        session.pending_decision = None
        session.snapshots.append(final_snapshot)
        # 正常交付复用刚发布的模型正文，不再发送第二条“已确认”。旧版确认仍单独说明。
        assistant_message = None
        if confirmed or latest.stage != "final_confirmation":
            assistant_message = ChatMessage(role="assistant", content=final_snapshot.summary)
            session.messages.append(assistant_message)
        self._touch(session)
        self._persist(session)
        if bookings:
            self._emit(
                session,
                "agent.tool",
                {
                    "tool": "booking_mock_mcp",
                    "skill": "ticket_booking",
                    "status": "completed",
                    "input_summary": f"对 {len(selected_quotes)} 个已选报价执行 mock 下单。",
                    "output_summary": f"返回 {len(bookings)} 个 mock 下单成功结果。",
                },
            )
            self._emit_thinking(
                session,
                stage="completed",
                phase="booking",
                title="执行 mock 下单",
                summary="已通过 booking provider 返回 mock 下单成功；未发生真实支付、出票或预订。",
                evidence=["用户最终确认", "已选报价", "ticket_booking skill 边界"],
                status="completed",
            )
        final_snapshot = final_snapshot.model_copy(update={"blocks": plan_view.blocks_from_snapshot(final_snapshot, existing=final_snapshot.blocks)})
        session.snapshots[-1] = final_snapshot
        self._touch(session)
        if assistant_message:
            self._emit(session, "agent.message", assistant_message.model_dump(mode="json"))
        for block in final_snapshot.blocks:
            if block.status == "completed" and not plan_view.has_emitted_block(session, block):
                self._emit_block(session, block)
        self._emit(session, "agent.snapshot", final_snapshot.model_dump(mode="json"))
        self._emit(session, "agent.completed", session.result.model_dump(mode="json"))
        self._persist(session)

    def _fail_stage(self, session: AgentSession, stage: AgentStage, exc: Exception) -> None:
        # 即使已生成部分日程，超时也不能标为完成或触发订单。保留原快照供用户继续。
        if isinstance(exc, ModelDecisionTimeoutError) and session.snapshots:
            exc = PlanningStalled(timeout_reason(session))
        session.planning_checkpoints.clear()
        session.stage = "error"
        session.pending_decision = None
        explanation = str(exc) if isinstance(exc, PlanningStalled) else f"模型调用失败：{exc}"
        error_message = ChatMessage(role="assistant", content=explanation)
        session.messages.append(error_message)
        self._touch(session)
        self._emit(session, "agent.message", error_message.model_dump(mode="json"))
        self._emit_thinking(
            session,
            stage=stage,
            phase="error",
            title="阶段执行失败",
            summary=str(exc),
            evidence=["公开错误信息"],
            status="error",
        )

        self._emit(session, "agent.error", {"stage": stage, "message": str(exc)})
        # 归档包含终止事件，断线后重新打开也不会重新进入等待状态。
        self._persist(session)

    def _emit(self, session: AgentSession, event: str, data: dict) -> None:
        self._emit_event(AgentEvent(event=event, session_id=session.id, data=data))

    def _emit_block(self, session: AgentSession, block: PlanBlock) -> None:
        # 推进中产生的临时区块不能污染已交付的历史版本。
        if session.snapshots and not session.awaiting_destination_snapshot and session.snapshots[-1].stage != "completed":
            latest = session.snapshots[-1]
            session.snapshots[-1] = latest.model_copy(update={"blocks": plan_view.merge_blocks(latest.blocks, block)})
        self._emit(session, "agent.block", block.model_dump(mode="json"))

    def _emit_event(self, event: AgentEvent | None) -> None:
        if event is None:
            return
        if PlanningRun.defer(event):
            return
        session = self._require_session(event.session_id)
        session.events.append(event)
        for queue in self.subscribers.get(session.id, []):
            queue.put_nowait(event)

    def _emit_events(self, events: list[AgentEvent]) -> None:
        for event in events:
            self._emit_event(event)
            if event.event == "agent.tool":
                self._emit_thinking(
                    self._require_session(event.session_id),
                    stage=event.data.get("stage") or self._require_session(event.session_id).stage,
                    phase="tool_result",
                    title=f"工具结果：{event.data.get('tool', 'unknown')}",
                    summary=f"{event.data.get('input_summary', '')} {event.data.get('output_summary', '')}".strip(),
                    evidence=[str(event.data.get("status", "unknown"))],
                    status=str(event.data.get("status", "completed")),
                )

    def _require_session(self, session_id: str) -> AgentSession:
        if session_id not in self.sessions:
            # 重启后按需恢复已保存的阶段和待确认卡，不重放工具、模型调用或订单。
            self.sessions[session_id] = self.plan_store.get(session_id).session
        return self.sessions[session_id]

    def _trip_request_from_session(
        self,
        session: AgentSession,
        decision: ModelDecision | None = None,
    ) -> TripRequest | None:
        if decision and decision.extracted_request:
            return decision.extracted_request
        return session.trip_request

    @staticmethod
    def _touch(session: AgentSession) -> None:
        session.updated_at = datetime.now(timezone.utc)

    def _persist(self, session: AgentSession) -> None:
        self.plan_store.save(session)

    def _emit_thinking(
        self,
        session: AgentSession,
        *,
        stage: AgentStage,
        phase: str,
        title: str,
        summary: str,
        evidence: list[str],
        status: str,
        iteration: int = 1,
    ) -> None:
        self._emit_event(self.event_publisher.make_thinking_event(
            session, stage=stage, phase=phase, title=title, summary=summary,
            evidence=evidence, status=status, iteration=iteration))
