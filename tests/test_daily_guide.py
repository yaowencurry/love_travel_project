"""验证逐晚建议通过模型、归档、交付和离线行程单，旧档无需迁移。"""
from travel_agent.agent_models import AgentSession, ModelDecision
from travel_agent.decision_policy import DecisionPolicy
from travel_agent.delivery import build_delivery
from travel_agent.itinerary_export import render_itinerary
from travel_agent.models import DayPlan, OvernightStay, QuoteOption, TripRequest
from travel_agent.plan_view import snapshot_from_decision


def test_overnight_matches_quote_and_survives_delivery():
    days = [DayPlan(day=i,title=f"第{i}天",morning="逛园林",afternoon="散步",evening="休息")
            for i in (1,2,3)]
    days[0].overnight = OvernightStay(area="杭州湖滨", reason="方便游湖", hotel_quote_id="hotel1")
    days[1].overnight = OvernightStay(area="苏州<平江路>", hotel_quote_id="missing")
    decision = ModelDecision(stage="plan_draft",message="游园",summary="跨城",itinerary=days)
    hotel = QuoteOption(id="hotel1",kind="hotel",name="酒店甲",provider="test",price_cny=700)
    DecisionPolicy().attach_payload_context(decision, {"quotes":{"hotel_options":[hotel.model_dump()]}})
    # 没有本轮报价依据时不发布模型自行提供的住宿区域。
    assert days[1].overnight is None
    snapshot = snapshot_from_decision(decision,None,[],[hotel],[])
    request = TripRequest(origin="上海",destination="杭州、苏州",days=3)
    final,result = build_delivery(snapshot,request,[],[])
    restored = AgentSession.model_validate_json(AgentSession(snapshots=[final], result=result).model_dump_json())
    assert restored.result.itinerary.days[0].overnight.area == "杭州湖滨"
    assert restored.snapshots[-1].itinerary[2].overnight is None
    html = render_itinerary(restored)
    assert "杭州湖滨 · 酒店甲 · 方便游湖" in html and "平江路" not in html
    assert html.count("住宿建议 · ") == 1 and not result.bookings
