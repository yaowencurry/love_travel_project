"""行程约束。只对本次传入的副本执行操作，校验完成后才交给页面提交。"""

from datetime import datetime, timedelta

from ..availability import (
    blocked,
    option,
    rank,
    set_limit,
)
from ..core import Action, Spec, require, result, split, terms
from ..models import Command, Result


def timebox(c: Command) -> Result:
    """只保留转场加游玩不超过上限的备选。"""
    require(c)
    return set_limit(c, "可用时间", int(c.value))


def mandatory(c: Command) -> Result:
    """备选必须包含所有指定标签。"""
    require(c)
    t = c.trip
    t.required = terms(c.value)
    return result(c, "满足条件：" + "、".join(o.name for o in rank(c)))


def origin(c: Command) -> Result:
    """重设出发位置，旧转场时间全部标为未知。"""
    require(c)
    t = c.trip
    t.origin = split(c.value)[0]
    for o in t.options:
        o.ride = None
    return result(c, f"已重置{len(t.options)}条转场，请重新核实")


def update_ride(c: Command) -> Result:
    """补入新起点到候选的分钟数并重新参与排名。"""
    require(c)
    t = c.trip
    k, v = split(c.value, 2)
    option(t, k).ride = int(v)
    return result(c, k + "更新为" + v + "分钟")


def blacklist(c: Command) -> Result:
    """从本次所有自动改排中排除指定地点。"""
    require(c)
    t = c.trip
    t.excluded = list(dict.fromkeys(t.excluded + terms(c.value)))
    return result(c, "已排除" + c.value)


def unlist(c: Command) -> Result:
    """允许该地点重新参与筛选，仍需通过票况校验。"""
    require(c)
    t = c.trip
    t.excluded.remove(c.value)
    return result(c, c.value + "已解除限制")


def budget_room(c: Command) -> Result:
    """按全员计算替代门票后还可用的金额。"""
    require(c)
    t = c.trip
    k, v = split(c.value, 2)
    m = option(t, k)
    if m.cost is None:
        raise ValueError("请先核实票价。")
    left = int(v) - m.cost * t.group
    return result(c, f"余下{left}元" if left >= 0 else f"超出{-left}元", "read")


def buffer(c: Command) -> Result:
    """从原可用时间扣除等待时间，更新筛选。"""
    require(c)
    t = c.trip
    if t.window is None or not 0 <= int(c.value) < t.window:
        raise ValueError("请先设时间上限并留出游玩时间。")
    t.window -= int(c.value)
    return result(c, f"扣除后可用{t.window}分钟")


def finish_time(c: Command) -> Result:
    """按出发、转场与停留时间推算结束时点。"""
    require(c)
    t = c.trip
    k, v = split(c.value, 2)
    m = option(t, k)
    if m.ride is None or m.stay is None:
        raise ValueError("需先核实用时。")
    end = datetime.strptime(v, "%H:%M") + timedelta(minutes=m.ride + m.stay)
    return result(
        c, ("次日" if end.day != 1 else "当日") + end.strftime("%H:%M"), "read"
    )


def explain_skip(c: Command) -> Result:
    """核对票况、转场限制和明确排除。"""
    require(c)
    t = c.trip
    o = option(t, c.value)
    why = [
        k
        for k, v in [
            ("票况受限", o.name in blocked(t)),
            ("已排除", o.name in t.excluded),
            (
                "转场超限",
                t.max_ride is not None and (o.ride is None or o.ride > t.max_ride),
            ),
            ("缺少标签", not set(t.required) <= set(o.tags)),
        ]
        if v
    ]
    return result(
        c,
        "、".join(why)
        or (
            "可用"
            if any(m.name == o.name for m in rank(c))
            else "请检查预算、反馈和时长"
        ),
        "read",
    )


actions = [
    Action(
        Spec(
            key="timebox",
            area="行程约束",
            title="限制可用时间",
            goal="只保留转场加游玩不超过上限的备选",
            sample="90",
        ),
        timebox,
    ),
    Action(
        Spec(
            key="mandatory",
            area="行程约束",
            title="指定必须具备的条件",
            goal="备选必须包含所有指定标签",
            sample="公园",
        ),
        mandatory,
    ),
    Action(
        Spec(
            key="origin",
            area="行程约束",
            title="改变路线出发点",
            goal="重设出发位置，旧转场时间全部标为未知",
            sample="王府井",
        ),
        origin,
    ),
    Action(
        Spec(
            key="update_ride",
            area="行程约束",
            title="修订实际交通耗时",
            goal="补入新起点到候选的分钟数并重新参与排名",
            sample="北海|8",
        ),
        update_ride,
    ),
    Action(
        Spec(
            key="blacklist",
            area="行程约束",
            title="本次排除具体地点",
            goal="从本次所有自动改排中排除指定地点",
            sample="景山、北海",
        ),
        blacklist,
    ),
    Action(
        Spec(
            key="unlist",
            area="行程约束",
            title="解除单地限制",
            goal="允许该地点重新参与筛选，仍需通过票况校验",
            sample="景山",
        ),
        unlist,
    ),
    Action(
        Spec(
            key="budget_room",
            area="行程约束",
            title="计算换站后预算余量",
            goal="按全员计算替代门票后还可用的金额",
            sample="北海|100",
        ),
        budget_room,
    ),
    Action(
        Spec(
            key="buffer",
            area="行程约束",
            title="预留排队缓冲",
            goal="从原可用时间扣除等待时间，更新筛选",
            sample="15",
        ),
        buffer,
    ),
    Action(
        Spec(
            key="finish_time",
            area="行程约束",
            title="估算替代活动结束时间",
            goal="按出发、转场与停留时间推算结束时点",
            sample="景山|10:00",
        ),
        finish_time,
    ),
    Action(
        Spec(
            key="explain_skip",
            area="行程约束",
            title="检查被过滤的备选",
            goal="核对票况、转场限制和明确排除",
            sample="北海",
        ),
        explain_skip,
    ),
]
