from __future__ import annotations

import inspect
from datetime import datetime, timezone

import pytest

from tests.test_agent_service import FakeTravelResearchProvider, FakeXhsResearchProvider
from travel_agent.agent import AgentService
from travel_agent.agent_models import AgentSession, AgentStage, ChatMessage, DecisionItem, ModelDecision
from travel_agent.context_builder import AgentContextBuilder
from travel_agent.decision_policy import DecisionPolicy
from travel_agent.travel_context import TravelContextProvider


@pytest.mark.asyncio
async def test_context_builder_composes_payload_without_mutating_session() -> None:
    builder = AgentContextBuilder(
        research_provider=FakeTravelResearchProvider(),
        xhs_research_provider=FakeXhsResearchProvider(),
    )
    session = AgentSession(
        messages=[
            ChatMessage(
                role="user",
                content="杭州富阳出发，去 Hello Kitty 乐园，两大一小，两天一晚，预算 800 块。",
            )
        ]
    )

    context = await builder.build(
        session=session,
        stage="requirements_review",
        user_message=session.messages[0].content,
        pending_decision=None,
        next_stage="plan_draft",
    )

    assert session.trip_request is None
    assert context.resolved_request is not None
    assert context.payload["destination_context"]["poi_name"] == "安吉 Hello Kitty 乐园"
    assert context.payload["domain_knowledge"]["poi_name"] == "安吉 Hello Kitty 乐园"
    assert context.payload["candidate_plans"] == []
    assert "plan_evaluation" not in context.payload
    assert context.payload["travel_references"]
    assert context.events
    assert {event.data["tool"] for event in context.events if event.event == "agent.tool"} >= {
        "poi_resolve",
        "domain_knowledge",
        "agent_reach_search",
    }


@pytest.mark.asyncio
async def test_context_builder_injects_time_holiday_and_weather_context() -> None:
    builder = AgentContextBuilder(
        research_provider=FakeTravelResearchProvider(),
        xhs_research_provider=FakeXhsResearchProvider(),
        travel_context_provider=TravelContextProvider(
            now_provider=lambda: datetime(2026, 6, 4, 9, 30, tzinfo=timezone.utc)
        ),
    )
    session = AgentSession(messages=[ChatMessage(role="user", content="本周末去 Hello Kitty 乐园，两天一晚")])

    context = await builder.build(
        session=session,
        stage="requirements_review",
        user_message=session.messages[0].content,
        pending_decision=None,
        next_stage="plan_draft",
    )

    assert context.payload["temporal_context"]["resolved_date_label"] == "本周末"
    assert context.payload["temporal_context"]["date_range"]["start"] == "2026-06-06"
    assert context.payload["temporal_context"]["date_range"]["end"] == "2026-06-07"
    assert context.payload["holiday_context"]["is_weekend"] is True
    assert context.payload["weather_context"]["destination"] == "安吉 Hello Kitty 乐园"
    assert {event.data["tool"] for event in context.events if event.event == "agent.tool"} >= {
        "time_resolve",
        "holiday_check",
        "weather_check",
    }


def test_decision_policy_normalizes_context_and_filters_answered_items() -> None:
    policy = DecisionPolicy()
    session = AgentSession(
        messages=[
            ChatMessage(role="user", content="本轮只确认「交通方式」：自驾。"),
        ]
    )
    decision = ModelDecision(
        stage="requirements_review",
        message="需要确认",
        summary="需求初步明确",
        extracted_request={
            "origin": "上海",
            "destination": "杭州",
            "days": 2,
            "travelers": 2,
            "budget_cny": 800,
            "interests": ["亲子"],
        },
        destination_context={
            "poi_name": "安吉 Hello Kitty 乐园",
            "city": "湖州安吉",
            "origin": "杭州富阳",
            "trip_type": "亲子周边短途",
            "transport_suggestion": "自驾",
            "confidence": 0.9,
            "constraint_completeness": "基本明确",
        },
        plan_evaluation={
            "recommended_plan_id": "budget",
            "budget_status": "over_budget",
            "budget_gap_cny": 200,
            "total_estimate_cny": 1000,
            "scores": {},
            "recommendation_reason": "预算偏紧",
            "risks": [],
        },
        decision_title="请确认",
        recommended_action="交通方式：高铁优先 / 自驾 / 都可以",
        options=["交通方式：高铁优先 / 自驾 / 都可以", "住宿偏好：近乐园"],
    )

    policy.attach_payload_context(
        decision,
        {
            "destination_context": decision.destination_context,
            "resolved_request": {
                "origin": "杭州富阳",
                "destination": "安吉 Hello Kitty 乐园",
                "days": 2,
                "travelers": 3,
                "budget_cny": 800,
                "interests": ["亲子", "主题乐园", "自驾"],
            },
        },
    )
    items = policy.decision_items_from_decision(decision, session)

    assert decision.extracted_request is not None
    assert decision.extracted_request.destination == "安吉 Hello Kitty 乐园"
    assert all(item.title != "交通方式" for item in items)
    # 没有服务端报价时，丢弃模型自行给出的差额和超支取舍。
    assert not any(item.title == "预算取舍" for item in items)


