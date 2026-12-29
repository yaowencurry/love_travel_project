from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from travel_agent.agent import AgentService
from travel_agent.agent_models import AgentStage, ModelDecision
from travel_agent.api import app
from travel_agent.plan_store import JsonPlanStore


class ApiFakeModelClient:
    async def decide(self, *, stage: AgentStage, payload: dict) -> ModelDecision:
        return ModelDecision(
            stage=stage,
            message=f"{stage} 消息",
            summary=f"{stage} 摘要",
            extracted_request={
                "origin": "上海",
                "destination": "杭州",
                "days": 2,
                "travelers": 2,
                "budget_cny": 3000,
                "interests": ["亲子"],
            },
            decision_title="需要确认",
            recommended_action="确认继续",
            options=["确认继续", "补充建议"],
            decision_items=[
                {
                    "title": "儿童信息",
                    "summary": "儿童年龄或身高会影响门票和活动安排。",
                    "recommended_option": "孩子身高 100 厘米",
                    "options": ["孩子身高 100 厘米", "孩子 6 岁", "暂不确定"],
                    "placeholder": "例如：孩子 5 岁，身高 110 厘米",
                }
            ],
        )


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    import travel_agent.api as api

    monkeypatch.setattr(api, "agent_service", AgentService(model_client=ApiFakeModelClient()))
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def persisted_client(monkeypatch: pytest.MonkeyPatch, tmp_path) -> TestClient:
    import travel_agent.api as api

    store = JsonPlanStore(tmp_path / "plans.json")
    monkeypatch.setattr(api, "agent_service", AgentService(model_client=ApiFakeModelClient(), plan_store=store))
    with TestClient(app) as test_client:
        yield test_client


def test_create_agent_session_endpoint_returns_conversation_state(client: TestClient) -> None:
    response = client.post("/api/agent/sessions", json={"message": "上海到杭州两天亲子游"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["id"].startswith("agent_")
    assert payload["stage"] == "requirements_review"
    assert payload["pending_decision"] is None
    assert payload["messages"][0]["role"] == "user"


def test_add_agent_message_continues_same_session(client: TestClient) -> None:
    created = client.post("/api/agent/sessions", json={"message": "上海到杭州两天亲子游"}).json()
    import travel_agent.api as api

    client.portal.call(api.agent_service.wait_for_idle)
    current = client.get(f"/api/agent/sessions/{created['id']}").json()

    assert current["pending_decision"]["decision_items"][0]["title"] == "出行时间"
    assert current["pending_decision"]["decision_items"][0]["input_type"] == "date_range"

    response = client.post(
        f"/api/agent/sessions/{created['id']}/messages",
        json={
            "message": "确认继续",
            "decision_id": current["pending_decision"]["id"],
            "action": "confirm",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["id"] == created["id"]
    assert payload["pending_decision"] is None
    assert any(message["content"] == "确认继续" for message in payload["messages"])


def test_agent_event_stream_replays_existing_events(client: TestClient) -> None:
    created = client.post("/api/agent/sessions", json={"message": "上海到杭州两天亲子游"}).json()
    import travel_agent.api as api

    client.portal.call(api.agent_service.wait_for_idle)

    response = client.get(f"/api/agent/sessions/{created['id']}/events?replay=true")

    assert response.status_code == 200
    lines = response.text.splitlines()
    assert "event: session.created" in lines
    assert "event: agent.block" in lines
    assert "event: agent.decision_required" in lines


def test_plan_detail_can_be_loaded_by_session_id(persisted_client: TestClient) -> None:
    created = persisted_client.post("/api/agent/sessions", json={"message": "上海到杭州两天亲子游"}).json()
    import travel_agent.api as api

    persisted_client.portal.call(api.agent_service.wait_for_idle)

    response = persisted_client.get(f"/api/plans/{created['id']}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["id"] == created["id"]
    assert payload["session"]["messages"][0]["content"] == "上海到杭州两天亲子游"
    assert payload["summary"] == "requirements_review 摘要"


def test_recent_plans_returns_three_newest_saved_plans(persisted_client: TestClient) -> None:
    import travel_agent.api as api

    for index in range(4):
        persisted_client.post("/api/agent/sessions", json={"message": f"上海到杭州两天亲子游 {index}"})
        persisted_client.portal.call(api.agent_service.wait_for_idle)

    response = persisted_client.get("/api/plans/recent")

    assert response.status_code == 200
    payload = response.json()
    assert [item["title"] for item in payload] == [
        "上海 → 杭州 2 天",
        "上海 → 杭州 2 天",
        "上海 → 杭州 2 天",
    ]
    assert len(payload) == 3
    assert all(item["id"].startswith("agent_") for item in payload)
    # 完整入口返回全部摘要，侧栏继续只展示最近三条，两个入口使用同一顺序。
    archive = persisted_client.get("/api/plans").json()
    assert len(archive) == 4 and archive[:3] == payload
    # 空白不应命中全部归档，也不允许提交过长的检索词。
    assert persisted_client.post("/api/plans/search", json={"query":" "}).json() == []
    assert persisted_client.post("/api/plans/search", json={"query":"行"*121}).status_code == 422
    # 日期区间属于摘要，检索不需要从每个归档加载完整对话和行程。
    assert all(set(item) == {"id", "title", "stage", "summary", "updated_at", "date_range"} for item in archive)
