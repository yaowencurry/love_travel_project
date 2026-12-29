"""覆盖历史计划读取、只改一个时段、报价选择、零元核算及过期提交。"""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from travel_agent.agent import AgentService
from travel_agent.agent_models import AgentSession, AgentSnapshot
from travel_agent.models import DayPlan, QuoteOption
from travel_agent.plan_store import JsonPlanStore
from travel_agent.adjustment_api import adjustment_router


@pytest.fixture
def archive(tmp_path):
    store = JsonPlanStore(tmp_path / "plans.json")
    day = DayPlan(day=1, title="余村", morning="出发", afternoon="散步", evening="回家")
    hotels = [QuoteOption(id=str(i), name="酒店", kind="hotel", provider="样例", price_cny=i)
              for i in (100, 200)]
    snapshot = AgentSnapshot(stage="completed", summary="完成", itinerary=[day], hotel_options=hotels,
                             selected_quote_ids=["100"])
    session = AgentSession(stage="completed", snapshots=[snapshot])
    store.save(session)
    app = FastAPI()
    app.include_router(adjustment_router(AgentService(plan_store=store)))
    return TestClient(app), session, store


def test_edit_and_budget(archive):
    api, original, store = archive
    url = "/api/plans/" + original.id
    version = original.updated_at.isoformat()
    # 新价格和局部修改同一次保存，选中的酒店计入一次，未知类别仍为空。
    patch = {"version":version, "costs":{"parking":0,"meal":88.55},
             "slot":{"day":1,"period":"afternoon","text":"参观展馆"}}
    assert api.patch(url+"/adjustments", json=patch).status_code == 200
    assert api.patch(url+"/adjustments", json=patch).status_code == 409
    day = store.get(original.id).session.snapshots[-1].itinerary[0]
    assert (day.morning, day.afternoon, day.evening) == ("出发","参观展馆","回家")
    rows = {r["category"]:r["amount"] for r in api.get(url+"/costs").json()}
    assert (rows["hotel"], rows["meal"], rows["parking"], rows["charging"]) == (100,88.55,0,None)


def test_invalid_edits_are_not_saved(archive):
    api, session, store = archive
    base = {"version":session.updated_at.isoformat()}
    for fields in ({"costs":{"meal":-1}}, {"costs":{"meal":0.001}},
                   {"slot":{"day":3,"period":"morning","text":"改动"}}):
        assert api.patch("/api/plans/"+session.id+"/adjustments",json={**base,**fields}).status_code == 422
    assert store.get(session.id).session.updated_at == session.updated_at


def test_coordinate_search(archive):
    api, _, _ = archive
    result = api.get("/api/map/places",params={"q":"120.15,30.27"})
    assert result.json()[0]["lon"] == 120.15


def test_meal_reference_replaces_manual_and_can_switch_back(archive):
    """切换餐费口径后只保留一份金额，读回时能复算人数与单价。"""
    api, session, store = archive
    path = "/api/plans/" + session.id
    def save(change):
        version = store.get(session.id).session.updated_at.isoformat()
        return api.patch(path + "/adjustments", json={"version":version, **change})
    line = {"name":"测试餐馆", "address":"安吉", "poi_id":"demo", "per_person":30.5, "diners":2}
    assert save({"costs":{"meal":100}}).is_success
    assert save({"meal_budget_lines":[line,line]}).is_success
    row = next(row for row in api.get(path+"/costs").json() if row["category"]=="meal")
    assert row["amount"]==122 and "参考价" in row["source"]
    assert save({"costs":{"meal":0}}).is_success
    assert store.get(session.id).session.meal_budget_lines==[]


