"""离线保护改排首稿和精简协议。原话来自 v1，构造的活动不计入模型复测。"""
import json
from copy import deepcopy

import pytest

from scripts.baseline.report import CASES
from travel_agent.activity_semantics import round_trip_scheduled
from travel_agent.planning_input import intent_instructions, planning_input, planning_schema
from travel_agent.revision_facts import carry_route
from travel_agent.turn_intent import Access, Facts, TurnIntent, PRICE_INSTRUCTIONS

MESSAGES = {row["id"]: row["messages"] for row in CASES if row["id"] in {"M02", "M05", "M08"}}
OFFLINE = dict.fromkeys(Access.model_fields, False)


def change(key, origin, destination, places):
    """模拟已通过预算和用户原话校验的改排，保留旧消息以验证输入投影没有污染历史。"""
    intent = TurnIntent(mode="plan", access=OFFLINE, facts=Facts(origin=origin, destination=destination),
                        required_visits=places)
    intent.restrict(None, MESSAGES[key][-1])
    return {"requires_revision": True, "turn_intent": intent.model_dump(mode="json"),
            "resolved_request": {"origin": origin, "destination": destination},
            "latest_snapshot": {"summary": "旧日期和交通", "itinerary": [{"day": 1}]},
            "messages": [{"role": "user", "content": m} for m in MESSAGES[key]]}


def test_r01_first_draft_arrival():
    """M02 的晚间返程和游览要求必须在第一次请求出现，不等到第一次校验失败。"""
    payload = change("M02", "北京", "天津", [{"place": "意风区"}, {"place": "北京", "period": "evening", "day": 1}])
    original = deepcopy(payload)
    reduced = planning_input(payload)
    assert "第1天晚上写明返回北京" in reduced["revision_targets"]
    assert "意风区" in reduced["revision_targets"]
    assert reduced["latest_snapshot"] == {"itinerary": [{"day": 1}]}
    assert original == payload and reduced["messages"] == payload["messages"]


def test_r02_remove_old_transport():
    """M05 完整替换交通时旧偏好不能复活。单程接驳和非交通要求不能丢。"""
    old = TurnIntent(mode="plan", access=OFFLINE, facts=Facts(destination="乐山", days=2,
                     preferences=["自驾", "看大佛", "站内接驳"]), required_visits=[{"place": "自驾"}],
                     excluded_visits=[{"place": "自驾", "day": 2, "period": "evening"}])
    new = TurnIntent(mode="plan", access=OFFLINE, facts=Facts(destination="乐山", days=2),
                     required_visits=[{"place": "乘高铁往返"}])
    carry_route(new, old)
    assert new.facts.preferences == ["看大佛", "站内接驳"]
    assert [v.place for v in new.required_visits] == ["乘高铁往返"]
    assert new.excluded_visits == old.excluded_visits
    target = planning_input(change("M05", "成都", "乐山", [{"place": "高铁往返"}]))["revision_targets"]
    assert "高铁出发" in target and "高铁返回成都" in target


@pytest.mark.parametrize("back,expected", [
    ("乘高铁，晚上抵达成都", True), ("坐高铁到达成都东站", True),
    ("改乘高铁，换汽车返回成都", False), ("去高铁站，返回成都", False),
    ("查高铁返程车票", False), ("不坐高铁返回成都", False)])
def test_r03_separate_ride_from_station(back, expected):
    """M05 两段都需有乘车证据，避免合法分句反复纠错，也防止单纯提到站名通过。"""
    assert round_trip_scheduled("高铁", ["从成都乘高铁去乐山", back], "成都") is expected


def test_r04_keep_expense_and_sources():
    """M08 精简掉无证据的输出字段，必须保留费用口径，以及出行日期、权限和原话。"""
    payload = change("M08", "深圳", "广州", [{"place": "早茶"}])
    payload["expenses"] = [{"category": "transport", "purpose": "reference", "amount": 1800, "scope": "total"}]
    payload["temporal_context"] = {"date_range": {"start": "2027-05-15", "end": "2027-05-16"}}
    reduced = planning_input(payload)
    for field in ("expenses", "temporal_context", "messages"):
        assert reduced[field] == payload[field]
    assert reduced["turn_intent"]["access"] == OFFLINE
    plain = planning_schema(payload)
    assert "photo_spots" not in plain["properties"]
    assert "citations" not in plain["$defs"]["DayPlan"]["properties"]
    full = planning_schema({**payload, "note_sources": [{"note_id": "existing"}]})
    assert "citations" in full["$defs"]["DayPlan"]["properties"]
    assert len(json.dumps(plain)) < len(json.dumps(full))


def test_r05_compact_instructions_scoped_to_offline():
    """只对明确继续离线的普通改排精简价格协议，涉及改口查价或纠错必须恢复完整说明。"""
    for messages in MESSAGES.values():
        data = {"previous_intent": {"access": OFFLINE}, "users": [{"text": messages[-1]}]}
        assert PRICE_INSTRUCTIONS not in intent_instructions(json.dumps(data))
        assert PRICE_INSTRUCTIONS in intent_instructions(json.dumps({**data, "correction": True}))
        data["users"] = [{"text": "改为联网查酒店价格"}]
        assert PRICE_INSTRUCTIONS in intent_instructions(json.dumps(data))
