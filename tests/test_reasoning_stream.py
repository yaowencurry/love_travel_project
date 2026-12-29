"""用可控的 SDK 分片验证会话隔离、正文解析与流连接释放。"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from travel_agent.agent_models import AgentSession, ModelDecision
from travel_agent.llm import LLMConfig, OpenAIChatClient
from travel_agent.model_runner import ModelRunner
from travel_agent.reasoning_stream import publish_reasoning, read_decision_stream


class FakeStream:
    """故意让多个流交错，并附加无 choices 的用量分片，覆盖真实接口的结束形态。"""

    def __init__(self, text, answer):
        self.text = text
        self.answer = answer
        self.closed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        self.closed = True

    async def __aiter__(self):
        for fragment in (self.text, "。"):
            await asyncio.sleep(0)
            delta = SimpleNamespace(reasoning_content=fragment, content=None)
            yield SimpleNamespace(choices=[SimpleNamespace(delta=delta)])
        for fragment in (self.answer[:8], self.answer[8:]):
            yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=fragment))])
        yield SimpleNamespace(choices=[])


@pytest.mark.asyncio
async def test_interleaved_plans_keep_independent_text_and_decisions():
    # 两个行程共享一个客户端和 runner，验证每个片段只发给创建该请求的会话。
    client = OpenAIChatClient(LLMConfig(api_key="test", provider="deepseek", thinking=True, model="deepseek-flash"))
    sources = []

    async def create(**request):
        # 复核不输出思考片段，不得串入另一个并发会话。
        if not request.get("stream"):
            assert request["extra_body"]["thinking"]["type"] == "disabled"
            answer = SimpleNamespace(content='{"verdict":"无推荐","mentions":[]}')
            return SimpleNamespace(choices=[SimpleNamespace(message=answer)])
        assert request["stream"] and request["extra_body"]["thinking"]["type"] == "enabled"
        city = "杭州" if "杭州" in request["messages"][1]["content"] else "西安"
        decision = ModelDecision(stage="plan_draft", message=city, summary="最终数据")
        stream = FakeStream(city, decision.model_dump_json())
        sources.append(stream)
        return stream

    client._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    runner = ModelRunner(model_client=client, timeout_seconds=5, progress_interval_seconds=2)

    async def check(city):
        session = AgentSession()
        fragments = []

        def emit(target, name, data):
            assert target is session and name == "agent.reasoning"
            fragments.append(data)

        result = await runner.decide(session=session, stage="plan_draft", payload={"city": city},
                                     emit=emit, emit_thinking=AsyncMock())
        assert result.message == city and result.summary == "最终数据"
        assert "".join(item["text"] for item in fragments) == city + "。"
        assert fragments[-1]["state"] == "finished"
        return fragments[0]["run_id"]

    first, second = await asyncio.gather(check("杭州"), check("西安"))
    assert first != second and all(s.closed for s in sources)


@pytest.mark.asyncio
async def test_display_limit_preserves_complete_answer():
    """截断只对展示生效，不能让后续 JSON 丢失或导致校验重试。"""
    output = []
    with publish_reasoning(output.append):
        answer = await read_decision_stream(FakeStream("字" * 13000, '{"message":"完成"}'))
    assert answer == '{"message":"完成"}'
    assert len(output) == 1 and output[0].state == "truncated" and len(output[0].text) == 12000


@pytest.mark.asyncio
async def test_cancel_releases_stream_before_delivery():
    """新要求替换正在运行的旧请求时，不能再推送旧任务尾部或保留网络连接。"""
    source = FakeStream("旧任务", "{}")
    task = asyncio.create_task(read_decision_stream(source))
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert source.closed
