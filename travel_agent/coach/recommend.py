"""以行程和任务为边界管理建议。按反馈提交顺序计数，重复推送及重复点击不计入。"""

from collections import Counter
from typing import Literal, get_args

from .core import result, split
from .models import Command, Pick, Task, Trip

Verdict = Literal["待定", "接受", "拒绝", "咨询", "比较", "暂缓"]


def task(value: str) -> Task:
    if value not in get_args(Task):
        raise ValueError("类别可填景点、住宿、餐饮、交通或活动。")
    return value


def find(t: Trip, key: str) -> Pick:
    """名称在同一任务中唯一。对话内部优先传递稳定 ID。"""
    for item in t.picks:
        if item.id == key or (item.task == t.task and item.name == key):
            return item
    raise ValueError("当前类别找不到这条推荐。")


def register(
    t: Trip, label: str, tags: list[str], category: Task | None = None
) -> Pick:
    kind = category or t.task
    for item in t.picks:
        if item.task == kind and item.name == label:
            item.tags = list(dict.fromkeys(item.tags + tags))[:12]
            return item
    if len(t.picks) >= 120:
        raise ValueError("推荐记录已满，请先清理历史。")
    item = Pick(name=label, tags=tags, task=kind)
    t.picks.append(item)
    return item


def streak(t: Trip) -> list[Pick]:
    """问价、比较、搁置不算否决，接受同类别方案才中断。"""
    rejected = []
    for item in reversed(t.picks):
        if item.task != t.task or not item.exposed:
            continue
        if item.verdict == "接受":
            break
        if item.verdict == "拒绝":
            rejected.append(item)
    return rejected


def reflection(t: Trip) -> str:
    """只对真实重复的理由作归纳。线索不足时请求辨别条件，不推断长期厌恶。"""
    seq = streak(t)
    if len(seq) < 3:
        return ""
    recent = seq[:3]

    # 使用反馈模型给出的原文片段，只有相同理由才累计。
    causes = Counter(r.reason for r in recent if r.reason)
    tags = Counter(tag for r in recent for tag in r.tags)
    common = [k for k, v in causes.items() if v >= 2]
    similar = [k for k, v in tags.items() if v >= 2]
    if common:
        direction = "重复原因是" + common[0][:40] + "，针对这个问题换一种方案并说明改善"
        if common[0] == "太远":
            direction += "，先确认出发位置与可接受转场时间，按就近程度推荐"
        elif common[0] == "太贵":
            direction += "，先找免费或价格已知且未超预算的替代"
    elif similar:
        direction = (
            "有共同标签" + similar[0][:30] + "，尝试不同类型，先核实是否因此被拒"
        )
    else:
        direction = "原因尚不明确，先问最在意距离、费用还是体验，再跨类型推荐"
    return (
        "连续拒绝三项" + t.task + "，停止同类轮换。" + direction + "。保留原有硬约束。"
    )


def respond(t: Trip, item: Pick, verdict: Verdict, reason: str = "") -> str:
    """按目标更新一次；重复的请求不改变顺序，也不再次触发策略。"""
    if item.verdict == verdict and item.reason == reason:
        return "已记录，未重复计数"
    previous = item.verdict
    item.verdict, item.reason = verdict, reason
    t.task = item.task
    if previous != verdict:
        t.picks.remove(item)
        t.picks.append(item)
    summary = item.name + " · " + verdict
    if verdict == "拒绝":
        summary += "，连续" + str(len(streak(t))) + "项。" + reflection(t)
    t.events = (t.events + [summary[:180]])[-80:]
    return summary


def feedback(c: Command, verdict: Verdict):
    """只改变目标推荐，不把未提交选项视为反馈。"""
    key, *reason = split(c.value)
    return result(
        c, respond(c.trip, find(c.trip, key), verdict, reason[0] if reason else "")
    )


def strategy(c: Command, text: str):
    """用户对换方向的补充约束限于该任务，避免影响其他类别。"""
    t = c.trip
    line = t.task + "：" + text
    t.strategies = list(dict.fromkeys(t.strategies + [line]))[-30:]
    return result(c, line)
