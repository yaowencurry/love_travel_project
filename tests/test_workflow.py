import pytest

from travel_agent.models import TripRequest
from travel_agent.workflow import TravelAgentWorkflow


@pytest.mark.asyncio
async def test_workflow_blocks_mock_booking_without_user_confirmation() -> None:
    workflow = TravelAgentWorkflow()

    result = await workflow.run(
        TripRequest(
            origin="上海",
            destination="杭州",
            days=2,
            travelers=2,
            budget_cny=2500,
            interests=["亲子", "西湖"],
            confirmed=False,
        )
    )

    assert result.stage == "awaiting_confirmation"
    assert result.bookings == []
    assert result.requires_confirmation is True


@pytest.mark.asyncio
async def test_workflow_does_not_generate_mock_bookings_without_real_quotes() -> None:
    workflow = TravelAgentWorkflow()

    result = await workflow.run(
        TripRequest(
            origin="上海",
            destination="杭州",
            days=2,
            travelers=2,
            budget_cny=3000,
            interests=["亲子", "西湖"],
            confirmed=True,
        )
    )

    assert result.stage == "awaiting_confirmation"
    assert result.requires_confirmation is True
    assert result.itinerary.days == []
    assert result.transport_options == []
    assert result.hotel_options == []
    assert result.attraction_options == []
    assert result.bookings == []
    assert result.budget.total_cny is None
    assert "未接入真实报价" in result.summary


@pytest.mark.asyncio
async def test_workflow_does_not_mark_over_budget_without_real_quotes() -> None:
    workflow = TravelAgentWorkflow()

    result = await workflow.run(
        TripRequest(
            origin="北京",
            destination="三亚",
            days=3,
            travelers=2,
            budget_cny=500,
            interests=["海滩"],
            confirmed=False,
        )
    )

    assert result.budget.status == "unverified"
    assert result.budget.total_cny is None
    assert "未接入真实报价" in result.summary
