"""两个独立浏览器对同一服务操作。只在临时目录中使用合成会话，不启动真实账号登录。"""
import asyncio
import hashlib
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from travel_agent import api, source_accounts as sources
from travel_agent.agent_models import AgentSession, ChatMessage
from travel_agent.browser_identity import COOKIE, device, directory
from travel_agent.dianping import Dianping, DiningQuery
from travel_agent.plan_store import JsonPlanStore, PlanNotFoundError
from travel_agent.xhs_cli import XhsCliResearchProvider


@pytest.fixture()
def online(tmp_path, monkeypatch):
    monkeypatch.setenv("TRAVEL_AGENT_PROVIDER","deepseek")
    monkeypatch.chdir(tmp_path)
    store = JsonPlanStore(tmp_path/"archive.json")
    monkeypatch.setattr(api.agent_service, "plan_store", store)
    monkeypatch.setattr(api.agent_service, "sessions", {})
    return store


def test_browser_separation_even_for_in_memory_chat_and_sse(online):
    with closing(TestClient(api.app,base_url="https://testserver")) as a, closing(
        TestClient(api.app,base_url="https://testserver")) as b:
        url="/api/source-accounts"
        assert b.post(url+"/xhs").status_code == 409
        assert a.get(url).json()["xhs"]["state"] == "off"
        b.get(url)
        assert a.cookies[COOKIE] != b.cookies[COOKIE]
        assert a.post(url+"/xhs").status_code==403
        assert a.delete(url+"/xhs",headers={"X-Travel-Source":"settings","Sec-Fetch-Site":"cross-site"}).status_code==403
        key = hashlib.sha256(a.cookies[COOKIE].encode()).hexdigest()
        token=device.set(key)
        session=AgentSession(messages=[ChatMessage(content="合成测试")])
        try:
            online.save(session)
            api.agent_service.sessions[session.id]=session
            home=directory("xhs")
            home.mkdir(parents=True)
            (home/"connected").touch()
        finally:
            device.reset(token)
        assert a.get(url).json()["xhs"]["state"]=="connected"
        assert b.get(url).json()["xhs"]["state"]=="off"
        assert b.delete(url+"/xhs",headers={"X-Travel-Source":"settings"}).status_code == 200
        assert home.exists()
        assert a.get("/api/plans").json()[0]["id"]==session.id
        assert b.get("/api/plans").json()==[]
        assert b.get("/api/plans/recent").json()==[]
        assert key not in a.get("/api/plans/"+session.id).text
        for path in ("/api/plans/"+session.id,"/api/plans/"+session.id+"/export",
                     "/api/agent/sessions/"+session.id, "/api/agent/sessions/"+session.id+"/events"):
            assert b.get(path).status_code==404
        assert b.post("/api/agent/sessions/"+session.id+"/messages", json={"message":"测试"}).status_code==404
        assert a.delete(url+"/xhs",headers={"X-Travel-Source":"settings"}).status_code==200
        assert not home.exists()
        assert not online.path.exists()


@pytest.mark.asyncio
async def test_accounts_never_use_default_profile(online, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY","test-only")
    query=DiningQuery(city="成都",keyword="火锅")
    client=XhsCliResearchProvider()
    async def check(owner):
        token=device.set(owner)
        try:
            await asyncio.sleep(0)
            assert (await Dianping().search(query)).state=="login_required"
            result=await client.research(None,[])
            assert not result.searched and result.outcome=="not_authenticated"
            env=client._subprocess_env()
            assert owner in env["HOME"] and "DEEPSEEK_API_KEY" not in env
            return env["HOME"]
        finally:
            device.reset(token)
    paths=await asyncio.gather(check("a"*64),check("b"*64))
    assert paths[0]!=paths[1]


def test_previous_public_archive_kept_separate(online):
    old=AgentSession()
    online.save(old)
    before=online.path.read_bytes()
    new=AgentSession()
    token=device.set("a"*64)
    try:
        online.save(new)
        assert len(online.recent())==2
        device.set("b"*64)
        assert [s.id for s in online.recent()]==[old.id]
        with pytest.raises(PlanNotFoundError):
            online.save(new)
    finally:
        device.reset(token)
    assert online.path.read_bytes()==before
    assert online.get(new.id).id==new.id


def test_production_event_loop_can_start_and_finish_login_worker(tmp_path,monkeypatch):
    """在和生产相同的 uvloop 上经过实际子进程管道。仅模拟子进程协议，绝不访问第三方。"""
    uvloop=pytest.importorskip("uvloop")
    executable=tmp_path/"worker"
    # 输出最小 PNG 头作为管道探针，验证调用参数兼容和终态提交，不作为真实扫码证据。
    executable.write_text("#!/bin/sh\necho iVBORw0KGgo=\necho connected\n")
    executable.chmod(0o700)
    monkeypatch.setattr(sources.sys,"executable",str(executable))
    home=tmp_path/"device"/"xhs"
    uvloop.run(sources._run(home,"xhs"))
    assert sources.connected(home)
    assert home not in sources.states and home not in sources.jobs


def test_cancel_does_not_revoke_a_completed_login(online):
    """浏览器还显示取消时，手机可能已经确认。只有明确解绑才可删除成功的登录。"""
    with closing(TestClient(api.app,base_url="https://testserver")) as c:
        root="/api/source-accounts"
        c.get(root)
        token=device.set(hashlib.sha256(c.cookies[COOKIE].encode()).hexdigest())
        try:
            home=directory("dianping")
            home.mkdir(parents=True)
            (home/"connected").touch()
        finally:
            device.reset(token)
        headers={"X-Travel-Source":"settings"}
        assert c.delete(root+"/dianping?cancel_only=true",headers=headers).json()["state"]=="connected"
        assert sources.connected(home)
        assert c.delete(root+"/dianping",headers=headers).json()["state"]=="off"


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["restricted", "verification", "timeout"])
async def test_qr_worker_failure_is_not_an_endless_wait(tmp_path, monkeypatch, reason):
    """仅模拟子进程状态管道。失败要结束轮询，不保留图片、资料或正在运行的任务。"""
    tool=tmp_path/"bin"/"node"
    tool.parent.mkdir()
    tool.write_text("#!/bin/sh\necho retrying\necho "+reason+"\n")
    tool.chmod(0o700)
    monkeypatch.setattr(sources,"TOOLS",tmp_path)
    home=tmp_path/"device"/"dianping"
    try:
        await sources._run(home,"dianping")
        assert sources.states[home].state==reason
        assert not sources.states[home].image and not home.exists() and home not in sources.jobs
    finally:
        sources.states.pop(home,None)
