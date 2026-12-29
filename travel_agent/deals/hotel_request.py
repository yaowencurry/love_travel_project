"""把当轮查酒店的授权与已确认的行程事实合并，独立于生成回复的模型。"""
from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from ..turn_intent import TurnIntent
from .adapters import LANDMARKS, landmark
from .client import SearchError
from .models import Search

# 老归档只有总人数。迁移时仅提供用户明确说过的同行片段，不复用助手建议或旧授权。
_PARTY = re.compile(r"[0-9零一二两三四五六七八九十]+\s*(?:大[0-9一二两三四五六七八九十]+小|(?:名|个|位)?(?:成人|大人|儿童|小孩|孩子|小朋友)|岁)")
_NUMERALS = str.maketrans("零一二两三四五六七八九", "01223456789")
_GROUP = re.compile(r"([1-8])大([1-3])小")
_AGE = re.compile(r"(?<!\d)(\d{1,2})岁")


def legacy_party(previous: TurnIntent | None, messages: list[str]) -> list[str]:
    """仅在首次读取旧版亲子档案时恢复人数线索；新版即使人数未知也不翻找过去的旅行。"""
    if (not previous or previous.facts.profile != "family_with_kids"
            or previous.facts.party_checked or previous.facts.child_ages):
        return []
    return [parts for text in messages if not re.search("如果|假设|不是|不带|不去|举例|改成|换成", text)
            and (parts := "、".join(_PARTY.findall(text)))][-4:]


def retain_party(intent: TurnIntent, previous: TurnIntent | None, legacy: list[str], text: str) -> None:
    """当前轮未变更同行人时，补回已确认年龄。旧档须人数、年龄和总人数三者吻合。"""
    f = intent.facts
    f.party_checked = True
    if (not previous or intent.reset or not f.travelers or f.travelers != previous.facts.travelers
            or f.profile != "family_with_kids" or previous.facts.profile != f.profile
            or _PARTY.search(text) or re.search("不带|不去|换人|另开|分房|单独住", text)):
        return
    # 不用零散数字拼出一个家庭。跨次表述互相矛盾时，不能靠先后顺序擅自选择。
    old = previous.facts
    ages = old.child_ages
    adults = old.adults
    if not ages and legacy:
        normalized = "、".join(legacy).translate(_NUMERALS)
        groups = set(_GROUP.findall(normalized))
        if len(groups) != 1 or "十" in normalized:
            return
        a, children = map(int, groups.pop())
        candidates = {tuple(sorted(map(int, _AGE.findall(item.translate(_NUMERALS)))))
                      for item in legacy if "岁" in item}
        if len(candidates) != 1:
            return
        ages = list(candidates.pop())
        if len(ages) != children or max(ages) > 17:
            return
        adults = a
    if not ages:
        return
    adults = adults or f.travelers - len(ages)
    if adults > 0 and adults + len(ages) == f.travelers:
        f.adults, f.child_ages = adults, list(ages)


def wants_hotel(intent: TurnIntent | None, text: str) -> bool:
    """仅本轮用户授权可以触发供应商查询；后台自动推进、历史报价和纯交通比较不触发。"""
    if not intent or not text or intent.ask_first or intent.access_comparison:
        return False
    p = intent.pricing
    return bool(intent.access.prices and p.action == "search" and p.kinds == ["hotel"]
                and p.evidence.strip() and p.evidence in text)


def stay_summary(query: Search) -> str:
    """进度与失败说明复用同一组已校验条件，方便用户只纠正有问题的字段。"""
    children = "、".join(f"{age} 岁" for age in query.ages)
    guests = f"{query.adults} 位成人" + (f"和 {len(query.ages)} 位儿童（{children}）" if children else "")
    return f"{query.destination}，{query.start} 入住、{query.end} 退房，{guests}，1 间房"


def _destination(intent: TurnIntent, text: str) -> str:
    """本轮明确指定的新地点优先；单一行程保留地标精度，不回退到所属城市中心。"""
    f, p = intent.facts, intent.pricing
    compact = "".join(text.split()).casefold()
    anchors = [name for name in LANDMARKS if name.casefold() in compact]
    if len(anchors) == 1:
        return anchors[0]
    if p.destination and "".join(p.destination.split()).casefold() in compact:
        return p.destination
    if len(set(f.route)) > 1:
        raise SearchError("这趟行程有多个目的地，想查哪一站的住宿？")
    if not f.destination:
        raise SearchError("想查哪个城市或地标附近的酒店？")
    return landmark(f.destination) or f.destination


def hotel_search(intent: TurnIntent, text: str) -> Search:
    """先校验授权、入住区间和房数，只有确定的人数和年龄才允许发送。"""
    if not wants_hotel(intent, text):
        raise SearchError("未获本轮酒店查价授权，没有发送查询。")
    f, p = intent.facts, intent.pricing
    destination = _destination(intent, text)
    if p.rooms != 1:
        raise SearchError("目前一次只能查一间房。想先按哪几位入住来查？")
    # 可单独指定住宿区间。只改入住日时不自动拼接旧退房日。
    start = p.start or (None if f.flexible else f.start)
    end = p.end or (f.end if not f.flexible and start == f.start else None)
    if not start or start < datetime.now(ZoneInfo("Asia/Shanghai")).date():
        raise SearchError("计划哪一天入住？")
    if not end or end <= start:
        raise SearchError("计划哪一天退房？")
    ages = f.child_ages
    adults = p.adults or f.adults
    if f.profile == "family_with_kids" and not ages:
        raise SearchError("一起入住的孩子分别几岁？需要按入住时的年龄核对房价。")
    if not adults and ages and f.travelers:
        adults = f.travelers - len(ages)
    if not adults or adults < 1:
        raise SearchError("有几位成人入住？")
    if f.travelers and adults + len(ages) != f.travelers:
        raise SearchError("入住人数和同行人数不一致，请确认这间房住几位成人、孩子各几岁。")
    if not p.supported and not ages and not f.adults:
        raise SearchError("请确认是一间房、仅成人入住吗？")
    try:
        return Search(destination=destination, start=start, end=end, adults=adults, ages=ages,
                      radius_km=intent.max_distance_km)
    except ValidationError:
        raise SearchError("一次可查一间房、1 至 30 晚，最多 8 位成人和 3 位儿童。请调整入住条件。") from None