def test_decision_policy_filters_answered_synonym_titles() -> None:
    policy = DecisionPolicy()
    session = AgentSession(
        messages=[
            ChatMessage(role="user", content="本轮只确认「出行日期」：周末出行。"),
            ChatMessage(role="user", content="本轮只确认「儿童信息」：孩子 6 岁，身高 115 厘米。"),
            ChatMessage(role="user", content="本轮只确认「住宿偏好」：舒适酒店优先。"),
        ]
    )
    decision = ModelDecision(
        stage="requirements_review",
        message="还需要确认",
        summary="请确认剩余需求。",
        extracted_request={
            "origin": "上海",
            "destination": "杭州",
            "days": 2,
            "travelers": 3,
            "budget_cny": 3000,
            "interests": ["亲子"],
        },
        decision_items=[
            {
                "title": "出发时间",
                "summary": "日期偏好会影响酒店价格。",
                "recommended_option": "周末出行",
                "options": ["周末出行", "工作日出行"],
            },
            {
                "title": "儿童身高",
                "summary": "孩子年龄和身高会影响儿童票。",
                "recommended_option": "儿童半价身高",
                "options": ["儿童免票身高", "儿童半价身高"],
            },
            {
                "title": "住宿档位",
                "summary": "酒店位置和舒适度会影响预算。",
                "recommended_option": "舒适酒店",
                "options": ["基础住宿", "近乐园住宿", "舒适酒店"],
            },
            {
                "title": "交通方式",
                "summary": "交通方式会影响行程节奏。",
                "recommended_option": "自驾",
                "options": ["自驾", "公共交通"],
            },
        ],
    )

    items = policy.decision_items_from_decision(decision, session)

    assert [item.title for item in items] == ["交通方式"]


def test_decision_policy_deduplicates_semantic_items_in_same_card() -> None:
    policy = DecisionPolicy()
    decision = ModelDecision(
        stage="requirements_review",
        message="需要确认",
        summary="请确认需求。",
        extracted_request={
            "origin": "上海",
            "destination": "杭州",
            "days": 2,
            "travelers": 2,
            "budget_cny": 3000,
            "interests": ["亲子"],
        },
        recommended_action="交通方式：高铁优先 / 自驾 / 都可以",
        options=["请补充出行日期，例如：6月15日-6月16日", "交通方式：高铁优先 / 自驾 / 都可以"],
        decision_items=[
            {
                "title": "出发时间",
                "summary": "确认日期偏好。",
                "recommended_option": "周末出行",
                "options": ["周末出行", "工作日出行"],
            },
            {
                "title": "出行日期",
                "summary": "确认具体日期。",
                "recommended_option": "6月15日出发",
                "options": ["6月15日出发", "暂不确定"],
            },
            {
                "title": "交通方式",
                "summary": "确认交通方式。",
                "recommended_option": "自驾",
                "options": ["自驾", "高铁优先"],
            },
        ],
    )

    items = policy.decision_items_from_decision(decision)

    assert [item.title for item in items] == ["出行时间", "交通方式"]
    assert items[0].input_type == "date_range"


