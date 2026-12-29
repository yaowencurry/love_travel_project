"""验证预览与写入边界，避免错用地点、重复追加或覆盖原行程。"""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from travel_agent import note_import as feature
from travel_agent.adjustment_api import adjustment_router
from travel_agent.agent import AgentService
from travel_agent.agent_models import AgentSession, AgentSnapshot, XhsNoteExample
from travel_agent.models import DayPlan, TripRequest
from travel_agent.plan_store import JsonPlanStore
from travel_agent.xhs_cli import NoteResearchResult


def test_confirm_preview_and_read_archive(tmp_path, monkeypatch):
    store = JsonPlanStore(tmp_path / "plans.json")
    session = AgentSession(stage="completed", trip_request=TripRequest(origin="杭州", destination="安吉", days=1),
        snapshots=[AgentSnapshot(stage="completed", summary="完成", itinerary=[
            DayPlan(day=1,title="安吉",morning="出发",afternoon="散步",evening="回家")])])
    store.save(session)
    app = FastAPI()
    # 导入和移除由两个路由处理，复用同一个临时归档以验证版本冲突。
    service = AgentService(plan_store=store)
    app.include_router(feature.note_import_router(service))
    app.include_router(adjustment_router(service))
    api = TestClient(app)
    base = f"/api/plans/{session.id}/note-import"
    url = "https://www.xiaohongshu.com/explore/example"
    quote = "余村适合下午散步。"
    async def read(self, request, messages):
        return NoteResearchResult(notes=[XhsNoteExample(url=url, title="周末", excerpt=quote)])
    async def extract(body):
        return [feature.Passage(place="余村", quote=body)]
    async def search(query):
        return [feature.Place(name=query, lon=120, lat=30, crs="GCJ02", poi_id="amap1")]
    monkeypatch.setattr(feature, "default_xhs_research_provider", lambda:feature.XhsHttpResearchProvider("http://localhost"))
    monkeypatch.setattr(feature.XhsHttpResearchProvider, "research", read)
    monkeypatch.setattr(feature, "extract", extract)
    monkeypatch.setattr(feature.amap, "search", search)
    assert api.post(base+"/preview",json={"text":"无链接"}).status_code == 422
    def preview():
        return api.post(base+"/preview",json={"text":url}).json()["ticket"]
    params = dict(ticket=preview(), candidate=0, day=1, period="afternoon", version=session.updated_at.isoformat(), poi_id="amap1")
    assert not store.get(session.id).session.imported_stops
    assert api.post(base+"/apply",json={**params,"poi_id":"other"}).status_code == 422
    assert api.post(base+"/apply",json=params).is_success
    saved = store.get(session.id).session
    assert saved.snapshots[-1].itinerary[0].afternoon == "散步"
    assert saved.imported_stops["1/afternoon"][0].quote == quote
    assert api.post(base+"/apply",json=params).status_code == 409
    params.update(ticket=preview(), version=saved.updated_at.isoformat())
    assert api.post(base+"/apply",json=params).status_code == 409
    assert len(store.get(session.id).session.imported_stops["1/afternoon"]) == 1
    # 只允许删除当前归档版本中的精确匹配，旧版本和混合写入均不能误删地点。
    endpoint = f"/api/plans/{session.id}/adjustments"
    stop = saved.imported_stops["1/afternoon"][0]
    removal = dict(day=1, period="afternoon", note_id=stop.note_id, poi_id=stop.poi_id)
    payload = dict(version=saved.updated_at.isoformat(), remove_imported_stop=removal)
    assert api.patch(endpoint, json={**payload, "costs": {"meal": 0}}).status_code == 422
    assert api.patch(endpoint, json={**payload, "remove_imported_stop": {**removal, "note_id": "other"}}).status_code == 422
    assert api.patch(endpoint, json=payload).is_success
    assert api.patch(endpoint, json=payload).status_code == 409
    assert not store.get(session.id).session.imported_stops


def test_parallel_archive_writes_preserve_each_plan(tmp_path):
    """不同归档实例并发保存时，每个方案都应能从磁盘独立读回。"""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    path = tmp_path / "plans.json"
    ready = Barrier(6)
    def save(index):
        session = AgentSession(id=f"agent_test_{index}")
        ready.wait()
        JsonPlanStore(path).save(session)
        return session.id
    with ThreadPoolExecutor(max_workers=6) as pool:
        ids = list(pool.map(save, range(6)))
    assert [JsonPlanStore(path).get(sid).id for sid in ids] == ids
