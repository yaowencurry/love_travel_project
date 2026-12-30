"""区分选址范围、用户选定的地点和委托选址。候选地不进入已确认需求。"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from .turn_intent import TurnIntent

# 只识别作为独立地点字段的范围词。不能扫描整段话，否则“去故宫，住在周边”也会被拦截。
_AREA = re.compile(r"(?:周边(?:游|城市|地区)?|附近|周围|近郊|周遭|一带|周边短途|周末游|周边自驾游)$")
_UNKNOWN = {"待定", "未定", "不限", "都可以", "随便", "目的地", "待选择", "未确定", "目的地待定", "目的地未定", "周边游"}


def is_area(place: str | None) -> bool:
    """旧版归档和漏标范围的模型输出也不能将搜索范围当成已选目的地。"""
    return bool(place and (place.strip() in _UNKNOWN or _AREA.search(place.strip())))


class DestinationIntent(BaseModel):
    """原文授权只对当前选择生效。范围用于检索，不是行程地点或天气查询城市。"""
    kind: Literal["explore", "selected", "delegate"]
    region: str = Field(default="", max_length=40)
    evidence: str = Field(default="", max_length=200)
    # 仅保存已经展示的地名，供用户按序号选择、继续比较和要求换一批时参考。
    offered: list[str] = Field(default_factory=list, max_length=4)
    refresh: bool = False


def resolve_destination(intent: TurnIntent, prior: TurnIntent | None, text: str) -> None:
    """解析本轮选择。只继承上轮公开的候选，不能用模型新生成的候选证明用户已经选择。"""
    facts = intent.facts
    old = prior.destination_choice if prior and not intent.reset else None
    pending = old if old and old.kind == "explore" else None
    choice = intent.destination_choice
    if choice:
        choice.offered = []
    if intent.mode != "plan" or intent.lookup_only:
        # 比较/咨询不自动触发规划，保留上一轮的候选以便下一次按序号回答。
        intent.destination_choice = pending
        if pending:
            facts.destination = None
        return
    if facts.route and len(set(facts.route)) > 1 and not any(is_area(city) for city in facts.route):
        intent.destination_choice = None
        return
    if pending and choice is None:
        # 遗漏动作字段时仍保留上一题。直接输入的新地名可以生效，预算等无关修改不会默认选中首项。
        choice = DestinationIntent(kind="selected" if facts.destination and facts.destination in text else "explore")
    # 模型有时省略分类，只给出了出发地和天数，或将范围收缩成一个未提过的城市。
    # 已知的上轮地点、已定路线和单项问答继续走原流程，不能把“去某景点，住附近”覆盖掉。
    if not choice and not is_area(facts.destination):
        first = not prior or intent.reset
        missing = not facts.destination and intent.sightseeing and not intent.ask_first
        around = first and facts.origin and any(facts.origin + word in text for word in ("周边", "附近", "近郊"))
        inferred = around and (facts.destination == facts.origin or (facts.destination or "") not in text)
        if not (missing or inferred):
            return
        choice = DestinationIntent(kind="explore", region=f"{facts.origin}周边" if facts.origin else "")
    if not choice:
        choice = DestinationIntent(kind="explore", region=facts.destination or "")
    if pending:
        choice.offered = pending.offered.copy()
        choice.region = choice.region or pending.region
        # 部分模型仅回填新地名，或省略此前的自驾、同行人和节奏。显式修改仍以本轮为准。
        if "preferences" not in facts.model_fields_set:
            facts.preferences = prior.facts.preferences.copy()
        if "profile" not in facts.model_fields_set:
            facts.profile = prior.facts.profile
    if choice.kind == "delegate" and not (choice.evidence.strip() and choice.evidence in text):
        choice.kind = "explore"
    if choice.kind == "delegate" and not facts.destination and pending and pending.offered:
        facts.destination = pending.offered[0]
    if choice.kind == "selected" and pending and not (
        (facts.destination and facts.destination in text) or
        (choice.evidence.strip() and choice.evidence in text and facts.destination in pending.offered)
    ):
        choice.kind = "explore"
    if choice.kind == "selected" and pending and pending.offered:
        # 明确用序号作答时，按用户看到的顺序核对，不能选择模型重排后的同序号候选。
        match = re.fullmatch(r"(?:选|就选)?第?([1-4一二三四])(?:个|项)?[。！!]?", text.strip())
        if match:
            index = "1234一二三四".index(match[1]) % 4
            if index < len(pending.offered):
                facts.destination = pending.offered[index]
                facts.city = None
            else:
                choice.kind = "explore"
    if is_area(facts.destination) or not facts.destination:
        choice.kind = "explore"
    if choice.kind == "explore":
        choice.region = choice.region or (facts.destination if is_area(facts.destination) else "") or (
            f"{facts.origin}周边" if facts.origin else "")
        facts.destination = facts.city = None
        facts.route = []
        # 尚未选址时不查具体商家、天气和票价。授权状态保留到后续选择轮。
        intent.pricing.action = "none"
        intent.dining_city = intent.forecast_city = None
        if choice.region in _UNKNOWN:
            choice.region = ""
    else:
        choice.offered = []
        if intent.sightseeing is None:
            intent.sightseeing = True
    intent.destination_choice = choice


INSTRUCTION = """
日程包含游玩时 intent.sightseeing=true，纯接送、纯休息、只要时间框架为 false。
选址规则：区分旅行范围和已选目的地。只有范围（某地周边、车程圈、未决定去哪、选几个城市、换一批）且希望规划或推荐时，
mode=plan，intent.destination_choice={"kind":"explore","region":"可检索的地理范围"}，省略 facts.destination、city、route。
地域或主题偏好可放 preferences。只在要求换一批时加 refresh=true。范围只写公开地名，不含地址、预算或同行人。选址优先查网页攻略，允许且有必要时补查笔记。不要代选或把出发城市写成目的地。
用户明确授权你决定去哪才用 kind=delegate，evidence 逐字引用授权，facts.destination 填你选的具体地方。
在上一轮 offered 中选一项、按序号回答、采纳推荐或另指定地方时，kind=selected，evidence 逐字引用本轮选择，facts.destination 写具体地名，继续 plan。
规划中途或交付后改去别处，以最后一次明确选择为准。即使上一轮已选定，也用 selected 和本轮原话，
更新 facts.destination，重新核对所属城市、逐日路线、天气和餐饮目标，移除旧地点的景点、住宿和报价。
同一行程换址不设 reset。保留未修改的日期、人数、交通、节奏和预算。请区分明确换址、途经加站与假设比较。
只改预算、日期、条件或追问优缺点不算选择。仅比较、不排程用 advice。已明确城市、景点、跨城路线时正常规划，不要求再选。
不因只有城市没有景点就视为未选址。选定后保留同行、出发地、日期、交通和偏好，允许联网时查询当地攻略。
"""
