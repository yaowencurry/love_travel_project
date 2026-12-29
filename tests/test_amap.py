"""用高德格式的模拟响应核对坐标、POI 标识和鉴权失败分支。"""
import httpx
import pytest
from travel_agent.plan_adjustments import Place, places, drive


@pytest.mark.asyncio
@pytest.mark.parametrize(("fee", "expected"), [("32.5", 32.5), ("0", 0), ([], None), (None, None)])
async def test_amap_route(monkeypatch, fee, expected):
    """收费、免费和缺价的路线均可算路，缺价不计成免费。"""
    calls = []
    def reply(req):
        calls.append(req.url.path)
        if req.url.path.endswith("/text"):
            data = {"pois":[{"name":"余村停车场","id":"P1","location":"119.600000,30.400000"}]}
        elif req.url.path.endswith("/convert"):
            assert req.url.params["coordsys"] == "gps"
            data = {"locations":"120.100000,30.300000"}
        else:
            assert req.url.params["destination_id"] == "P1"
            assert req.url.params["origin"] == "120.100000,30.300000"
            data = {"route":{"paths":[{"distance":"75000","cost":{"duration":"4500", **({"tolls": fee} if fee is not None else {})}}]}}
        return httpx.Response(200,json={"status":"1",**data})
    native = httpx.AsyncClient
    monkeypatch.setenv("AMAP_WEB_SERVICE_KEY","local-test")
    monkeypatch.setattr(httpx,"AsyncClient",lambda **kw:native(transport=httpx.MockTransport(reply),**kw))
    end = (await places("余村停车场"))[0]
    leg = await drive(Place(name="杭州",lon=120.1,lat=30.2),end)
    assert (leg.provider,leg.km,leg.minutes)==("amap",75,75)
    assert leg.tolls_cny == expected
    assert len(calls)==3 and end.crs=="GCJ02"


@pytest.mark.asyncio
async def test_quota_error(monkeypatch):
    native = httpx.AsyncClient
    monkeypatch.setenv("AMAP_WEB_SERVICE_KEY","local-test")
    monkeypatch.setattr(httpx,"AsyncClient",lambda **kw:native(transport=httpx.MockTransport(
        lambda req:httpx.Response(200,json={"status":"0","infocode":"10003"})),**kw))
    with pytest.raises(ValueError,match="10003"):
        await places("停车场")


@pytest.mark.asyncio
async def test_nearby_preserves_confirmed_coordinates(monkeypatch):
    """周边检索使用所选终点，按距离排序；返回的地点仍能用于高德算路。"""
    from travel_agent.amap import nearby
    calls = []
    def reply(req):
        calls.append(req.url.path)
        assert req.url.params["location"] == "119.600000,30.400000"
        assert req.url.params["keywords"] == "充电站"
        assert req.url.params["sortrule"] == "distance"
        return httpx.Response(200,json={"status":"1","pois":[{"name":"测试站","id":"P2","location":"119.61,30.41"}]})
    client = httpx.AsyncClient
    monkeypatch.setenv("AMAP_WEB_SERVICE_KEY","local-test")
    monkeypatch.setattr(httpx,"AsyncClient",lambda **kw:client(transport=httpx.MockTransport(reply),**kw))
    hits = await nearby(Place(name="游客中心",lon=119.6,lat=30.4,crs="GCJ02"),"充电站")
    assert calls == ["/v5/place/around"]
    assert hits[0].crs == "GCJ02" and hits[0].poi_id == "P2"
