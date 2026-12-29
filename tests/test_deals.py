"""验证只读搜索在税费缺失、限流以及不可信商品链接下的行为。"""

import asyncio
from datetime import date

import httpx
import pytest

from travel_agent.deals import client
from travel_agent.deals.adapters import arguments, cents, normalize
from travel_agent.deals.models import Search


def query(**overrides):
    values = {
        "destination": "杭州",
        "start": date(2030, 1, 3),
        "end": date(2030, 1, 5),
        "adults": 2,
    }
    return Search.model_validate(values | overrides)


def hotel():
    """测试专用报价，税前、每晚和含税总价刻意不同。"""
    return {
        "hotelId": 10,
        "name": {"display": "合成客栈"},
        "prices": {
            "currency": "CNY",
            "dayCount": 2,
            "nightlyBeforeTax": {"amount": "290.10"},
            "stayTotalWithTax": {"amount": "620.25"},
        },
        "bookUrl": "https://www.trip.com/hotels/test",
    }


def parse(rows):
    return normalize(
        query(),
        client.Structured(
            meta=client.Business(businessStatus="SUCCESS"), data={"hotels": rows}
        ),
    )


def test_hotel_price_basis():
    assert parse([hotel(), hotel()]).offers[0].total == 62025
    assert len(parse([hotel(), hotel()]).offers) == 1
    assert parse([hotel() | {"prices": {"currency": "USD"}}]).offers[0].total is None
    assert cents("0") == 0 and cents(None) is None and cents("NaN") is None
    assert arguments(query(ages=[7]))["stay"]["children"] == [{"age": 7}]
    with pytest.raises(ValueError):
        query(rooms=2)
    with pytest.raises(ValueError):
        query(end=date(2030, 1, 2))
    with pytest.raises(ValueError):
        query(destination="12345678901")


def test_security_boundaries():
    for url in (
        "https://trip.com.example.org",
        "https://trip.com@evil.test",
        "javascript:alert(1)",
        "https://evil.test\\@trip.com",
    ):
        with pytest.raises(client.SearchError):
            parse([hotel() | {"bookUrl": url}])
    assert not parse([]).offers
    assert "不能" in parse([]).notices[0]


async def test_same_search_and_reload(monkeypatch):
    """同条件并发调用仅一次，手动刷新绕过缓存。"""
    calls = []

    async def fake(kind, args):
        calls.append(kind)
        return client.Structured(
            meta=client.Business(businessStatus="SUCCESS"), data={"hotels": [hotel()]}
        )

    monkeypatch.setattr(client, "call", fake)
    provider = client.Provider()
    first, second = await asyncio.gather(
        provider.search(query()), provider.search(query())
    )
    assert len(calls) == 1 and second.cached and not first.cached
    provider.last = 0
    await provider.search(query(), True)
    assert len(calls) == 2


def test_mcp_transport():
    ok = httpx.Response(
        200,
        text='event: message\ndata: {"jsonrpc":"2.0","id":2,"result":{"ok":true}}\n\n',
        headers={"content-type": "text/event-stream"},
        request=httpx.Request("POST", client.URL),
    )
    assert client.decode(ok, 2) == {"ok": True}
    with pytest.raises(client.SearchError):
        client.decode(ok, 1)
    with pytest.raises(client.SearchError, match="频繁"):
        client.decode(httpx.Response(429), 2)


def test_station_names_and_price():
    """请求虹桥时不能把松江的低票价当作虹桥站报价。"""
    q = query(kind="train", origin="上海虹桥", destination="杭州东", end=None)
    row = {
        "departure": {"name": "上海松江"},
        "arrival": {"name": "杭州東"},
        "departureDateTime": "2030-01-03 10:00:00",
        "arrivalDateTime": "2030-01-03 11:40:00",
        "trainNumbers": ["G121"],
        "offerId": "1",
        "bookingLinks": {"online": "https://www.trip.com/t/item"},
        "cheapestPrice": {"amount": "77.50", "currency": "CNY"},
    }
    rows = [row, row | {"departure": {"name": "上海虹橋"}, "offerId": "2"}]
    result = normalize(
        q,
        client.Structured(
            meta=client.Business(businessStatus="SUCCESS"), data={"offers": rows}
        ),
    )
    assert [o.mismatch for o in result.offers] == [False, True]
    assert result.offers[0].total == 7750 and result.offers[0].duration == 100


