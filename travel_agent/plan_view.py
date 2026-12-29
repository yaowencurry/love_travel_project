"""将阶段决策投影为历史快照和 SSE 页面区块；不执行检索、写库或模型调用。"""
from travel_agent.agent_models import AgentSession, AgentSnapshot, AgentStage, ModelDecision, PlanBlock, PlanBlockKind
from travel_agent.models import QuoteOption

BLOCK_ORDER: dict[PlanBlockKind, int] = {
    "environment": 0,
    "itinerary": 1,
    "meals": 2,
    "photos": 3,
    "lodging": 4,
    "budget": 5,
    "risks": 6,
}


def selected_quotes(snapshot: AgentSnapshot) -> list[QuoteOption]:
    all_quotes = [*snapshot.transport_options, *snapshot.hotel_options, *snapshot.attraction_options]
    by_id = {quote.id: quote for quote in all_quotes}
    # 旧版最后确认卡允许默认采用各类首选报价。仅在这一阶段保留该语义，
    # 不能把同类互斥项相加，也不能把外部只读查价结果转成订单。
    if snapshot.stage=="final_confirmation" and not snapshot.selected_quote_ids:
        return [group[0] for group in (snapshot.transport_options,snapshot.hotel_options,snapshot.attraction_options) if group]
    # 普通草案、失效编号与重复编号不自动扩大选择范围。
    return [by_id[key] for key in dict.fromkeys(snapshot.selected_quote_ids) if key in by_id]

def snapshot_from_decision(decision: ModelDecision, previous: AgentSnapshot | None,
                           transport_options: list[QuoteOption], hotel_options: list[QuoteOption],
                           attraction_options: list[QuoteOption]) -> AgentSnapshot:
    """无新值时沿用前一快照，使老会话与增量事件沿用相同的展示口径。"""
    # 增量回复可保留游览时段，不能让过期的逐晚建议重新进入新版日程。
    itinerary = decision.itinerary or ([day.model_copy(update={"overnight": None}) for day in previous.itinerary]
                                       if previous else [])
    # 历史知识中的住宿文案也可能来自旧版模型，保留目的地知识但不把旧建议带到新行程。
    knowledge = decision.domain_knowledge or (previous.domain_knowledge if previous else None)
    if knowledge and knowledge.lodging_suggestions:
        knowledge = knowledge.model_copy(update={"lodging_suggestions": []})
    snapshot = AgentSnapshot(
        travel_services=decision._services,
        stage=decision.stage,
        summary=decision.summary,
        itinerary=itinerary,
        transport_options=transport_options,
        hotel_options=hotel_options,
        attraction_options=attraction_options,
        selected_quote_ids=decision.selected_quote_ids or (previous.selected_quote_ids if previous else []),
        bookings=previous.bookings if previous else [],
        destination_context=decision.destination_context or (previous.destination_context if previous else None),
        domain_knowledge=knowledge,
        candidate_plans=decision.candidate_plans,
        plan_evaluation=decision.plan_evaluation,
        temporal_context=decision.temporal_context or (previous.temporal_context if previous else None),
        holiday_context=decision.holiday_context or (previous.holiday_context if previous else None),
        weather_context=decision.weather_context or (previous.weather_context if previous else None),
        # 本轮空列表代表没有可核实的匹配。换城、撤销权限或新增忌口后不可沿用旧店。
        meal_recommendations=decision.meal_recommendations,
        photo_spots=decision.photo_spots or (previous.photo_spots if previous else []),
        blocks=blocks_from_decision(
            decision=decision.model_copy(update={"itinerary": itinerary, "domain_knowledge": knowledge}),
            hotel_options=hotel_options,
            base_snapshot=previous,
            previous_blocks=previous.blocks if previous else [],
        ),
    )
    return snapshot.model_copy(update={"selected_quote_ids":[quote.id for quote in selected_quotes(snapshot)]})

