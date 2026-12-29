"""验证商户推荐的证据隔离、候选比较、失效撤销和文本复核，不访问真实供应商。"""
from types import SimpleNamespace
from unittest.mock import AsyncMock

from mcp.types import CallToolResult
import pytest

from travel_agent.agent_models import ModelDecision, MealRecommendation
from travel_agent.dianping import DiningQuery, DiningResult, Restaurant, enrich_candidates
from travel_agent.llm import LLMConfig, OpenAIChatClient
from travel_agent.plan_view import snapshot_from_decision
from travel_agent.recommendation_policy import Sources, bind_recommendations, reviewed


def dining():
    """同商圈的两家合成餐厅。第二家适合吃素，不能把它的菜记到第一家。"""
    return DiningResult(query=DiningQuery(city="杭州", keyword="素食"), state="found", shops=[
        Restaurant(name="甲店", url="https://www.dianping.com/shop/a", region="武林"),
        Restaurant(name="乙店", url="https://www.dianping.com/shop/b", region="湖滨", category="素食")])


def plan():
    return ModelDecision(stage="plan_draft", message="乙店在湖滨", summary="午餐",
        meal_recommendations=[MealRecommendation(day=1, meal_type="lunch", name=name,
            area="错误地址", why_fit="商圈为湖滨", estimated_cny=99, kid_friendly=True)
            for name in ("乙店", "乙店二分店")])


async def test_each_branch_is_checked_after_first_fails():
    result = dining()
    client = SimpleNamespace(call_tool=AsyncMock(side_effect=[TimeoutError(), CallToolResult(
        content=[], structuredContent={**result.shops[1].model_dump(), "dishes": ["青菜豆腐"]})]))
    await enrich_candidates(client, result)
    assert client.call_tool.await_count == 2
    assert not result.shops[0].dishes and result.shops[1].dishes == ["青菜豆腐"]


def test_exact_match_and_revoked_access():
    payload = {"dianping": dining().model_dump()}
    decision = plan()
    bind_recommendations(decision, Sources.from_context(payload))
    assert [(m.name,m.area,m.estimated_cny) for m in decision.meal_recommendations] == [("乙店","湖滨",None)]
    assert not decision.meal_recommendations[0].kid_friendly
    first = snapshot_from_decision(decision, None, [], [], [])
    assert any(b.kind == "meals" for b in first.blocks)
    # 旧缓存仍有内容但已禁止查询，不能重新展示；之前的快照本身不修改。
    payload["turn_intent"] = {"access": {"dining": False}}
    bind_recommendations(decision, Sources.from_context(payload))
    revised = snapshot_from_decision(decision, first, [], [], [])
    assert not revised.meal_recommendations and not any(b.kind == "meals" for b in revised.blocks)
    assert len(first.meal_recommendations) == 1


@pytest.mark.parametrize("response", [
    "{}", '{"verdict":"证据不足","mentions":[]}', '{"verdict":"无推荐","mentions":[]}',
    '{"verdict":"有依据","mentions":[{"kind":"餐饮","name":"乙店二分店"}]}'])
def test_false_citation_and_invalid_review_cannot_publish(response):
    decision = plan()
    sources = Sources(dining=dining())
    bind_recommendations(decision, sources)
    checked = reviewed(decision, sources, response)
    assert checked.advice_only and "乙店" not in checked.message and not checked.meal_recommendations


def test_review_accepts_verified_shop():
    sources = Sources(dining=dining())
    decision = plan()
    bind_recommendations(decision, sources)
    assert reviewed(decision, sources, '{"verdict":"有依据","mentions":[{"kind":"餐饮","name":"乙店"}]}') is decision


async def test_free_text_cannot_introduce_hotel_outside_the_tools():
    client = OpenAIChatClient(LLMConfig(api_key="offline"))
    proposal = ModelDecision(stage="requirements_review", message="建议住虚构甲酒店", summary="甲酒店有电梯")
    client._complete = AsyncMock(side_effect=[proposal.model_dump_json(),
        '{"verdict":"有依据","mentions":[{"kind":"住宿","name":"虚构甲酒店"}]}'])
    checked = await client.decide(stage=proposal.stage, payload={"user_message": "不查网，推荐酒店"})
    assert checked.advice_only and "甲酒店" not in checked.message and not checked.suggestions


def test_revised_blocks_do_not_resurrect_old_hotels():
    """刷新或改排后，新版酒店区块只使用传入的当次候选，旧快照保持原样。"""
    from travel_agent.models import QuoteOption

    hotel = QuoteOption(id="stay1", kind="hotel", name="合成酒店", provider="test", price_cny=410)
    decision = ModelDecision(stage="plan_draft", message="查看行程", summary="安排")
    old = snapshot_from_decision(decision, None, [], [hotel], [])
    new = snapshot_from_decision(decision, old, [], [], [])
    assert any(block.kind == "lodging" for block in old.blocks)
    assert not new.hotel_options and not any(block.kind == "lodging" for block in new.blocks)


@pytest.mark.parametrize("second_valid", [True,False])
async def test_unverified_food_does_not_discard_a_new_verified_route(second_valid):
    """有日程时允许一次不含吃住推荐的重排，第二次未通过不能泄露任一轮内容或继续循环。"""
    client = OpenAIChatClient(LLMConfig(api_key="offline"))
    proposal = ModelDecision(stage="plan_draft", message="推荐虚构甲店", summary="行程",
        itinerary=[{"day":1, "title":"市区","morning":"走湖边","afternoon":"看展","evening":"推荐虚构甲店"}])
    route = proposal.model_copy(deep=True)
    route.message = "湖边散步，晚餐自行安排"
    route.itinerary[0].evening = "休息"
    rejected = '{"verdict":"证据不足","mentions":[]}'
    accepted = '{"verdict":"无推荐","mentions":[]}'
    client._complete = AsyncMock(side_effect=[proposal.model_dump_json(),rejected,route.model_dump_json(),
                                              accepted if second_valid else rejected])
    result = await client.decide(stage="plan_draft", payload={"user_message":"保留湖边散步"})
    assert client._complete.await_count == 4
    assert "虚构甲店" not in result.model_dump_json()
    assert "虚构甲店" not in str(client._complete.await_args_list[2])
    assert bool(result.itinerary)==second_valid
    if second_valid:
        assert result.itinerary[0].morning=="走湖边"
    else:
        assert result.advice_only
