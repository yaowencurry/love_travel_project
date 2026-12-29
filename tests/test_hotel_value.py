"""H21–H25 只用合成的渠道、评价和政策，防止历史促销被当成当前可买的价格。"""
from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock, Mock

import pytest

from tests.test_hotel_comparison import sample
from tests.test_hotel_followup import family
from travel_agent.budget_intent import BudgetState, Expense
from travel_agent.deals import brek, hotel_comparison, hotel_reviews as reviews, hotel_value as value, trivago
from travel_agent.deals.hotel_fx import Reference
from travel_agent.deals.hotel_rates import Rating

FX = Reference(day=date(2030, 3, 1), cny_per_usd=Decimal("7"))


def _rate(sample, **fields):
    """默认可住三人，同房型含早高 20 美元。"""
    _, _, _, detail = sample
    hotel = brek._Property.model_validate(detail["property"])
    room = detail["offers"][1] | dict(breakfastIncluded=False, refundable=False, **fields)
    other = room | dict(breakfastIncluded=True, wholesale=room["wholesale"] | dict(total=106))
    return brek.verified(detail | dict(offers=[room, other]), sample[0], hotel, None)


def test_h21_public_price_never_discounted_twice(sample):
    public = dict(total=100, currency="USD", label="Public Rate", includesTaxesAndFees=True)
    r = _rate(sample, comparison=public, savingsPercent=80)
    msg = hotel_comparison._answer(sample[0], [r], FX).message
    assert "¥602.00（US$86）" in msg and "¥700.00（US$100）低约 14.0%" in msg
    assert "¥742.00（US$106）" in msg and "80%" not in msg
    for change in [dict(total=85), dict(label="Member Rate"), dict(currency="EUR"),
                   dict(includesTaxesAndFees=False), dict(total=None)]:
        rate = _rate(sample, comparison=public | change)
        assert rate.total == 86 and not rate.public_total


def test_h22_channel_requirements_are_not_combinable(sample):
    q, tri, _, _ = sample
    h = tri["accommodations"][0]
    h.update(review_count="1,234", review_rating="8.6")
    h["deals"] = [dict(advertiser="Trip.com", currency="CNY", price_per_stay=f"¥{amount}",
                       price_attributes=[dict(id=t) for t in tags])
                  for amount, tags in [(1, ["memberOnly"]), (10, ["roomOnly", "freeCancellation"]),
                                       (20, ["breakfastIncluded", "nonRefundable"])]]
    row, = trivago.verified(tri, q, set())
    assert row.rating.count == 1234 and row.total == 10 and row.alternatives[0].total == 20
    pricing = family().pricing
    pricing.require_breakfast = True
    assert value.eligible([row], pricing)[0].total == 20
    pricing.require_refund = True
    assert not value.eligible([row], pricing)


def test_h23_feedback_scoped_to_property_date_and_currency():
    # 只允许确定主题与数值出现在结果，拒绝把正文里的指令或不同门店的分数带入对话。
    from tests.test_hotel_discovery import public_page, sample_property, SLUG
    target = sample_property()
    page = public_page()
    feedback = reviews.parse(page, target, SLUG)
    assert feedback.breakfast_cny == 100 and feedback.height_based
    msg = feedback.summary(True)
    assert "家庭旅客" in msg and "套餐含兩日門票" in msg and "指令" not in msg and "隔音" not in msg
    assert reviews.parse(page, sample_property(name="Another Property"), SLUG) is None
    assert reviews.parse(page.replace("CNY", "HK$"), target, SLUG).breakfast_cny is None
    assert "699" not in msg


def test_h24_exclusive_package_and_separate_costs(sample):
    q = sample[0]
    feedback = reviews.Feedback(Rating(score=9, count=21), Decimal(100), (), True)
    rate = _rate(sample)
    plan = value.breakfast_plan(rate, feedback, q, FX)
    assert plan.total == 742 and "¥802.00" in plan.details and "省 ¥60" in plan.details
    assert value.breakfast_plan(rate, feedback, q, None) is None
    assert value.breakfast_plan(_rate(sample, payAtProperty="$20"), feedback, q, FX) is None
    assert value.breakfast_plan(rate, None, q, FX) is None
    # 同一项目最多计一次。儿童权益不由成人份数推出，用户的套餐价、餐费与预算不叠加。
    state = BudgetState(through="m", expenses=[
        Expense(scope="total", category=key, purpose=purpose, amount=amount)
        for key, purpose, amount in [("tickets", "reference", 200), ("transport", "reference", 80),
                                     ("package", "reference", 800), ("meals", "reference", 60),
                                     ("lodging", "cap", 500)]])
    msg = value.comparison([plan], q, state)
    assert "¥1022.00" in msg and "套餐参考价 ¥800 单列" in msg and "儿童早餐及同住费用待核" in msg
    assert "¥60" not in msg and "¥500" not in msg


@pytest.mark.asyncio
async def test_h25_feedback_failure_and_no_network(sample, monkeypatch):
    q = sample[0]
    from tests.test_hotel_discovery import SLUG
    row = _rate(sample)
    monkeypatch.setattr(reviews.discovery, "discover", AsyncMock(return_value=(SLUG,)))
    stub = AsyncMock(return_value=None)
    monkeypatch.setattr(reviews, "_read", stub)
    monkeypatch.setattr(brek, "search", AsyncMock(return_value=[row]))
    monkeypatch.setattr(trivago, "search", AsyncMock(return_value=[]))
    state = BudgetState(through="m", intent=family())
    state.intent.access.web = False
    assert not await hotel_comparison.lookup(q, state, (), Mock())
    stub.assert_not_called()
    state.intent.access.web = True
    out = await hotel_comparison.lookup(q, state, (), Mock())
    stub.assert_awaited_once_with(reviews.property_for(row), SLUG)
    assert "US$86" in out.message and "暂无可核实的住客反馈" in out.message
    state.intent.pricing.require_refund = True
    out = await hotel_comparison.lookup(q, state, (), Mock())
    assert "未用其他价格替代" in out.message and "US$" not in out.message


def test_h27_recover_explicit_family_before_marking_checked():
    """线上首轮只保留总数，下一轮误把三人全当成人。原话足够时不得重复问年龄。"""
    from travel_agent.deals.hotel_request import hotel_search, retain_party
    from tests.test_hotel_followup import QUESTION
    previous = family()
    previous.facts.adults = None
    previous.facts.child_ages = []
    retain_party(previous, None, [], "出发去乐园，两大一小，孩子4岁，住一间舒适的酒店。请先只核对人数。")
    assert previous.facts.child_ages == [4] and previous.facts.adults == 2
    current = family()
    current.facts.adults = None
    current.facts.child_ages = []
    current.pricing.adults = 3
    retain_party(current, previous, [], QUESTION)
    q = hotel_search(current, QUESTION)
    assert q.adults == 2 and q.ages == [4]
    for text in ("如果两大一小，孩子4岁", "两大一小，孩子4到5岁", "两大一小，孩子4岁或6岁",
                 "两大一小，满十八岁", "两大一小，孩子4岁，不带他", "两大一小，无年龄"):
        fresh = family()
        fresh.facts.adults, fresh.facts.child_ages = None, []
        retain_party(fresh, None, [], text)
        assert not fresh.facts.child_ages