def blocks_from_decision(
    *,
    decision: ModelDecision,
    base_snapshot: AgentSnapshot | None,
    previous_blocks: list[PlanBlock],
    hotel_options: list[QuoteOption] | None = None,
) -> list[PlanBlock]:
    # 区块只能从本次报价重新派生，不能清空列表后又从旧快照把酒店读回来。
    blocks = [block for block in previous_blocks if block.kind not in {"meals", "lodging"}]
    synthetic_snapshot = AgentSnapshot(
        stage=decision.stage,
        summary=decision.summary,
        itinerary=decision.itinerary,
        transport_options=base_snapshot.transport_options if base_snapshot else [],
        hotel_options=hotel_options or [],
        attraction_options=base_snapshot.attraction_options if base_snapshot else [],
        selected_quote_ids=decision.selected_quote_ids,
        destination_context=decision.destination_context or (base_snapshot.destination_context if base_snapshot else None),
        domain_knowledge=decision.domain_knowledge,
        candidate_plans=decision.candidate_plans,
        plan_evaluation=decision.plan_evaluation or (base_snapshot.plan_evaluation if base_snapshot else None),
        temporal_context=decision.temporal_context or (base_snapshot.temporal_context if base_snapshot else None),
        holiday_context=decision.holiday_context or (base_snapshot.holiday_context if base_snapshot else None),
        weather_context=decision.weather_context or (base_snapshot.weather_context if base_snapshot else None),
        meal_recommendations=decision.meal_recommendations,
        photo_spots=decision.photo_spots,
    )
    return blocks_from_snapshot(synthetic_snapshot, existing=blocks)

def blocks_from_snapshot(snapshot: AgentSnapshot, *, existing: list[PlanBlock]) -> list[PlanBlock]:
    blocks = list(existing)
    for block in derived_blocks(snapshot):
        blocks = merge_blocks(blocks, block)
    return blocks

def derived_blocks(snapshot: AgentSnapshot) -> list[PlanBlock]:
    blocks: list[PlanBlock] = []
    if snapshot.temporal_context or snapshot.holiday_context or snapshot.weather_context or snapshot.destination_context:
        blocks.append(
            PlanBlock(
                stage=snapshot.stage,
                kind="environment",
                title="出行环境",
                summary=environment_summary(
                    snapshot.temporal_context.model_dump(mode="json") if snapshot.temporal_context else None,
                    snapshot.holiday_context.model_dump(mode="json") if snapshot.holiday_context else None,
                    snapshot.weather_context.model_dump(mode="json") if snapshot.weather_context else None,
                ),
                payload={
                    "temporal_context": snapshot.temporal_context.model_dump(mode="json") if snapshot.temporal_context else None,
                    "holiday_context": snapshot.holiday_context.model_dump(mode="json") if snapshot.holiday_context else None,
                    "weather_context": snapshot.weather_context.model_dump(mode="json") if snapshot.weather_context else None,
                    "destination_context": snapshot.destination_context.model_dump(mode="json") if snapshot.destination_context else None,
                },
            )
        )
    if snapshot.itinerary:
        blocks.append(
            PlanBlock(
                stage=snapshot.stage,
                kind="itinerary",
                title="行程规划",
                summary=f"已生成 {len(snapshot.itinerary)} 天游玩安排。",
                payload={"itinerary": [item.model_dump(mode="json") for item in snapshot.itinerary]},
            )
        )
    if snapshot.meal_recommendations:
        blocks.append(
            PlanBlock(
                stage=snapshot.stage,
                kind="meals",
                title="餐饮推荐",
                summary=f"已生成 {len(snapshot.meal_recommendations)} 条餐饮建议。",
                payload={"meal_recommendations": [item.model_dump(mode="json") for item in snapshot.meal_recommendations]},
            )
        )
    if snapshot.photo_spots:
        blocks.append(
            PlanBlock(
                stage=snapshot.stage,
                kind="photos",
                title="打卡拍照",
                summary=f"已生成 {len(snapshot.photo_spots)} 个打卡拍照建议。",
                payload={"photo_spots": [item.model_dump(mode="json") for item in snapshot.photo_spots]},
            )
        )
    if snapshot.hotel_options or snapshot.domain_knowledge and snapshot.domain_knowledge.lodging_suggestions:
        lodging_count = len(snapshot.hotel_options)
        if not lodging_count and snapshot.domain_knowledge:
            lodging_count = len(snapshot.domain_knowledge.lodging_suggestions)
        blocks.append(
            PlanBlock(
                stage=snapshot.stage,
                kind="lodging",
                title="住宿备选",
                summary=f"已整理 {lodging_count} 条住宿建议。",
                payload={
                    "hotel_options": [item.model_dump(mode="json") for item in snapshot.hotel_options],
                    "lodging_suggestions": snapshot.domain_knowledge.lodging_suggestions if snapshot.domain_knowledge else [],
                },
            )
        )
    if snapshot.transport_options or snapshot.hotel_options or snapshot.attraction_options or snapshot.plan_evaluation:
        blocks.append(
            PlanBlock(
                stage=snapshot.stage,
                kind="budget",
                title="预算取舍",
                summary=snapshot.plan_evaluation.recommendation_reason if snapshot.plan_evaluation else "已整理可用报价估算。",
                payload={
                    "transport_options": [item.model_dump(mode="json") for item in snapshot.transport_options],
                    "hotel_options": [item.model_dump(mode="json") for item in snapshot.hotel_options],
                    "attraction_options": [item.model_dump(mode="json") for item in snapshot.attraction_options],
                    "selected_quote_ids": snapshot.selected_quote_ids,
                    "plan_evaluation": snapshot.plan_evaluation.model_dump(mode="json") if snapshot.plan_evaluation else None,
                },
            )
        )
    risks = snapshot.plan_evaluation.risks if snapshot.plan_evaluation else snapshot.domain_knowledge.risks if snapshot.domain_knowledge else []
    if risks:
        blocks.append(
            PlanBlock(
                stage=snapshot.stage,
                kind="risks",
                title="关键风险",
                summary="；".join(risks[:2]),
                payload={"risks": risks},
            )
        )
    return blocks

