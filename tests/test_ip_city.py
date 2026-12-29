"""城市接口只依赖实际连接，不能通过 URL、浏览器自填转发头或缓存查到别人的位置。"""
from contextlib import closing

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from travel_agent import ip_city


@pytest.mark.parametrize("code,name,region,expected", [
    ("CN", "Jinrongjie (Xicheng District)", "Beijing", "北京"),
    ("CN", "Pudong", "Shanghai", "上海"), ("CN", "Hangzhou (Xihu District)", "Zhejiang", "杭州"),
    ("CN", "Hangzhou", "Zhejiang", "杭州"), ("CN", "Xi'an", "Shaanxi", "西安"),
    ("CN", "Suzhou", "Jiangsu", "苏州"), ("CN", "Suzhou", "Anhui", "宿州"),
    ("US", "Mountain View", "California", "Mountain View"), ("US", "Shanghai", "", "Shanghai"),
    ("CN", "Unknown", "", None), ("CN", "...", "", None),
])
def test_city_names(code, name, region, expected):
    record = {"country":{"iso_code":code},"subdivisions":[{"names":{"en":region}}],"city":{"names":{"en":name}}}
    assert ip_city.city_name(record) == expected
    assert ip_city.city_name({"country":{"iso_code":"CN"}}) is None


@pytest.mark.parametrize("value", ["", "::1", "192.168.1.1", "127.0.0.1", "224.0.0.1",
                                   "10.0.0.1", "1.1.1.1, 8.8.8.8", "not-an-ip", "2001:db8::1"])
def test_skip_non_public(monkeypatch, value, tmp_path):
    monkeypatch.setattr(ip_city.maxminddb, "open_database", lambda _: pytest.fail("不应查询"))
    assert ip_city.lookup_city(value, tmp_path/"private.mmdb") is None


def test_missing_or_invalid_database(tmp_path):
    db = tmp_path/"city.mmdb"
    assert ip_city.lookup_city("8.8.8.8", db) is None
    db.write_bytes(b"invalid")
    assert ip_city.lookup_city("8.8.8.8", db) is None


@pytest.mark.parametrize("peer,expected", [("127.0.0.1", "223.5.5.5"), ("8.8.8.8", "8.8.8.8")])
def test_no_arbitrary_address_and_no_cache(monkeypatch, peer, expected):
    seen = []
    def lookup(value, _path):
        seen.append(value)
        return "杭州"
    monkeypatch.setattr(ip_city, "lookup_city", lookup)
    app = FastAPI()
    app.include_router(ip_city.router)
    with closing(TestClient(app, client=(peer, 6000))) as client:
        response = client.get("/api/map/ip-city?ip=1.1.1.1", headers={
            "X-Forwarded-For": "1.1.1.1", "X-Real-IP": "1.1.1.1", "X-Travel-Client-IP": "223.5.5.5"})
    assert seen == [expected]
    assert response.json() == {"city":"杭州"}
    assert "no-store" in response.headers["cache-control"]
