from travel_agent.models import TripRequest
from travel_agent.models import QuoteOption
from travel_agent.tools import TravelTools


def test_unconfigured_quote_tools_do_not_return_mock_quotes() -> None:
    tools = TravelTools()
    request = TripRequest(origin="上海", destination="杭州", days=2, travelers=2, budget_cny=3000)

    assert tools.quote_transport(request) == []
    assert tools.quote_hotels(request) == []
    assert tools.quote_attractions(request) == []
    assert tools.search_poi(request) == []


def test_hello_kitty_hotel_quotes_exclude_template_prices() -> None:
    tools = TravelTools()
    request = TripRequest(
        origin="杭州富阳",
        destination="安吉 Hello Kitty 乐园",
        days=2,
        travelers=3,
        budget_cny=1800,
    )

    hotels = tools.quote_hotels(request)

    assert hotels == []


def test_legacy_estimates_do_not_become_new_quotes():
    # 按真实旧档格式反序列化，已知模板和带估算标签的项目均不可再参与下单。
    from travel_agent.agent_models import AgentSnapshot
    from travel_agent.models import BudgetSummary
    quote = QuoteOption(id="hotel", kind="hotel", provider="supplier", name="测试报价", price_cny=0)
    data = [quote.model_copy(update=change) for change in [
        {"provider":"hotel_price_research_provider"}, {"metadata":{"is_estimate":True}}, {},
    ]]
    snap = AgentSnapshot(stage="final_confirmation", summary="测试", hotel_options=data)
    assert snap.hotel_options == [quote]
    assert BudgetSummary.from_quotes(snap.hotel_options, 800).total_cny == 0
    assert BudgetSummary.from_quotes([], 800).total_cny is None


def test_mock_booking_is_blocked_without_confirmation() -> None:
    tools = TravelTools()
    quote = QuoteOption(
        id="real_quote_transport_1",
        kind="transport",
        name="真实供应商返回的交通报价",
        provider="real-provider",
        price_cny=300,
        requires_confirmation=True,
    )

    booking = tools.create_mock_booking(quote, confirmed=False)

    assert booking.status == "blocked"
    assert "未确认" in booking.note


def test_mock_booking_is_the_only_mock_boundary_for_real_quotes() -> None:
    tools = TravelTools()
    quote = QuoteOption(
        id="real_quote_hotel_1",
        kind="hotel",
        name="真实供应商返回的酒店报价",
        provider="real-provider",
        price_cny=600,
        requires_confirmation=True,
    )

    booking = tools.create_mock_booking(quote, confirmed=True)

    assert booking.status == "mock_confirmed"
    assert booking.quote_id == "real_quote_hotel_1"
    assert "TODO" not in booking.note