def environment_block(stage: AgentStage, payload: dict) -> PlanBlock:
    return PlanBlock(
        stage=stage,
        kind="environment",
        title="出行环境",
        summary=environment_summary(
            payload.get("temporal_context"),
            payload.get("holiday_context"),
            payload.get("weather_context"),
        ),
        payload={
            "temporal_context": payload.get("temporal_context"),
            "holiday_context": payload.get("holiday_context"),
            "weather_context": payload.get("weather_context"),
            "destination_context": payload.get("destination_context"),
        },
    )

def running_blocks_for_stage(stage: AgentStage) -> list[PlanBlock]:
    if stage == "plan_draft":
        return [
            PlanBlock(stage=stage, kind="itinerary", title="行程规划", status="running", summary="正在生成按天行程安排。"),
            PlanBlock(stage=stage, kind="meals", title="餐饮推荐", status="running", summary="正在整理适合当前行程的餐饮建议。"),
            PlanBlock(stage=stage, kind="photos", title="打卡拍照", status="running", summary="正在整理拍照点和路线提示。"),
        ]
    if stage == "budget_tradeoff":
        return [
            PlanBlock(stage=stage, kind="lodging", title="住宿备选", status="running", summary="正在整理住宿备选和价格口径。"),
            PlanBlock(stage=stage, kind="budget", title="预算取舍", status="running", summary="正在汇总报价并计算预算质量。"),
            PlanBlock(stage=stage, kind="risks", title="关键风险", status="running", summary="正在整理客流、天气和预算风险。"),
        ]
    return []

def environment_summary(temporal: dict | None, holiday: dict | None, weather: dict | None) -> str:
    parts = []
    if temporal:
        parts.append(temporal.get("resolved_date_label") or temporal.get("explanation") or "已解析出行时间")
    if holiday:
        parts.append(f"客流风险 {holiday.get('crowding_risk', 'unknown')}")
    if weather:
        parts.append(weather.get("family_advice") or weather.get("summary") or "已估算天气")
    return "；".join(str(part) for part in parts if part) or "已整理出行环境。"

def merge_blocks(blocks: list[PlanBlock], block: PlanBlock) -> list[PlanBlock]:
    merged = [item for item in blocks if not (item.stage == block.stage and item.kind == block.kind)]
    return sorted([*merged, block], key=lambda item: (BLOCK_ORDER[item.kind], item.title))



def has_emitted_block(session: AgentSession, block: PlanBlock) -> bool:
    """快照完成时跳过已通过事件流展示的同阶段区块。"""
    return any(
        event.event == "agent.block"
        and event.data.get("stage") == block.stage
        and event.data.get("kind") == block.kind
        and event.data.get("status") == block.status
        for event in session.events
    )

