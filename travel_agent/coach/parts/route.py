"""路线调整。只对本次传入的副本执行操作，校验完成后才交给页面提交。"""

from ..availability import blocked, rank, replace_stop
from ..core import Action, Spec, require, result, split, terms
from ..models import Command, Result


def sequence(c: Command) -> Result:
    """按顺序录入不同站点，后续允许只换一站。"""
    require(c)
    t = c.trip
    rows = terms(c.value)
    if len(rows) < 2 or any(x not in rows for x in t.pinned):
        raise ValueError("至少两个不同站点，需包含固定项。")
    t.previous = t.route
    t.route = rows
    return result(c, "→".join(rows))


def lock_stop(c: Command) -> Result:
    """保护已经约好的站点不被替换。"""
    require(c)
    t = c.trip
    if c.value not in t.route:
        raise ValueError("请填写当前路线中的站点。")
    t.pinned = list(dict.fromkeys(t.pinned + [c.value]))
    return result(c, "已固定" + c.value)


def unlock_stop(c: Command) -> Result:
    """允许再次调整既有站点，不取消实际订单。"""
    require(c)
    t = c.trip
    t.pinned.remove(c.value)
    return result(c, "已解锁" + c.value + "，未取消订单")


def substitute(c: Command) -> Result:
    """保留其他站点，目标需满足票况和路线限制。"""
    require(c)
    a, b = split(c.value, 2)
    return replace_stop(c, a, b)


def undo_route(c: Command) -> Result:
    """恢复先前顺序，遇到新的固定项先提示。"""
    require(c)
    t = c.trip
    if c.value != "恢复路线" or not t.previous or not set(t.pinned) <= set(t.previous):
        raise ValueError("请确认恢复路线和固定站点。")
    t.route, t.previous = t.previous, []
    return result(c, "已恢复" + "→".join(t.route))


def remove_stop(c: Command) -> Result:
    """从当天路线中删除非固定站点，保留撤销机会。"""
    require(c)
    t = c.trip
    if c.value in t.pinned or len(t.route) < 2:
        raise ValueError("不能移除固定站点或最后一站。")
    t.previous = t.route[:]
    t.route.remove(c.value)
    return result(c, "→".join(t.route))


def insert_stop(c: Command) -> Result:
    """在指定站之后插入符合筛选条件的新站。"""
    require(c)
    t = c.trip
    k, v = split(c.value, 2)
    if v in t.route or v not in [o.name for o in rank(c)]:
        raise ValueError("已经在路线中或不符合要求。")
    t.previous = t.route[:]
    t.route.insert(t.route.index(k) + 1, v)
    return result(c, "→".join(t.route))


def swap_stops(c: Command) -> Result:
    """保留其余顺序和固定安排。"""
    require(c)
    t = c.trip
    k, v = split(c.value, 2)
    if k in t.pinned or v in t.pinned:
        raise ValueError("请先解除固定。")
    a, b = t.route.index(k), t.route.index(v)
    t.previous = t.route[:]
    t.route[a], t.route[b] = v, k
    return result(c, "→".join(t.route))


def neighbors(c: Command) -> Result:
    """聚焦受影响站点和前后衔接，避免遗漏约定。"""
    require(c)
    t = c.trip
    i = t.route.index(c.value)
    return result(c, "→".join(t.route[max(0, i - 1) : i + 2]), "read")


def affected(c: Command) -> Result:
    """对照已知全日售罄、关闭和余量不足。"""
    require(c)
    t = c.trip
    return result(
        c,
        "、".join(k + "需要替换" for k in t.route if k in blocked(t))
        or "未命中已知冲突，仍需核实",
        "read",
    )


actions = [
    Action(
        Spec(
            key="sequence",
            area="路线调整",
            title="录入当日路线",
            goal="按顺序录入不同站点，后续允许只换一站",
            sample="前门、故宫、午餐",
        ),
        sequence,
    ),
    Action(
        Spec(
            key="lock_stop",
            area="路线调整",
            title="固定不可移动站点",
            goal="保护已经约好的站点不被替换",
            sample="午餐",
        ),
        lock_stop,
    ),
    Action(
        Spec(
            key="unlock_stop",
            area="路线调整",
            title="释放固定站点",
            goal="允许再次调整既有站点，不取消实际订单",
            sample="午餐",
        ),
        unlock_stop,
    ),
    Action(
        Spec(
            key="substitute",
            area="路线调整",
            title="指定替换一站",
            goal="保留其他站点，目标需满足票况和路线限制",
            sample="故宫|景山",
        ),
        substitute,
    ),
    Action(
        Spec(
            key="undo_route",
            area="路线调整",
            title="撤销上一次改排",
            goal="恢复先前顺序，遇到新的固定项先提示",
            sample="恢复路线",
        ),
        undo_route,
    ),
    Action(
        Spec(
            key="remove_stop",
            area="路线调整",
            title="跳过不可达的一站",
            goal="从当天路线中删除非固定站点，保留撤销机会",
            sample="故宫",
        ),
        remove_stop,
    ),
    Action(
        Spec(
            key="insert_stop",
            area="路线调整",
            title="把备选加入途中",
            goal="在指定站之后插入符合筛选条件的新站",
            sample="前门|景山",
        ),
        insert_stop,
    ),
    Action(
        Spec(
            key="swap_stops",
            area="路线调整",
            title="对调两个站点",
            goal="保留其余顺序和固定安排",
            sample="前门|故宫",
        ),
        swap_stops,
    ),
    Action(
        Spec(
            key="neighbors",
            area="路线调整",
            title="查看局部改排范围",
            goal="聚焦受影响站点和前后衔接，避免遗漏约定",
            sample="故宫",
        ),
        neighbors,
    ),
    Action(
        Spec(
            key="affected",
            area="路线调整",
            title="排查路线中不可用的站点",
            goal="对照已知全日售罄、关闭和余量不足",
            sample="排查",
        ),
        affected,
    ),
]
