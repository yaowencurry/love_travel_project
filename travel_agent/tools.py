from __future__ import annotations

from travel_agent.booking import MockBookingProvider
from travel_agent.models import MockBooking, QuoteOption, TripRequest


class TravelTools:
    """旧同步接口没有可核验的数据源时返回空。带日期的实际查价走 deals，不能用固定价填充。"""

    def search_poi(self, request: TripRequest) -> list[str]:
        return []

    def quote_transport(self, request: TripRequest) -> list[QuoteOption]:
        return []

    def quote_hotels(self, request: TripRequest) -> list[QuoteOption]:
        return []

    def quote_attractions(self, request: TripRequest) -> list[QuoteOption]:
        return []

    def create_mock_booking(self, quote: QuoteOption, confirmed: bool) -> MockBooking:
        return MockBookingProvider().create_bookings(quotes=[quote], confirmed=confirmed)[0]


def choose_lowest(options: list[QuoteOption]) -> QuoteOption | None:
    if not options:
        return None
    return min(options, key=lambda option: option.price_cny)
