"""从出行要求中识别行程长度，用于补全结束日和同步重规划天数。"""

import re

# 与 TripRequest 的 1 至 30 天范围保持一致。不能从“提前两天”“第 2 天”推断总天数。
_DIGITS = {char: value for value, char in enumerate("零一二三四五六七八九")} | {"两": 2}
_DURATION = re.compile(
    r"(?<!提前)(?<!第)(?<![\d一二两三四五六七八九十])"
    r"(?P<count>\d{1,2}|[一二两三四五六七八九]?十[一二三四五六七八九]?|[一二两三四五六七八九])"
    r"\s*(?:天(?!前|后|气)|日游)"
)


def trip_duration_days(text: str) -> int | None:
    """只在用户给出行程长度时返回天数，变更描述以最后一次为准。"""
    days = None
    # “周六两天一晚”里相邻的“六”和“两”分别属于星期与天数。
    text = re.sub(r"(?:周|星期)[一二三四五六日天]", " ", text)
    # 序号和提前量中允许有空格，例如“第 2 天”“提前 2 天”。
    text = re.sub(r"(提前|第)\s+", r"\1", text)
    for match in _DURATION.finditer(text):
        value = match["count"]
        if value.isdecimal():
            count = int(value)
        elif "十" in value:
            tens, _, ones = value.partition("十")
            count = _DIGITS.get(tens, 1) * 10 + _DIGITS.get(ones, 0)
        else:
            count = _DIGITS[value]
        if 1 <= count <= 30:
            days = count
    return days


# 只把整段旅行的长度归为同一个问题。限制完整题名，避免把“西安玩几天”、
# “请假几天”或“每天玩多久”这种局部安排当作可由往返日期推出的答案。
_TOTAL_DURATION = re.compile(
    r"(?:你们?|大家)?(?:这次|这趟|本次|整个|全程)?(?:行程|旅行|旅程|旅游|出行|游玩)?"
    r"(?:计划|预计|打算|想|准备|希望)?(?:一共|总共|合计|共|总)?(?:安排|玩|游玩|待|去|旅行|出行)?"
    r"(?:天数|时长|几天|多少天|几天几晚|几天几夜|多久)(?:呢|为宜|合适)?"
)


def asks_trip_duration(title: str) -> bool:
    """天数是单个事实。说明和推荐项中的景点、酒店等词不能改变题型。"""
    label = re.sub(r"[\s，,？?：:。]+", "", title)
    return bool(_TOTAL_DURATION.fullmatch(label)) and label not in {"多久", "时长"}
