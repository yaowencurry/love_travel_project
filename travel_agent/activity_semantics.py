"""把行程正文中的活动与路过、备选和取消区分开。仅校验本次方案，不改动用户的原始要求。"""
from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import BaseModel, Field, WithJsonSchema

from .turn_intent import Period, Place

ActivityKind = Literal["visit", "transit", "cancelled", "alternative"]


class ActivityMark(BaseModel):
    """规划器为受约束的地点标注实际活动。引文必须在对应日、时段逐字出现。"""
    day: int = Field(ge=1, le=30)
    period: Period
    # 网关不接受本地 Place 的 Unicode 字母正则。对外只声明类型与长度，本地仍按 Place 严格验证。
    place: Annotated[Place, WithJsonSchema({"type": "string", "minLength": 1, "maxLength": 32})]
    kind: ActivityKind
    quote: str = Field(min_length=1, max_length=500)


# 先按句子查找取消的回指，再按分句核对地点。旧记录没有结构标注，仍必须能复核。
_CANCEL = re.compile(r"(?:取消|跳过|不去|不再去|不安排|避开|不含|略过|不前往|不进|不参观|改掉|不游览|不再|不坐|不乘|无需|不用|不)"
                     r"(?:原定的?|了|游览|再去|再安排|乘坐|乘|去|安排|参观|前往|到|再|特意){0,4}$")
_STATION = re.compile(r"^(?:[东南西北]?(?:站|地铁站|火车站|高铁站)|不去|取消|不再安排|不参观)")
_PASS = re.compile(r"(?:经过|路过|途经|途径|经过了|远眺|路过了)(?:一下|了)?$")
_BACKUP = re.compile(r"(?:备选|备用|改备选|候补)(?:方案)?[：:为是去]*$")


def mentions(place: str, text: str) -> list[ActivityKind]:
    """每个提及独立判断，不把同句另一处的取消或站名套在全部地点上。"""
    result: list[ActivityKind] = []
    for sentence in re.split(r"[。；;！？\n]", text):
        clauses = re.split(r"[，,]", sentence)
        for index, clause in enumerate(clauses):
            for match in re.finditer(re.escape(place), clause):
                before, after = clause[:match.start()].strip(), clause[match.end():].strip()
                following = clauses[index + 1].strip() if index + 1 < len(clauses) else ""
                if (_CANCEL.search(before) or _STATION.match(after)
                        or re.match(r"^(?:现|现已|现在|本次|这次)?(?:已)?取消(?:了|该安排|该行程|此站)?$", following)):
                    result.append("cancelled")
                elif (_PASS.search(before) or re.match(r"^(?:附近)?(?:途经|路过|但不下车|不停留)", after)
                      or re.match(r"^(?:只路过|不进去|不停留|不下车)", following)):
                    result.append("transit")
                elif _BACKUP.search(before) or re.match(r"^(?:作为|仅作|为)?备选", after):
                    result.append("alternative")
                else:
                    result.append("visit")
    return result


def scheduled(place: str, text: str) -> bool:
    """兼容原有文本入口。备选和路过都不算落实必去要求。"""
    return "visit" in mentions(place, text)


def fulfills(place: str, text: str, marks: list[ActivityMark], *, forbidden: bool) -> bool:
    """模型标注只能收紧要求。不得靠标记为路过来隐藏正文中的禁去安排。"""
    kinds = mentions(place, text)
    if forbidden:
        return "visit" in kinds or "alternative" in kinds
    relevant = [mark for mark in marks if mark.place == place]
    if not relevant:
        return "visit" in kinds
    return "visit" in kinds and any(
        m.kind == "visit" and m.quote in text and scheduled(place, m.quote) for m in relevant)


# 交通改排中的“高铁往返”是整段移动方式，不是一个必去景点。只识别独立方式或明确的往返表达，
# 保留“高铁站博物馆”等真实景点的原义，单程局部接驳不覆盖原来另一段的要求。
_RIDE = re.compile(r"(?:坐|搭乘|乘坐|乘|改乘)?(?P<before>往返|来回)?"
                   r"(?P<mode>高铁|动车|城际|飞机|火车|地铁|大巴|自驾)(?P<after>往返|来回)?")


def transport_mode(place: str) -> str | None:
    """跨轮判定前先从交通短语中剥离方向，不比较包含任意地名的长句。"""
    match = _RIDE.fullmatch(place)
    return match["mode"] if match else None


def round_trip_mode(place: str) -> str | None:
    """只把显式要求双程的短语标为往返。"""
    match = _RIDE.fullmatch(place)
    return match["mode"] if match and (match["before"] or match["after"]) else None


def reaches(city: str, text: str) -> bool:
    """回到出发城市是一项交通要求，允许到达该市车站。不能用从该市出发或提及返程车票冒充返回。"""
    for clause in re.split(r"[，,。；;\n]", text):
        for match in re.finditer(re.escape(city), clause):
            before = clause[:match.start()]
            if re.search(r"(?:不|未|取消|无法|去程|从)[^，。]{0,5}$", before):
                continue
            if re.search(r"(?:回到?|返回|返抵|抵达|到达|返|抵|到|前往)(?:当天|当晚|原|至)?$", before):
                return True
    return False


def round_trip_scheduled(mode: str, slots: list[str], origin: str | None) -> bool:
    """按行程顺序找两次乘车。允许第二次乘车与到达城市分句，不允许跨活动借用方向。"""
    outbound = False
    for text in slots:
        clauses = re.split(r"[。；;，,\n]", text)
        for index, clause in enumerate(clauses):
            if not scheduled(mode, clause):
                continue
            # 购票和查车次是准备动作，不能据此认定已经安排交通。
            if re.search(r"不(?:再)?(?:坐|搭|乘坐?|使用|选用)?" + re.escape(mode), clause):
                continue
            ride = re.search(r"(?:乘坐?|坐|搭乘?|搭上)(?:一班)?" + re.escape(mode), clause)
            if not ride and re.search(r"购票|买票|退票|查票|车票|订票|核实|查询", clause):
                continue
            # 只有紧邻的纯到达说明可以补全方向。换乘其他交通、否定返程和提及车站都不能补全。
            following = clauses[index + 1].strip() if index + 1 < len(clauses) else ""
            arrives = origin and (reaches(origin, clause) or (
                ride and re.match(r"^(?:预计|当晚|晚上|晚间|约|[0-9:：点分 ])*(?:回到?|返回|返抵|抵达|到达|抵)", following)
                and reaches(origin, following)))
            if arrives or re.search(r"(?<!往)返[\u4e00-\u9fa5]|(?<!来)回[\u4e00-\u9fa5]", clause):
                if outbound:
                    return True
            elif ride or re.search(r"出发|前往|抵达|去程|自驾", clause):
                outbound = True
    return False
