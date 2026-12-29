from __future__ import annotations

from travel_agent.agent_models import AgentEvent, AgentSession, AgentStage, ModelDecision, AgentSnapshot


STAGE_PLAN: dict[AgentStage, dict[str, str]] = {
    "requirements_review": {
        "goal": "确认旅行目标和硬约束",
        "current_plan": "抽取出发地、目的地、天数、人数、预算和兴趣偏好。",
        "next_step": "生成第一版按天行程草案。",
    },
    "plan_draft": {
        "goal": "形成可讨论的行程草案",
        "current_plan": "把已确认需求转成每天上午、下午、晚上的安排。",
        "next_step": "结合交通、酒店和门票报价做预算取舍。",
    },
    "budget_tradeoff": {
        "goal": "比较报价并解释预算质量",
        "current_plan": "读取交通、酒店、门票报价，计算推荐组合和预算余量。",
        "next_step": "等待用户确认预算取舍后进入最终确认。",
    },
    "final_confirmation": {
        "goal": "确认最终方案边界",
        "current_plan": "汇总行程、报价、风险和 mock 订单说明。",
        "next_step": "交付行程，不自动预订。",
    },
}


class AgentEventPublisher:
    @staticmethod
    def thinking_evidence_from_events(events: list[AgentEvent]) -> list[str]:
        evidence: list[str] = []
        for event in events:
            if event.event == "agent.tool":
                tool = event.data.get("tool", "工具")
                status = event.data.get("status", "unknown")
                evidence.append(f"{tool}: {status}")
        return evidence or ["暂无工具事件"]

    def emit(self, session: AgentSession, event: str, data: dict) -> None:
        agent_event = AgentEvent(event=event, session_id=session.id, data=data)
        session.events.append(agent_event)
        for queue in session.model_extra.get("subscribers", []) if session.model_extra else []:
            queue.put_nowait(agent_event)

    def make_plan_event(self, session: AgentSession, stage: AgentStage) -> AgentEvent | None:
        plan = STAGE_PLAN.get(stage)
        if not plan:
            return None
        return AgentEvent(
            event="agent.plan",
            session_id=session.id,
            data={
                "stage": stage,
                "goal": plan["goal"],
                "current_plan": plan["current_plan"],
                "next_step": plan["next_step"],
            },
        )

    def make_thinking_event(
        self,
        session: AgentSession,
        *,
        stage: AgentStage,
        phase: str,
        title: str,
        summary: str,
        evidence: list[str],
        status: str = "completed",
        iteration: int = 1,
    ) -> AgentEvent:
        return AgentEvent(
            event="agent.thinking",
            session_id=session.id,
            data={
                "stage": stage,
                "phase": phase,
                "title": title,
                "summary": summary,
                "evidence": evidence[:5],
                "status": status,
                "iteration": iteration,
            },
        )

    def make_rationale_event(
        self,
        session: AgentSession,
        decision: ModelDecision,
        snapshot: AgentSnapshot,
    ) -> AgentEvent:
        return AgentEvent(
            event="agent.rationale",
            session_id=session.id,
            data={
                "stage": decision.stage,
                "summary": decision.summary,
                "basis": "基于用户约束、当前方案快照和已接入的真实数据生成公开决策依据。",
                "selected_quote_ids": snapshot.selected_quote_ids,
                "risk": "所有订单均为 mock，不代表真实支付、出票或预订。",
            },
        )

    def make_quote_trace_events(self, session: AgentSession, snapshot: AgentSnapshot) -> list[AgentEvent]:
        from .plan_view import selected_quotes
        selected = selected_quotes(snapshot)
        return [
            AgentEvent(
                event="agent.tool",
                session_id=session.id,
                data={
                    "tool": "quote_transport",
                    "status": "completed" if snapshot.transport_options else "unavailable",
                    "input_summary": "按出发地、目的地、人数获取交通报价。",
                    "output_summary": self._quote_output_summary("交通", len(snapshot.transport_options)),
                },
            ),
            # 旧同步接口没有入住日期和儿童年龄；空快照不代表查过供应商，更不等于售罄。
            *([AgentEvent(
                event="agent.tool",
                session_id=session.id,
                data={
                    "tool": "quote_hotels",
                    "status": "completed",
                    "input_summary": "读取行程中已有的酒店报价。",
                    "output_summary": self._quote_output_summary("酒店", len(snapshot.hotel_options)),
                },
            )] if snapshot.hotel_options else []),
            AgentEvent(
                event="agent.tool",
                session_id=session.id,
                data={
                    "tool": "quote_attractions",
                    "status": "completed" if snapshot.attraction_options else "unavailable",
                    "input_summary": "按目的地和人数获取门票报价。",
                    "output_summary": self._quote_output_summary("门票", len(snapshot.attraction_options)),
                },
            ),
            AgentEvent(
                event="agent.tool",
                session_id=session.id,
                data={
                    "tool": "optimize_budget",
                    "status": "completed" if selected else "unavailable",
                    "input_summary": "汇总已选报价并计算预算质量。",
                    "output_summary": (
                        f"当前推荐组合约 {sum(quote.price_cny for quote in selected)} 元。"
                        if selected
                        else "暂无真实报价，未计算推荐组合价格。"
                    ),
                },
            ),
        ]

    @staticmethod
    def _quote_output_summary(kind: str, count: int) -> str:
        if count:
            return f"返回 {count} 个{kind}报价。"
        return f"本次没有可核实的{kind}报价。"