def test_revised_activity_keeps_only_other_period_cost_evidence(archive):
    """旧方案的全天引文和被替换时段的引文保留在历史中，不参与新预算核对。"""
    from travel_agent.models import NoteCitation
    from travel_agent.plan_adjustments import expense_evidence

    _, session, _ = archive
    day = session.snapshots[-1].itinerary[0]
    for period, quote in [("morning", "停车10元"), ("afternoon", "门票20元"), (None, "充电5元")]:
        day.citations.append(NoteCitation(note_id="n", quote=quote, period=period,
                                          url="https://www.xiaohongshu.com/explore/n"))
    assert set(expense_evidence(session)) == {"parking", "attraction", "charging"}
    day.revised_periods.append("afternoon")
    assert set(expense_evidence(session)) == {"parking"}
    assert len(day.citations) == 3
    # 导出预算只列仍有效的原文，旧笔记中出现的金额不能代替实际分项报价。
    from travel_agent.itinerary_export import budget_section
    budget = "".join(budget_section(session))
    assert "停车 · 待补价" in budget and "停车10元" in budget
    assert "门票20元" not in budget and "充电5元" not in budget


def test_export_includes_saved_changes_and_known_costs(archive):
    """导出最新快照；用户输入保持纯文本，未知费用和零元分别显示。"""
    api, session, store = archive
    day = session.snapshots[-1].itinerary[0]
    day.morning = "<script>changed()</script>"
    session.cost_overrides = {"parking": 0}
    session.slot_places["1/morning"] = {"lon": 120.1, "lat": 30.2, "name": "游客中心", "crs": "GCJ02"}
    store.save(session)
    response = api.get("/api/plans/" + session.id + "/export")
    assert response.status_code == 200 and "attachment" in response.headers["Content-Disposition"]
    assert "&lt;script&gt;" in response.text and "<script>" not in response.text
    assert "停车 · 0" in response.text and "充电 · 待补价" in response.text
    assert "已知金额合计 100" in response.text and "待补价 5 项" in response.text
    assert "uri.amap.com/navigation" in response.text and "coordinate=gaode" in response.text
    session.stage = "plan_draft"
    store.save(session)
    assert api.get("/api/plans/" + session.id + "/export").status_code == 409


def test_partial_edit_keeps_location_until_explicitly_cleared(archive):
    """旧客户端只传文字时保留导航，用户清空地点时清除归档。"""
    api, session, store = archive
    url = f"/api/plans/{session.id}/adjustments"
    slot = {"day": 1, "period": "morning", "text": "参观展馆"}
    point = {"lon": 120.5, "lat": 30.5, "name": "展馆"}
    for changes, expected in [({"place": point}, True), ({"text": "延后参观"}, True), ({"place": None}, False)]:
        current = store.get(session.id).session
        response = api.patch(url, json={"version": current.updated_at.isoformat(), "slot": {**slot, **changes}})
        assert response.is_success
        assert ("1/morning" in store.get(session.id).session.slot_places) == expected
        exported = api.get(f"/api/plans/{session.id}/export").text
        assert ("导航到展馆" in exported) == expected


def test_packing_state_tracks_saved_names_only(archive):
    """保护版本一致性，未知项不会进入清单，清空后进度也一起清空。"""
    api, session, store = archive
    url = f"/api/plans/{session.id}/adjustments"
    def update(**changes):
        version = store.get(session.id).session.updated_at.isoformat()
        return api.patch(url, json={"version":version, **changes})
    assert update(packing_items=["雨伞", "头灯"]).is_success
    assert update(packed_items=["头灯", "头灯"]).is_success
    assert update(packed_items=["错项"]).status_code == 422
    assert update(packed_items=[], packing_items=[]).status_code == 422
    assert store.get(session.id).session.packed_items == ["头灯"]
    assert update(packing_items=[]).is_success
    assert store.get(session.id).session.packed_items == []


def test_custom_packing_list_and_clear(archive):
    """名单可去重和清空；与内置项同名时导出只绘制一个勾选框。"""
    api, session, store = archive
    url = f"/api/plans/{session.id}"
    for items in ([" 头灯 ", "头灯", "保存行程单", "<伞>"], []):
        version = store.get(session.id).session.updated_at.isoformat()
        assert api.patch(url + "/adjustments", json={"version": version, "packing_items": items}).is_success
        html = api.get(url + "/export").text
        assert html.count('type="checkbox"> 保存行程单') == 1
        assert html.count('type="checkbox"> 头灯') == bool(items)
        assert ('&lt;伞&gt;' in html) == bool(items)
        # 无自定义物品时仍需核对默认清单，筛选控件与完成提示各保留一份。
        assert html.count('class="packing-filter"') == 1
        assert html.count('class="packing-complete"') == 1