def test_chat_matching_never_forwards_free_text():
    """仅当本轮给出日期、人数、地点和查询许可，才准许执行一次查询。"""
    from travel_agent.deals.planning import Intent, brief, verified

    plan = Intent(
        kind="hotel", destination="杭州", start="2030-01-03", end="2030-01-05", adults=2
    )
    msg = "用 Trip.com 查杭州酒店 2030年1月3日 到 2030年1月5日，2位成人"
    params = verified(msg, plan)
    assert params == query()
    for text in (
        "不要联网。" + msg,
        msg.replace("杭州", "苏州"),
        msg.replace("2位", "3位"),
        msg.replace("2030年", "2031年"),
        "查杭州酒店",
        msg + "带孩子",
    ):
        with pytest.raises(client.SearchError):
            verified(text, plan)
    data = parse([hotel() | {"availability": {"status": "AVAILABLE"}}])
    assert "trip.com" not in brief(data).model_dump_json()
    assert len(brief(data).rows) == 1 and not brief(data, ("合成客栈",)).rows


def test_cross_day_matching_and_rejected_availability():
    """换日必须是同一家酒店、同入住人数、同晚数且双方可用。"""
    from travel_agent.deals.catalog import rules
    from travel_agent.deals.compare import Board, Review, Step

    original = parse([hotel() | {"availability": {"status": "AVAILABLE"}}])
    other = original.model_copy(deep=True)
    other.query = query(start=date(2030, 1, 4), end=date(2030, 1, 6))
    other.offers[0].total = 53025
    cmd = Review(source=original, steps=[Step(key="move_days")], related=[other])
    assert "省 ¥90" in Board(cmd).run(rules).lines[0].notes[0]
    other.offers[0].availability = "SOLD_OUT"
    with pytest.raises(ValueError):
        Board(cmd).run(rules)
    other.query.adults = 3
    with pytest.raises(ValueError):
        Board(cmd).run(rules)


def test_route_cannot_substitute_a_different_hotel():
    """不信任从旧页面带回的车程，重新校验出发酒店及选择范围。"""
    from travel_agent.deals.catalog import rules
    from travel_agent.deals.compare import Board, Journey, Review, Step
    from travel_agent.map_models import DriveLeg, Place

    source = parse([hotel()])
    start = Place(name="其他酒店", lat=30, lon=120)
    leg = DriveLeg(
        start=start, end=Place(name="东站", lat=30.1, lon=120), minutes=19, km=5
    )
    cmd = Review(
        source=source,
        steps=[Step(key="day_base")],
        chosen=["h10"],
        journeys=[Journey(id="h10", legs=[leg])],
    )
    with pytest.raises(ValueError):
        Board(cmd).run(rules)
    start.name = "合成客栈"
    assert "19分" in Board(cmd).run(rules).lines[0].notes[0]


def test_explicit_sold_out_replacement_does_not_mutate_source():
    """旧价替换须排除拒绝项，疑问、假设、改期及特定房型都不能判为整店无房。"""
    from travel_agent.deals.dialogue import replacement

    data = parse(
        [
            hotel()
            | {
                "hotelId": i,
                "name": {"display": name},
                "availability": {"status": "AVAILABLE"},
            }
            for i, name in enumerate(["东湖酒店", "西湖酒店", "南山宾馆"])
        ]
    )
    for statement in (
        "东湖酒店售罄了吗？",
        "如果东湖酒店已售罄。",
        "东湖酒店双床房售罄。",
        "东湖酒店满房，改期吧。",
        "听说东湖酒店已售罄",
    ):
        assert replacement(statement, data) is None
    result = replacement("东湖酒店 已售罄。保留原计划。", data, ("西湖酒店",))
    assert result.cached and [o.title for o in result.offers] == ["南山宾馆"]
    assert len(data.offers) == 3 and not data.cached and result.checked == data.checked


def test_no_history_link_in_model_payload():
    """上下文只给相关追问提供必要摘要，无关问题不召回报价。"""
    from travel_agent.deals.planning import previous_prices

    data = parse([hotel() | {"availability": {"status": "AVAILABLE"}}])
    assert previous_prices("刚才报价中还有更便宜的么", data).rows[0].name == "合成客栈"
    assert previous_prices("换日期重新查之前的报价", data) is None
    assert previous_prices("附近有什么展览", data) is None
