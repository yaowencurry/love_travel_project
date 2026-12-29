"""只检查行程所给的明确时刻及用户要求，不把模型估计当成真实车次、路况或开放时间。"""
from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from .review_questions import ReviewIssue

_CLOCK = r"(?:[01]?\d|2[0-3]):[0-5]\d"
Clock = Annotated[str, Field(pattern=rf"^{_CLOCK}$")]
_RANGE = re.compile(rf"(?<!\d)({_CLOCK})\s*[-–—~至到]\s*({_CLOCK})(?!\d)")


class Connection(BaseModel):
    """前一项结束到下一硬节点之间的计划。没有可靠车程时只提示复核，不以零分钟代替。"""
    day: int = Field(ge=1, le=30)
    finish: Clock
    deadline: Clock
    next_day: bool = False
    transfer_minutes: int | None = Field(default=None, ge=0, le=1440, strict=True)
    buffer_minutes: int = Field(default=0, ge=0, le=1440, strict=True)
    kind: Literal["departure", "arrival", "last_entry", "closing"]


def minutes(clock: str) -> int:
    """跨午夜必须由明确的次日信息指示，不能把迟到自动顺延一天。"""
    hour, minute = clock.split(":")
    return int(hour) * 60 + int(minute)


def _visible(clock: str, text: str) -> bool:
    return any(minutes(m[0]) == minutes(clock) for m in re.finditer(rf"(?<!\d){_CLOCK}(?!\d)", text))


def _issue(day: int, reason: str) -> ReviewIssue:
    """将具体日期和缺口交回已有纠错循环，失败仍走原有暂停卡，不增设重试轮数。"""
    return ReviewIssue(f"第{day}天{reason}。提前结束或删减可选活动，保留固定节点；无依据时明确待核实。",
                       f"第{day}天{reason}", "调整活动和转场时间")


def connection_issues(days: dict[int, tuple[str, str, str]], legs: list[Connection]) -> list[ReviewIssue]:
    """独立扫描可见时间段。额外结构化时刻未出现在当天正文时，不能作为放行依据。"""
    issues = []
    for day, slots in days.items():
        ranges = []
        for text in slots:
            for match in _RANGE.finditer(text):
                # 营业窗口、多个备选时间不是两个已经排定的活动。
                before = re.split(r"[。，；;\n]", text[:match.start()])[-1]
                if re.search(r"营业|开放|备选|场次|可选|预计|或|闭馆|入园时间", before):
                    continue
                start, end = map(minutes, match.groups())
                if end > start:
                    ranges.append((start, end))
        ordered = sorted(ranges)
        if any(start < previous[1] for previous, (start, _) in zip(ordered, ordered[1:])):
            issues.append(_issue(day, "已安排的活动时段重叠"))
    for leg in legs:
        text = " ".join(days.get(leg.day, ()))
        target = text if not leg.next_day else " ".join(days.get(leg.day + 1, ()))
        if not _visible(leg.finish, text) or not _visible(leg.deadline, target):
            issues.append(_issue(leg.day, "衔接时刻与逐日安排不一致"))
            continue
        window = minutes(leg.deadline) + 1440 * int(leg.next_day) - minutes(leg.finish)
        if window < leg.buffer_minutes or (leg.transfer_minutes is not None
                                          and window < leg.transfer_minutes + leg.buffer_minutes):
            issues.append(_issue(leg.day, "上个活动结束后没有足够时间赶到下一站"))
        elif leg.transfer_minutes is None and not re.search(r"核实|待查|倒推|确认|预留|提前|余量", text):
            issues.append(_issue(leg.day, "转场用时待核实，需说明如何留出余量"))
    return list(dict.fromkeys(issues))


class Deadline(BaseModel):
    """只接受用户自己给出的硬时间。模型把‘下午四点’转换为 16:00，服务端核对原句。"""
    day: int = Field(ge=1, le=30)
    at: Clock
    kind: Literal["departure", "arrival", "last_entry", "closing"]
    evidence: str = Field(min_length=1, max_length=160)

    def supported(self, source: str) -> bool:
        """金额、日期和模型估计不能充当时刻证据。没有明确上下午的十二小时制不自动猜测。"""
        if self.evidence not in source:
            return False
        raw = self.evidence.replace("：", ":")
        if _visible(self.at, raw):
            return True
        for match in re.finditer(r"(上午|中午|下午|傍晚|晚上|早上)?([一二两三四五六七八九十]{1,3}|\d{1,2})[点时](半|\d{1,2}分?)?", raw):
            period, number, part = match.groups()
            digits = number.translate(str.maketrans("一二两三四五六七八九", "1223456789"))
            if "十" in digits:
                tens, units = digits.split("十", 1)
                if "十" in units:
                    continue
                hour = int(tens or "1") * 10 + int(units or "0")
            else:
                hour = int(digits)
            if period in {"下午", "傍晚", "晚上"} and hour < 12:
                hour += 12
            if not period and hour < 12:
                continue
            minute = 30 if part == "半" else int((part or "0").rstrip("分"))
            if hour < 24 and minute < 60 and minutes(self.at) == hour * 60 + minute:
                return True
        return False


def deadline_issues(limits: list[Deadline], legs: list[Connection],
                    days: dict[int, tuple[str, str, str]]) -> list[ReviewIssue]:
    """用户给定上限时强制覆盖接驳，不能靠省略结构或把截止时间悄悄改晚通过。"""
    problems = []
    for limit in limits:
        matching = [leg for leg in legs if leg.day + int(leg.next_day) == limit.day and leg.kind == limit.kind]
        if not matching or not any(minutes(leg.deadline) <= minutes(limit.at) for leg in matching):
            problems.append(ReviewIssue(
                f"第{limit.day}天须在{limit.at}前落实{limit.kind}，在日程中写出衔接时间并填写 connections",
                f"第{limit.day}天还没落实{limit.at}前的时间要求", "按截止时间倒推行程"))
        elif limit.day not in days:
            problems.append(_issue(limit.day, "没有对应的逐日活动"))
    return problems
