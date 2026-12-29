"""H18–H20 酒店人民币折算。固定样本仅用于核算，不在单测中访问汇率网站。"""
import asyncio
import json
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import httpx
import pytest

from travel_agent.deals import hotel_fx as fx


def day(offset=0):
    """相对欧洲央行所在地的日历生成测试数据，避免对运行机器时区的依赖。"""
    return datetime.now(ZoneInfo("Europe/Berlin")).date() + timedelta(days=offset)


def xml(offset=0):
    """取两个欧元基准价，同时放入一项无关币种，确保不会用错换算方向。"""
    return f'''<Envelope xmlns="urn:ecb"><Cube><Cube time="{day(offset)}">
        <Cube currency="USD" rate="1.0677"/><Cube currency="JPY" rate="173.58"/>
        <Cube currency="CNY" rate="7.1355"/></Cube></Cube></Envelope>'''.encode()


def mirror(**change):
    """备源必须仍然是同日、同基准的美元和人民币。"""
    return json.dumps([dict(base="EUR", quote="CNY", date=str(day()), rate=7.1355),
                       dict(base="EUR", quote="USD", date=str(day()), rate=1.0677) | change]).encode()


def test_h18_ecb_and_mirror_agree():
    """同一天同一基准、相同金额，交叉汇率和人民币金额完全一致。"""
    for payload, via_mirror in [(xml(), False), (mirror(), True)]:
        quote = fx._parse(payload, via_mirror)
        assert quote.recent() and quote.cny_per_usd == Decimal("6.683057")
        assert quote.yuan(Decimal("144")) == Decimal("962.36")
        assert quote.yuan(Decimal("87")) == Decimal("581.43")
    assert fx.Reference(day=day(), cny_per_usd=Decimal("7.005")).yuan(Decimal("1")) == Decimal("7.01")


@pytest.mark.parametrize("change", [dict(date=str(day(-1))), dict(base="GBP"), dict(quote="CNY"),
                                     dict(rate=0), dict(rate="NaN"), dict(rate=-1)])
def test_h19_never_mix_dates_or_invalid_values(change):
    """无效报价不能产生貌似精确的人民币价。"""
    with pytest.raises(ValueError):
        fx._parse(mirror(**change), True)


@pytest.mark.asyncio
async def test_h19_only_fixed_public_endpoints_and_single_refresh(monkeypatch):
    """主站过期时查备源。并发只发一组请求，既不传递行程也不包含酒店价格。"""
    async def read(url):
        return httpx.Response(200, content=xml(-8) if url == fx._ECB else mirror(),
                              request=httpx.Request("GET", url))
    calls = AsyncMock(side_effect=read)
    monkeypatch.setattr(httpx.AsyncClient, "get", calls)
    cache = fx.RateCache()
    a, b = await asyncio.gather(cache.current(), cache.current())
    assert a is b and "Frankfurter" in a.source
    assert [item.args for item in calls.await_args_list] == [(fx._ECB,), (fx._MIRROR,)]
    assert all(not item.kwargs for item in calls.await_args_list)


@pytest.mark.asyncio
async def test_h20_timeout_preserves_only_recent_rates(monkeypatch):
    """断网时仅可沿用有效期内的参考汇率，未来、陈旧和过大的响应均拒绝。"""
    assert not fx._parse(xml(1), False).recent()
    assert not fx._parse(xml(-8), False).recent()
    with pytest.raises(ValueError):
        fx._parse(b"x" * 40000, False)
    get = AsyncMock(side_effect=TimeoutError)
    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    cache = fx.RateCache()
    assert await cache.current() is None and await cache.current() is None
    assert get.await_count == 2
    cache._value = fx._parse(xml(-1), False)
    cache._next_refresh = 0
    assert (await cache.current()).day == day(-1)
    cache._value = fx._parse(xml(-8), False)
    assert await cache.current() is None
