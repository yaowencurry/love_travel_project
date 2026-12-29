"""纯文字分享稿只带行程安排，避免把用户的预算和预订一起发出。"""
import base64
import re

from tests.test_offline_itinerary import trip
from travel_agent.itinerary_export import render_itinerary


def test_share_text_matches_saved_activities_without_private_details():
    session = trip()
    day = session.snapshots[-1].itinerary[0]
    session.slot_places["1/afternoon"] = {"name":"桥边集合点","lon":120,"lat":30}
    session.slot_departures["1/afternoon"] = "16:30"
    day.afternoon = "改去河边散步"
    session.cost_overrides["hotel"] = 1234.56
    html = render_itinerary(session)
    link = re.search(r'href="data:text/plain;charset=utf-8;base64,([^"]+)"', html)
    assert link
    content = base64.b64decode(link[1]).decode()
    assert "下午 · 改去河边散步" in content and "第 1 天" in content
    afternoon = content.split("下午 · ", 1)[1].split("晚上 · ", 1)[0]
    assert "活动地点 · 桥边集合点" in afternoon and "离开活动时间 · 16:30" in afternoon
    assert "1234.56" not in content
