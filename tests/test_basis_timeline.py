"""串联排程不丢站、不把交通时间附加到末站，越界输入不参与推断。"""

from travel_agent.briefing.core import normalize
from travel_agent.briefing.timeline import parse_route


def test_schedule():
    plan = parse_route(normalize(["路线：23:40 茶楼20分钟→夜市50分钟，每段15分钟"]))
    assert plan and plan.end == 1505 and len(plan.schedule()) == 2
    assert "后1天 01:05" in plan.explain()
    assert not parse_route(normalize(["路线：09:00 茶楼20分钟→夜市50分钟，各段交通20、25分钟"]))
