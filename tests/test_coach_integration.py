"""覆盖真实规划上下文、受控票源、自然反馈和隐私边界。使用合成消息和 HTTP 测试传输。"""

import asyncio
from datetime import timedelta

import httpx
import pytest

from travel_agent.coach.availability import blocked, now, rank, record, status
from travel_agent.coach.context import current_hints, with_hints
from travel_agent.coach.memory import learn, put, recall
from travel_agent.coach.models import (
    Command,
    Hint,
    Interpretation,
    Option,
    Profile,
    Suggestion,
    Trip,
)
from travel_agent.coach.provider import refresh_inventory
from travel_agent.coach.recommend import register, respond, streak
from travel_agent.coach.turn import hints, interpret, process


def test_consent_and_priority():
    """主动授权后只存长期候选，确认后召回，临时覆盖不改原值。"""
    c = Command(
        profile=Profile(name="甲"), value="我喜欢历史街区，这次去海边，我喜欢泡温泉"
    )
    assert learn(c) == []
    c.profile.learn = True
    c.profile.hidden = ["温泉"]
    assert len(learn(c)) == 1
    assert not recall(c)
    c.profile.entries[0].confirmed = True
    put(c, "预算", "人均200元")
    c.value = "本次预算500元"
    assert hints(c).preferences == ["候选1：我喜欢历史街区"]
    c.trip.ignore = True
    assert not hints(c).preferences and not learn(c)
    assert c.profile.entries[-1].text == "人均200元"
    with pytest.raises(ValueError):
        put(c, "联系", "手机号13800000000")


async def test_request_local_hints():
    """同一时间创建的不同规划任务只继承各自的提示，即使请求已返回。"""

    async def read():
        await asyncio.sleep(0)
        return current_hints.get().preferences

    tasks = []
    for label in ["历史", "徒步"]:
        with with_hints(Hint(preferences=[label])):
            tasks.append(asyncio.create_task(read()))
    assert current_hints.get() is None
    assert await asyncio.gather(*tasks) == [["历史"], ["徒步"]]


async def test_three_distinct_refusals():
    """第三次明确拒绝后更换筛选依据；重放、咨询和其他任务不能改变该计数。"""
    c = Command()
    for label, text in zip(
        ["甲馆", "乙馆", "丙馆"],
        [
            "不要，太远了。换一个。",
            "这个也太远，不想去，换一个。",
            "这个也不要，还是太远。现在你会怎么调整？",
        ],
    ):
        c.reply = "推荐" + label
        c.suggestions = [Suggestion(name=label)]
        c.value = text
        vote = Interpretation(target=label, verdict="拒绝", reason="太远")
        first = process(c, vote)
        assert process(c, vote).hints == first.hints
    assert len(streak(c.trip)) == 3 and "就近" in first.hints.feedback[-1]
    other = register(c.trip, "酒店", [], "住宿")
    respond(c.trip, other, "接受")
    c.trip.task = "景点"
    assert len(streak(c.trip)) == 3
    next_item = register(c.trip, "丁馆", [])
    respond(c.trip, next_item, "咨询")
    assert len(streak(c.trip)) == 3
    respond(c.trip, next_item, "接受")
    assert not streak(c.trip)


def test_filtered_substitution():
    """未知价格不能按免费排序，已拒绝建议与售罄地点不能回流。"""
    c = Command(
        trip=Trip(
            max_cost=100,
            group=2,
            options=[
                Option(name="甲", cost=0),
                Option(name="乙", cost=40),
                Option(name="丙"),
                Option(name="丁", cost=50),
            ],
        )
    )
    respond(c.trip, register(c.trip, "乙", []), "拒绝")
    c.value = "甲已售罄"
    assert process(c, Interpretation(sold_out="甲",sold_evidence=c.value)).hints.alternatives == ["丁"]
    c.trip.max_cost = 99
    assert not rank(c)


@pytest.mark.parametrize(
    "state,number,expected",
    [
        ("有票", 0, "售罄"),
        ("有票", 2, "不足"),
        ("未开售", 0, "未开售"),
        ("失败", 0, "失败"),
    ],
)
async def test_provider(monkeypatch, state, number, expected):
    """测试传输不连接景区。精确匹配日期、人数和票种，不能混淆失败与售罄。"""
    monkeypatch.setenv("TRAVEL_TICKET_ENDPOINT", "https://inventory.example/check")
    t = Trip(date_key="2030-01-01", group=3)
    record(t, "甲馆", "未知", slot="上午", source="授权渠道")

    async def serve(req):
        assert req.url.params["group"] == "3"
        return httpx.Response(
            200,
            json={
                "place": "甲馆",
                "day": t.date_key,
                "slot": "上午",
                "state": state,
                "left": number,
            },
        )

    await refresh_inventory(t, transport=httpx.MockTransport(serve))
    assert status(t, t.tickets[0]) == expected
    assert not blocked(t)


async def test_provider_timeout(monkeypatch):
    monkeypatch.setenv("TRAVEL_TICKET_ENDPOINT", "https://inventory.example/check")
    t = Trip(date_key="2030-01-01")
    record(t, "甲馆", "有票", source="授权渠道")

    async def fail(req):
        raise httpx.ConnectTimeout("offline")

    await refresh_inventory(t, transport=httpx.MockTransport(fail))
    assert status(t, t.tickets[0]) == "失败"
    row = record(t, "乙馆", "售罄")
    row.checked = (now() - timedelta(hours=3)).isoformat()
    assert not blocked(t)


@pytest.mark.parametrize(
    "answer, expected",
    [
        ("只推荐一处：恭王府。顺路可看烟袋斜街。", "恭王府"),
        ("从烟袋斜街出发，核心是恭王府。", "恭王府"),
        ("可以选烟袋斜街，也可以选恭王府。", ""),
    ],
)
def test_primary_excludes_nearby_stops(answer, expected):
    """附带两个经过点的单条路线只计一次；并列而无主次的选项需消歧。"""
    from travel_agent.coach.turn import target_for_reply

    c = Command(
        reply=answer,
        value="这个也不要，太远。",
        suggestions=[Suggestion(name="烟袋斜街"), Suggestion(name="恭王府")],
    )
    assert target_for_reply(c) == expected
    c.suggestions[0].primary = True
    assert target_for_reply(c) == "烟袋斜街"


def test_uncertain_availability_is_not_sold_out():
    """即便上游误分类，条件和未确定的票况也不得进入售罄名单。"""
    for text in [
        "如果故宫售罄怎么办？",
        "故宫售罄吗？",
        "听说故宫售罄了",
        "故宫上午场售罄",
    ]:
        c = Command(value=text)
        assert not process(c, Interpretation(sold_out="故宫")).hints.avoid


@pytest.mark.parametrize(
    "text",
    [
        "故宫门票已售罄。保留下午的北海，只改上午，给我一个具体的备选。",
        "故宫门票已售罄，想去附近的公园",
        "我查到故宫的门票已经售罄！",
    ],
)
async def test_sold_out_followed_by_route_request(text):
    """多分句包含新要求时，仍要登记首句的明确售罄事实，模型给出具备原文证据的分类。"""
    c = Command(value=text, reply="推荐恭王府", suggestions=[Suggestion(name="恭王府")])
    res = process(c, Interpretation(sold_out="故宫", sold_evidence=text))
    assert res.hints.avoid == ["故宫"]
    assert res.trip.tickets[0].state == "售罄"
    assert not streak(res.trip)
