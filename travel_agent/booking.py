from __future__ import annotations

from typing import Protocol, Sequence

from travel_agent.models import MockBooking, QuoteOption


class BookingProvider(Protocol):
    def create_bookings(self, *, quotes: Sequence[QuoteOption], confirmed: bool) -> list[MockBooking]:
        ...


class MockBookingProvider:
    def create_bookings(self, *, quotes: Sequence[QuoteOption], confirmed: bool) -> list[MockBooking]:
        return [self._create_booking(quote, confirmed=confirmed) for quote in quotes]

    @staticmethod
    def _create_booking(quote: QuoteOption, *, confirmed: bool) -> MockBooking:
        if not confirmed:
            return MockBooking(
                quote_id=quote.id,
                kind=quote.kind,
                status="blocked",
                note="用户未确认，禁止进入模拟下单。",
            )
        return MockBooking(
            quote_id=quote.id,
            kind=quote.kind,
            status="mock_confirmed",
            note="模拟订单已生成，未发生真实支付、出票或预订。",
        )
