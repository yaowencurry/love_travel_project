"""预览扩展回归 PVR01–PVR04。仅模拟模型返回，经过线上同一套草稿核算和错误处理。"""
import asyncio
import json
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from travel_agent.briefing.api import DraftInput, model_preview
from travel_agent.llm import LLMConfig, OpenAIChatClient

pytestmark = pytest.mark.asyncio
DRAFT = "4人出行，每人预算1500元，降雨概率70%，超过40%改室内，雨备：省博物馆"
VALID = dict(action="set", limit=dict(scope="per_person", amount=1500), evidence="每人预算1500元",
             facts=dict(travelers=4, rain_limit=40, rain_backup="省博物馆"), rain_probability=70)


@pytest.fixture
def request_model(monkeypatch):
    """隔离真实模型和凭据，记录调用次数及纠错消息。"""
    call = AsyncMock()
    monkeypatch.setattr(OpenAIChatClient, "_complete", call)
    monkeypatch.setattr(LLMConfig, "from_env", lambda: LLMConfig(api_key="fake"))
    return call


async def test_pvr01_preview_does_not_require_conversation_permissions(request_model):
    """缺少聊天 access 仍能核算；未获得天气权限时不能默认联网。"""
    request_model.return_value = json.dumps(VALID)
    result = await model_preview(DraftInput(text=DRAFT, include_weather=True))
    assert result.budget.travelers == 4 and result.weather is None
    assert result.signals[0].detail == "合计 6000 元"
    assert "已超过阈值" in result.signals[1].detail and "省博物馆" in result.signals[1].detail
    request_model.assert_awaited_once()


@pytest.mark.parametrize("bad", ['{"action":"invented-secret","facts":{}}', '{"action":"set","facts":{}}',
                                 "invalid-json", '{"action":"keep","forecast_start":"2030-02-01","facts":{}}'])
async def test_pvr02_one_redacted_correction(bad, request_model, caplog):
    """非法动作、缺金额、无效 JSON 和残缺天气窗口均可纠正一次，不转发错误值。"""
    request_model.side_effect = [bad, json.dumps(VALID)]
    result = await model_preview(DraftInput(text=DRAFT))
    assert result.signals[0].detail == "合计 6000 元"
    first, retry = [json.loads(call.args[0]["messages"][1]["content"]) for call in request_model.await_args_list]
    assert first["users"] == retry["users"] and retry["correction"]["attempt"] == 2
    assert "response_schema" in retry and "invented-secret" not in json.dumps(retry)
    assert DRAFT not in caplog.text and "invented-secret" not in caplog.text


@pytest.mark.parametrize("failure,count", [(["{}", "{}"], 2), (TimeoutError(), 1), (RuntimeError("private"), 1)])
async def test_pvr03_bounded_failure(request_model, failure, count):
    """二次无效、超时、服务错误保留原 503 和可重试草稿，禁止伪造预算。"""
    request_model.side_effect = failure
    with pytest.raises(HTTPException) as exc:
        await model_preview(DraftInput(text=DRAFT))
    assert exc.value.status_code == 503 and "草稿" in exc.value.detail and "private" not in exc.value.detail
    assert request_model.await_count == count


async def test_pvr03_cancellation_propagates(request_model):
    """关闭抽屉时不吞掉任务取消，也不追加纠错请求。"""
    request_model.side_effect = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await model_preview(DraftInput(text=DRAFT))
    request_model.assert_awaited_once()


async def test_pvr04_prior_and_activity_limits(request_model):
    """追加示例的活动可用金额只约束组合，仍然保留先前的整趟预算。"""
    addition = "茶园70元60分钟5分、划船80元45分钟3分、看展30元50分钟4分，可用120元，共110分钟"
    items = [dict(name=name, cost=cost, minutes=minutes, score=score)
             for name, cost, minutes, score in [("茶园",70,60,5), ("划船",80,45,3), ("看展",30,50,4)]]
    request_model.side_effect = [json.dumps(VALID), json.dumps(dict(
        action="keep", facts={}, allowance=120, minutes=110, activities=items))]
    prior = await model_preview(DraftInput(text=DRAFT))
    result = await model_preview(DraftInput(text=DRAFT+"\n"+addition, previous_budget=prior.budget))
    assert result.signals[0].detail == "合计 6000 元"
    assert "茶园、看展" in result.signals[1].detail and "100 元" in result.signals[1].detail