def test_decision_policy_marks_route_decision_items_as_multiple_choice() -> None:
    policy = DecisionPolicy()
    decision = ModelDecision(
        stage="plan_draft",
        message="请选择路线。",
        summary="路线可组合选择。",
        extracted_request={
            "origin": "贵阳",
            "destination": "贵州",
            "days": 3,
            "travelers": 2,
            "budget_cny": 5000,
            "interests": ["自然风光"],
        },
        decision_items=[
            {
                "title": "目的地路线",
                "summary": "可同时选择多个想去的方向。",
                "recommended_option": "黄果树瀑布",
                "options": ["黄果树瀑布", "荔波小七孔", "西江千户苗寨"],
            }
        ],
    )

    items = policy.decision_items_from_decision(decision)

    assert items[0].selection_mode == "multiple"


def test_decision_item_defaults_to_single_selection_mode() -> None:
    item = DecisionItem(title="交通方式", recommended_option="自驾", options=["自驾", "高铁"])

    assert item.selection_mode == "single"


def test_decision_policy_returns_empty_when_all_items_were_answered() -> None:
    policy = DecisionPolicy()
    session = AgentSession(messages=[ChatMessage(role="user", content="本轮只确认「旅行节奏」：轻松优先。")])
    decision = ModelDecision(
        stage="requirements_review",
        message="需要确认节奏",
        summary="请确认旅行节奏。",
        extracted_request={
            "origin": "上海",
            "destination": "杭州",
            "days": 2,
            "travelers": 2,
            "budget_cny": 3000,
            "interests": ["亲子"],
        },
        decision_items=[
            {
                "title": "游玩强度",
                "summary": "节奏会影响每天安排。",
                "recommended_option": "轻松优先",
                "options": ["轻松优先", "紧凑安排"],
            }
        ],
    )

    items = policy.decision_items_from_decision(decision, session)

    assert [item.title for item in items] == ["出行时间"]
    assert items[0].input_type == "date_range"


def test_decision_policy_records_batch_decision_message() -> None:
    policy = DecisionPolicy()
    session = AgentSession()

    policy.record_user_decision(
        session,
        "确认当前卡片全部问题：\n- 出行日期：周末出行\n- 交通方式：自驾\n- 住宿偏好：舒适酒店优先",
    )

    assert session.answered_decisions == {
        "travel_date": "周末出行",
        "transport": "自驾",
        "hotel": "舒适酒店优先",
    }


def test_agent_service_keeps_orchestration_thin() -> None:
    assert not hasattr(AgentService, "_payload_for_stage")
    assert not hasattr(AgentService, "_decision_items_from_decision")
    assert len(inspect.getsource(AgentService).splitlines()) < 500


def test_snapshot_model_uses_typed_context_fields() -> None:
    from travel_agent.agent_models import AgentSnapshot, ModelDecision
    from travel_agent.domain import CandidatePlan, DestinationContext, DomainKnowledge, PlanEvaluation

    snapshot_fields = AgentSnapshot.model_fields
    decision_fields = ModelDecision.model_fields

    assert snapshot_fields["destination_context"].annotation in {DestinationContext | None}
    assert snapshot_fields["domain_knowledge"].annotation in {DomainKnowledge | None}
    assert snapshot_fields["candidate_plans"].annotation == list[CandidatePlan]
    assert snapshot_fields["plan_evaluation"].annotation in {PlanEvaluation | None}
    assert decision_fields["destination_context"].annotation in {DestinationContext | None}
    assert decision_fields["candidate_plans"].annotation == list[CandidatePlan]


def test_explicit_budget_and_party_do_not_hide_tradeoff_question():
    """人数和金额已知仍允许询问降低成本的具体取舍。"""
    session = AgentSession(messages=[ChatMessage(content="周六两人去安吉，总预算800元含餐")])
    titles = ["人数", "总预算", "餐饮预算", "预算取舍"]
    decision = ModelDecision(stage="budget_tradeoff", message="需要选择路线", summary="交通费用偏高",
                             decision_items=[DecisionItem(title=t, recommended_option="保留", options=["保留"]) for t in titles])
    items = DecisionPolicy().decision_items_from_decision(decision, session)
    assert [item.title for item in items] == ["预算取舍"]
