"""覆盖真实工具不可用时的只读路径，防止报价、库存或用户数据混入备用链接。"""
from base64 import urlsafe_b64decode
from datetime import date
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from travel_agent.deals import api, client
from travel_agent.deals.air import flight_arguments
from travel_agent.deals.flight_links import flight_alternative
from travel_agent.deals.models import Search


def flight(**changes):
    return Search.model_validate(dict(kind="flight", origin="上海", destination="北京",
                                      start="2030-01-12", nonstop=True) | changes)


def search_bytes(url):
    """验证链接只携带公开搜索所需字段，且不包含任何登录信息。"""
    link = urlsplit(url)
    assert (link.scheme, link.netloc, link.path) == ("https", "www.google.com", "/travel/flights/search")
    query = parse_qs(link.query)
    assert set(query) == {"hl", "curr", "tfs"}
    return urlsafe_b64decode(query["tfs"][0] + "===")


def test_city_and_airport_scope():
    # 机场与同名城市必须区分，不能将指定虹桥的行程扩大到浦东。
    city = flight()
    airport = flight(origin="SHA", destination="PEK")
    assert flight_arguments(city)["route"]["departureType"] == "CITY"
    assert flight_arguments(airport)["route"]["departureType"] == "AIRPORT"
    wide = search_bytes(flight_alternative(city, "").links[0].url)
    assert all(k in wide for k in (b"SHA", b"PVG", b"PEK", b"PKX"))
    narrow = search_bytes(flight_alternative(airport, "").links[0].url)
    assert b"SHA" in narrow and b"PEK" in narrow and b"PVG" not in narrow and b"PKX" not in narrow


def test_range_and_cabin():
    q = flight(origin="HKG", destination="NRT", end=date(2030, 1, 14), adults=2, cabin="C")
    links = flight_alternative(q, "").links
    assert [item.day.day for item in links] == [12, 13, 14]
    for item in links:
        raw = search_bytes(item.url)
        assert item.day.isoformat().encode() in raw and b"HKG" in raw and b"NRT" in raw
        assert b"\x28\x00" in raw and b"\x40\x01\x40\x01\x48\x03" in raw


def test_tool_outage_is_distinct_from_empty_inventory(monkeypatch):
    # 模拟 MCP 的文本故障；普通空结果不会命中外站分支。
    async def unavailable(kind, arguments):
        client.RpcResult.model_validate({
            "isError": True, "content": [{"type": "text", "text": "Tool is unavailable"}],
        }).check_availability(kind)

    # 两个渠道均不可用才回退到外站入口，测试不能实际请求第三方。
    async def no_backup(query):
        raise client.QuoteUnavailable("暂时无法核实航班或酒店报价。")

    monkeypatch.setattr(client, "alternate", no_backup)
    monkeypatch.setattr(client, "call", unavailable)
    monkeypatch.setattr(api, "provider", client.Provider())
    app = FastAPI()
    app.include_router(api.router)
    with TestClient(app) as c:
        payload = flight().model_dump(mode="json")
        result = c.post("/api/planning/deals", json=payload)
        assert result.status_code == 200 and result.json()["status"] == "external_search"
        assert "offers" not in result.json() and "航班" in result.json()["message"]
        assert not api.provider.cache
        bad = c.post("/api/planning/deals", json=payload | {"end": "2030-01-10"})
        assert "links" not in bad.json()
        client.RpcResult(isError=False).check_availability("flight")
        assert c.post("/api/planning/deals", json=payload | {"kind":"hotel","end":"2030-01-13","destination":"杭州"}).status_code == 503
