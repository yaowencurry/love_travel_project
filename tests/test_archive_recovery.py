"""损坏的本地归档须保持原样，以便用户用备份恢复。"""
import pytest
from fastapi.testclient import TestClient

from travel_agent import api
from travel_agent.agent_models import AgentSession
from travel_agent.plan_store import JsonPlanStore


@pytest.mark.parametrize("damaged", [b'{"agent_example":', b'[]', b'\xff'])
def test_corrupt_archive_is_preserved_and_recoverable(tmp_path, monkeypatch, damaged):
    # 先产生有效备份，再模拟损坏。全程仅访问本用例的临时路径。
    path = tmp_path / "plans.json"
    store = JsonPlanStore(path)
    previous = AgentSession()
    store.save(previous)
    backup = path.read_bytes()
    path.write_bytes(damaged)
    monkeypatch.setattr(api.agent_service, "plan_store", store)
    client = TestClient(api.app, raise_server_exceptions=False)
    assert client.get("/api/plans/recent").status_code == 503
    assert client.get(f"/api/plans/{previous.id}").status_code == 503
    with pytest.raises(RuntimeError, match="归档"):
        store.save(AgentSession())
    assert path.read_bytes() == damaged
    # 用户恢复备份后下次读取即可生效，无需重启服务。
    path.write_bytes(backup)
    assert client.get(f"/api/plans/{previous.id}").json()["session"]["id"] == previous.id