def test_day_title_retains_activity_and_rejects_unknown_day(archive):
    """更新快照及展示区块时保留活动内容；空白或未知日期不得产生半次修改。"""
    api, session, store = archive
    url = f"/api/plans/{session.id}/adjustments"
    old = session.snapshots[-1].itinerary[0].model_dump()
    version = session.updated_at.isoformat()
    for day, title in [(2, "不存在"), (1, "   "), (1, "两\n行")]:
        assert api.patch(url, json={"version": version, "day_title": {"day": day, "title": title}}).status_code == 422
    assert api.patch(url, json={"version": version, "day_title": {"day": 1, "title": " 河边漫步 "}}).is_success
    snap = store.get(session.id).session.snapshots[-1]
    assert snap.itinerary[0].model_dump() == {**old, "title": "河边漫步"}
    assert any(b.payload.get("itinerary", [{}])[0].get("title") == "河边漫步" for b in snap.blocks)


def test_named_copy_retries_keep_user_edits_and_original_archive(archive):
    """同一次复制即使重试也不能覆盖副本的后续修改，源归档保持原样。"""
    from uuid import uuid4

    api, original, store = archive
    url = f"/api/plans/{original.id}"
    version = original.updated_at.isoformat()
    for value in ("   ", "两\n行"):
        assert api.patch(url+"/adjustments", json={"version":version, "display_name":value}).status_code == 422
    request = {"version":version, "request_id":str(uuid4())}
    response = api.post(url+"/copy", json=request)
    assert response.status_code == 201
    clone = store.get(response.json()["id"]).session
    other_url = f"/api/plans/{clone.id}"
    assert api.patch(other_url+"/adjustments", json={"version":clone.updated_at.isoformat(),
                                                     "display_name":"周末方案", "costs":{"meal":17}}).is_success
    assert api.post(url+"/copy", json=request).json() == response.json()
    assert store.get(clone.id).title == "周末方案"
    assert store.get(clone.id).session.cost_overrides == {"meal":17}
    assert store.get(original.id).session == original
    original.stage = "plan_draft"
    store.save(original)
    assert api.post(url+"/copy", json={**request,"request_id":str(uuid4())}).status_code == 409


def test_map_dms_directions_and_limits(archive):
    """经纬次序由半球确定，超过极点或方向重复时禁止回退到地名搜索。"""
    api, _, _ = archive
    for query in ("30°15′0″S 120°9′0″W", """120°9'0"w, 30°15'0.0"s"""):
        point = api.get("/api/map/places", params={"q":query}).json()[0]
        assert (point["lon"],point["lat"]) == (-120.15,-30.25)
    for query in ("90°0′1″N 120°9′0″E", "30°0′60″N 120°9′0″E", "30°0′0″E 120°9′0″E"):
        assert api.get("/api/map/places", params={"q":query}).status_code == 422


def test_map_coordinate_uri_preserves_order_and_rejects_other_crs(archive):
    """两种输入顺序都有明确约定；坏坐标返回输入错误，无需调用地图服务。"""
    api, _, _ = archive
    for query in ("120.15，30.25", "geo:30.25,120.15", "GEO:30.25,120.15,18;crs=wgs84;u=5"):
        point = api.get("/api/map/places", params={"q":query}).json()[0]
        assert (point["lon"],point["lat"],point["crs"]) == (120.15,30.25,"WGS84")
    for query in ("geo:120,30", "181,30", "geo:30,120;crs=other", "geo:bad"):
        assert api.get("/api/map/places", params={"q":query}).status_code == 422
