"""模拟第三方边界。覆盖停服、恢复、多人价与错误数据；单测严禁访问供应商。"""

import httpx
import pytest

from travel_agent.deals import client
from travel_agent.deals.models import Search
from travel_agent.deals.planning import brief
from travel_agent.deals.railway import Schedule, ticket
from travel_agent.deals.routeanyday import parse

DAY = "2030-01-01"
STAMP = DAY + "T02:30:00Z"


@pytest.mark.asyncio
async def test_list_before_query(monkeypatch):
    """仅允许当下已开放的工具；未开放时连查询参数也不发送。"""
    methods = []
    tools = []

    async def send(self, url, json):
        methods.append(json["method"])
        body = {"protocolVersion": client.VERSION, "tools": tools}
        return httpx.Response(200, request=httpx.Request("POST", url),
                              json={"result": body, "id": json.get("id")})

    monkeypatch.setattr(httpx.AsyncClient, "post", send)
    with pytest.raises(client.QuoteUnavailable):
        await client.tools_call(client.URL, "train", {})
    assert methods == ["initialize", "notifications/initialized", "tools/list"]
    tools.append({"name": "search_trains"})
    await client.tools_call(client.URL, "train", {})
    assert methods[-1] == "tools/call"
    with pytest.raises(client.QuoteUnavailable):
        await client.tools_call(client.URL, "hotel", {})
    assert methods.count("tools/call") == 1


def page(*rows):
    return {"currency": "CNY", "freshness": {"cached": True, "observed_at": STAMP}, "results": list(rows)}


def test_party_fare():
    """人均排序和原始总价同时保留，不把币种、机场、人数不符的候选混入。"""
    q = Search(kind="flight", origin="上海", destination="北京", start=DAY, adults=2)
    data = dict(offer_id="one", price={"currency": "CNY", "amount": 1147}, observed_at=STAMP,
                departure_date=DAY, cabin="economy", duration_minutes=145, stops=0,
                price_scope="party", passengers={"adults": 2},
                legs=[{"from": "PVG", "to": "PEK", "departure": DAY+"T09:10",
                       "arrival": DAY+"T11:35", "flight_number": "TEST"}])
    result = parse(q, page(data, data | {"price": {"currency": "USD", "amount": 100}, "offer_id":"two"}))
    assert result.cached and len(result.offers) == 1
    assert result.offers[0].total == 57350 and "1147" in result.offers[0].basis
    for change in ({"origin":"虹桥机场"}, {"adults":3}, {"cabin":"C"}):
        with pytest.raises(client.QuoteUnavailable):
            parse(q.model_copy(update=change), page(data))


def test_rail_seat_and_station():
    """票价以角存放，同车无座代码不能覆盖二等座。实际跨日用历时计算。"""
    q = Search(kind="train", origin="上海虹桥", destination="北京", start=DAY)
    record = [""]*40
    record[3] = "G123"
    record[6:12] = ["AOH", "VNP", "20:25", "04:08", "07:43", "Y"]
    record[30:33] = ["有", "有", "13"]
    record[39] = "9187900013M095800021O058400021O058403066"
    raw = "|".join(record)
    data = Schedule(result=[raw], map={"AOH":"上海虹桥","VNP":"北京南"})
    cities = {"AOH":"上海","VNP":"北京"}
    o = ticket(raw, data, cities, q)
    assert o.total == 58400 and "二等座" in o.basis and o.reach == "2030-01-02T04:08"
    assert not ticket(raw, data, cities, q.model_copy(update={"destination":"北京西站"}))
    record[30] = "无"
    assert ticket("|".join(record), data, cities, q).total == 95800


@pytest.mark.asyncio
async def test_backup_and_scope(monkeypatch):
    """只查 Trip.com 时不复用其他来源的缓存。展示全程价不等于已确认库存或税费。"""
    q = Search(destination="杭州", start=DAY, end="2030-01-03", adults=2)
    row = dict(name="样例", offer_id="stay", observed_at=STAMP, guests={"adults":2},
               lat=30.25, lng=120.15, check_in=DAY, check_out=str(q.end), nights=2,
               price={"currency":"CNY","amount":532}, price_scope="entire_stay",
               booking_url="https://routeanyday.com/go/test?ch=python")

    async def offline(*args):
        raise client.QuoteUnavailable()

    async def fallback(query):
        return parse(query, page(row))

    monkeypatch.setattr(client, "call", offline)
    monkeypatch.setattr(client, "alternate", fallback)
    provider = client.Provider()
    result = await provider.search(q)
    assert result.offers[0].total == 53200 and result.offers[0].link
    assert result.offers[0].availability == "QUOTED"
    assert brief(result).source == "RouteAnyDay" and len(brief(result).rows) == 1
    provider.last = 0
    with pytest.raises(client.SearchError, match="平台限制"):
        await provider.search(q, trip_only=True)
    for change in ({"nights":1}, {"price_scope":"nightly"}, {"guests":{"adults":1}}):
        with pytest.raises(client.QuoteUnavailable):
            parse(q, page(row | change))
