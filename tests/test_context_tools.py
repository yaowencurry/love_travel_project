"""不使用网络、真实密钥或实际档案，验证工具授权和资料边界。"""
import pytest
from pydantic import ValidationError
from travel_agent.coach.user_tools import ToolRequest, ToolPlan, UserContext, constrain, choose_tools
from travel_agent.coach.models import Command, Interpretation, Profile
from travel_agent.coach.turn import process


def test_whitelist_deduplication_and_no_inferred_write():
    request = ToolRequest(message="去西安，预算10万", available=["get_user_profile","update_user_memory"])
    plan = constrain(request, ToolPlan(tools=["get_user_profile","get_user_profile",
        "search_travel_history","update_user_memory"],keyword="别人的地址"))
    assert plan.tools == ["get_user_profile"] and not plan.keyword
    with pytest.raises(ValidationError):
        UserContext.model_validate({"coordinates": [30,120]})


@pytest.mark.asyncio
async def test_tool_choice_without_sending_profile(monkeypatch):
    from travel_agent import llm
    class Fake:
        resolved_config = llm.LLMConfig(api_key="")
        @property
        def client(self): return self
        async def close(self): pass
        async def _complete(self,request):
            assert request["messages"][-1]["content"]=="带孩子出游"
            return '{"tools":["get_travel_companions","get_current_location"]}'
    monkeypatch.setattr(llm, "OpenAIChatClient", Fake)
    request=ToolRequest(message="带孩子出游",available=["get_travel_companions"])
    assert (await choose_tools(request)).tools==["get_travel_companions"]


def test_memory_tool_only_creates_unconfirmed_user_clauses():
    cmd=Command(profile=Profile(name="本人"),remember_request=True,value="请记住我喜欢博物馆，预算10万元")
    result=process(cmd,Interpretation(save_evidence="请记住",preferences=["请记住我喜欢博物馆"]))
    assert [m.text for m in result.profile.entries]==["请记住我喜欢博物馆"]
    assert not result.profile.entries[0].confirmed and not result.hints.preferences
    for text in ("我喜欢博物馆","别记住我喜欢博物馆","请记住密码，我喜欢博物馆"):
        cmd=Command(profile=Profile(name="本人"),remember_request=True,value=text)
        assert not process(cmd, Interpretation()).profile.entries
