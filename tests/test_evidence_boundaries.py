"""验证交通咨询与商户推荐的界线，模拟同一供应商的候选与详情，不外发请求。"""
from unittest.mock import AsyncMock

import pytest

from travel_agent.agent_models import AgentSession, ModelDecision
from travel_agent.deals import adapters, client, routeanyday
from travel_agent.deals.models import Search
from travel_agent.deals.planning import brief
from travel_agent.dianping import DiningQuery, DiningResult, Restaurant
from travel_agent.dining_policy import dining_event
from travel_agent.llm import LLMConfig, OpenAIChatClient
from travel_agent.recommendation_policy import Citation, Sources, reviewed
from travel_agent.harness.review import Review, examine
from travel_agent.budget_intent import BudgetState
from travel_agent.turn_intent import TurnIntent, Facts, Access


def query(place="上海虹桥站附近"):
    return Search(destination=place, start="2030-01-01", end="2030-01-03", adults=3)


def test_station_is_not_city_or_airport():
    """保留用户搜索中心，未知站点不能用市中心顶替。"""
    point = adapters.arguments(query())["destination"]
    assert point["cityName"]=="上海" and point != adapters.arguments(query("上海"))["destination"]
    with pytest.raises(client.SearchError):
        adapters.arguments(query("上海虹桥机场"))


async def test_source_unavailable_does_not_fall_back(monkeypatch):
    monkeypatch.setattr(client,"call",AsyncMock(side_effect=client.ToolNotListed()))
    alternate = AsyncMock()
    monkeypatch.setattr(client,"alternate",alternate)
    with pytest.raises(client.ToolNotListed,match="未开放"):
        await client.Provider().search(query(),trip_only=True)
    alternate.assert_not_awaited()


@pytest.mark.parametrize("other_id,expected", [("id1",True), ("id2",False)])
async def test_match_same_hotel_and_require_each_field(monkeypatch,other_id,expected):
    """别家或缺字段的详情不能满足本店硬条件。同一间的设施才可进入模型上下文。"""
    stamp = "2030-01-01T02:30:00Z"
    stay = dict(name="合成酒店", offer_id="id1", observed_at=stamp, guests={"adults":3},
                lat=31.19,lng=121.31, check_in="2030-01-01", check_out="2030-01-03", nights=2,
                price={"currency":"CNY","amount":532}, price_scope="entire_stay",
                detail_available=True,amenities=["电梯"])
    payload = dict(currency="CNY", freshness={"cached":True,"observed_at":stamp},results=[stay])
    detail = dict(offer_id=other_id,vertical="hotel",summary={**stay,"tags":["三张单人床","最多3位成人"]})
    monkeypatch.setattr(routeanyday,"tools_call", AsyncMock(side_effect=[
        {"structuredContent":payload},{"structuredContent":detail}]))
    results = await routeanyday.single(query())
    sources = Sources(prices=brief(results),hotel_required=["beds","occupancy","elevator"])
    ref = Citation(kind="住宿",name="合成酒店",facts={"beds":"三张单人床","occupancy":"最多3位成人","elevator":"电梯"})
    assert sources.supports(ref) is expected
    assert not sources.supports(Citation(kind="住宿",name="合成酒店"))
    assert results.offers[0].total==53200
    # 同一路径发生服务端错价纠正时也要保留可核实标签，不能暗示房型已经满足。
    intent = TurnIntent(mode="advice",facts=Facts(),access=Access(**{
        k:k=="prices" for k in Access.model_fields}), hotel_required=["beds","occupancy","elevator"])
    session = AgentSession(budget_state=BudgetState(through="m1",intent=intent))
    original = ModelDecision(stage="requirements_review",message="错误报价",summary="核对")
    summary = Review(session, original, results).verified_summary()
    assert "电梯" in summary and "暂不作推荐" in summary and ("三张单人床" in summary)==expected


def test_dining_requires_same_branch():
    """一家有椅子、另一家有营业时间，不能拼成满足要求的候选。"""
    a = Restaurant(name="合成甲",url="https://www.dianping.com/shop/a",highChair=True)
    b = Restaurant(name="合成乙",url="https://www.dianping.com/shop/b",openingHours="10:00-21:00")
    sources = Sources(dining=DiningResult(state="found",shops=[a,b],query=DiningQuery(city="上海",keyword="美食")),
                      dining_required=["openingHours","highChair"])
    ref = Citation(kind="餐饮",name=b.name,facts={"openingHours":b.openingHours})
    assert not sources.supports(ref)
    b.highChair = True
    assert sources.supports(ref)
    sources.dining_required = ["allergenInfo","veganInfo"]
    assert not sources.supports(ref)


async def test_disconnected_is_distinct_from_empty():
    msg = "上海用点评找餐厅"
    event = await dining_event(None,AgentSession(),[msg],msg,[],"上海")
    assert event.data["dianping"]["state"]=="disconnected"


async def test_access_comparison_recovers_without_hotels():
    """只比较用户给的交通选项。原建议被拒后，重答不能发布原推荐或请求查价。"""
    ai = OpenAIChatClient(LLMConfig(api_key="offline"))
    decision = ModelDecision(stage="requirements_review",message="推荐甲酒店",summary="酒店")
    repaired = decision.model_copy(update={"message":"鼓浪屿有轮渡，中山路少搬行李。","summary":"换乘"})
    ai._complete = AsyncMock(side_effect=[decision.model_dump_json(),'{"verdict":"证据不足","mentions":[]}',
                                          repaired.model_dump_json(),'{"verdict":"无推荐","mentions":[]}'])
    output = await ai.decide(stage=decision.stage,payload={
        "user_message":"鼓浪屿和中山路只比交通",
        "turn_intent":{"mode":"advice","access_comparison":["鼓浪屿","中山路"]}})
    assert output.message==repaired.message and output.advice_only and not output.deal_query
    # 交通限定要在初次生成前生效，避免原始回答算作没有推荐而跳过后续纠偏。
    assert "不建议住哪" in ai._complete.await_args_list[0].args[0]["messages"][1]["content"]
    assert ai._complete.await_count==4 and "甲酒店" not in str(ai._complete.await_args_list[2])


def test_unmentioned_comparison_location_cannot_authorize_retry():
    """比较列表里混入模型新增的地址时，去掉无证据选项后不足两处就不启用比较修复。"""
    intent = TurnIntent(mode="advice", facts=Facts(), access=Access(**{
        k:False for k in Access.model_fields}), access_comparison=["甲地","乙地"])
    intent.restrict(None, "请问甲地怎么走")
    assert not intent.access_comparison


def test_refusal_marker_is_server_only():
    """模型不能自行标记核验结果；本地拒绝即使更换面向用户的文案仍会记录原因。"""
    proposal = ModelDecision.model_validate({"stage":"requirements_review","message":"商户",
                                             "summary":"原始推荐","_evidence_refused":True})
    assert not proposal._evidence_refused
    safe = reviewed(proposal, Sources(), None)
    assert "_evidence_refused" not in safe.model_dump()
    assert any(c.key=="merchant_evidence_refused" for c in examine(AgentSession(),safe,None).checks)
