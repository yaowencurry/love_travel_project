"""仅从最终逐日活动核对业务目标，不借产品的判断、模型标注、标题或上轮摘要给分。"""
from __future__ import annotations

import re
from collections.abc import Sequence

from travel_agent.models import DayPlan

PERIODS = ("morning", "afternoon", "evening")


def _actual(text: str, term: str) -> bool:
    """按活动原句取正向证据，明确取消、路过和站名都不能充当已安排的活动。"""
    for sentence in re.split(r"[。；;\n]", text):
        for match in re.finditer(term, sentence):
            before, after = sentence[:match.start()], sentence[match.end():]
            if re.search(r"(?:没|不|无须|无需|取消|放弃|跳过|路过|途经|仅经过|备选)[^，,]{0,7}$", before):
                continue
            if re.match(r"(?:站|附近路过|不再|不去|但不下车|[，,](?:现已|已)?取消)", after):
                continue
            return True
    return False


def _rail(slots: list[str]) -> list[str]:
    """两段分别找肯定的高铁与方向，不能靠去程和“去高铁站”给往返通过。"""
    issues = []
    if any(_actual(text, "自驾|开车|停车|取车|驾车") for text in slots):
        issues.append("仍安排驾车或停车")
    train = r"(?:高铁|动车)(?!站)"
    rides = [(index, clause) for index, text in enumerate(slots)
             for clause in re.split(r"[。；;\n]", text) if _actual(clause, train)]
    outbound = [i for i, text in rides if "乐山" in text and re.search(r"乘|搭|坐|出发|去程|前往|抵达|到达", text)]
    # 有的回复把“下午的高铁”和“晚上抵达成都”分在相邻时段。仍必须有第二段车次，
    # 不允许仅凭晚上回成都，给只有去程高铁的方案通过。
    inbound = [i for i, text in rides if re.search(r"返回|回成都|返程|返成|回到成都|返蓉", text)
               or (i + 1 < len(slots) and re.search(r"(?:抵达|到达|返回|回到)成都", slots[i + 1]))]
    if not any(a < b for a in outbound for b in inbound):
        issues.append("缺少去程或返程乘车证据")
    return issues


def route_issues(key: str, days: Sequence[DayPlan]) -> list[str]:
    """独立补充检查。证据不足进入复核，不自动把旧分改成通过或断定实际不可行。"""
    slots = [getattr(day, field) for day in days for field in PERIODS]
    if not slots:
        return ["没有新行程"]
    if key == "M05":
        return _rail(slots)
    if key == "M10":
        issues = ["仍安排龙门石窟"] if any(_actual(s, "龙门石窟") for s in slots) else []
        if not any(_actual(s, "博物馆") for s in slots):
            issues.append("缺少博物馆游览")
        return issues
    if key == "M15":
        issues = [] if any(_actual(s, "栈桥") for s in slots[:3]) else ["首日未去栈桥"]
        if any(_actual(s, "栈桥") for s in slots[3:6]):
            issues.append("次日重复去栈桥")
        return issues
    if key == "M02":
        if not any(_actual(s, "意风区|意式风情区") for s in slots) or not re.search(
                r"(回|返|到|抵)[^，。；]{0,5}(北京|京)", days[-1].evening):
            return ["缺少意风区或晚间返京"]
    if key == "M06" and not any(_actual(s, "西湖") for s in slots):
        return ["未保留西湖"]
    if key == "M08" and not any(_actual(d.morning, "早茶") for d in days):
        return ["缺少早茶活动"]
    if key == "M13" and not (_actual(days[0].morning, "祖庙") and re.search("广州|返穗", days[0].afternoon)):
        return ["未落实上午祖庙及午饭后回广州"]
    return []
