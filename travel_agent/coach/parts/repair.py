"""当天改排。只对本次传入的副本执行操作，校验完成后才交给页面提交。"""

from ..availability import blocked, rank, replace_stop
from ..core import Action, Spec, require, result
from ..models import Command, Result


def auto_swap(c: Command) -> Result:
    """选择得分最高的合格地点替换已不可用站点。"""
    require(c)
    t = c.trip
    if c.value not in blocked(t):
        raise ValueError("当前未确认该站全天不可用。")
    choices = [o for o in rank(c) if o.name not in t.route]
    if not choices:
        raise ValueError("没有满足要求的替代，请放宽条件或调整日期。")
    return replace_stop(c, c.value, choices[0].name)


def diff(c: Command) -> Result:
    """逐站列出新增和撤下的地点。"""
    require(c)
    t = c.trip
    return result(
        c,
        "撤下"
        + "、".join(v for v in t.previous if v not in t.route)
        + "，加入"
        + "、".join(v for v in t.route if v not in t.previous),
        "read",
    )


def rain(c: Command) -> Result:
    """仅筛选当前限制下带有室内标签的地点。"""
    require(c)
    items = [o.name for o in rank(c) if "室内" in o.tags]
    return result(c, "优先" + "、".join(items) if items else "暂无室内备选", "read")


def keep_route(c: Command) -> Result:
    """保留出发和返程节点，只允许调整中间站。"""
    require(c)
    t = c.trip
    if len(t.route) < 2:
        raise ValueError("请先录入路线。")
    t.pinned = list(dict.fromkeys(t.pinned + [t.route[0], t.route[-1]]))
    return result(c, "已保护" + t.route[0] + "和" + t.route[-1])


def suggest_path(c: Command) -> Result:
    """给出可替代的完整顺序，确认前不修改原路线。"""
    require(c)
    t = c.trip
    i = t.route.index(c.value)
    items = [o for o in rank(c) if o.name not in t.route]
    if not items or c.value in t.pinned:
        raise ValueError("未找到可变更的候选。")
    return result(
        c,
        "→".join(t.route[:i] + [items[0].name] + t.route[i + 1 :]) + "，未应用",
        "read",
    )


actions = [
    Action(
        Spec(
            key="auto_swap",
            area="当天改排",
            title="自动改排售罄站点",
            goal="选择得分最高的合格地点替换已不可用站点",
            sample="故宫",
        ),
        auto_swap,
    ),
    Action(
        Spec(
            key="diff",
            area="当天改排",
            title="查看改排前后变化",
            goal="逐站列出新增和撤下的地点",
            sample="对照",
        ),
        diff,
    ),
    Action(
        Spec(
            key="rain",
            area="当天改排",
            title="降雨改室内",
            goal="仅筛选当前限制下带有室内标签的地点",
            sample="室内",
        ),
        rain,
    ),
    Action(
        Spec(
            key="keep_route",
            area="当天改排",
            title="锁定首尾衔接",
            goal="保留出发和返程节点，只允许调整中间站",
            sample="保留首尾",
        ),
        keep_route,
    ),
    Action(
        Spec(
            key="suggest_path",
            area="当天改排",
            title="预览局部替代路径",
            goal="给出可替代的完整顺序，确认前不修改原路线",
            sample="故宫",
        ),
        suggest_path,
    ),
]
