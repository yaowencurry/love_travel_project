"""备选地点。只对本次传入的副本执行操作，校验完成后才交给页面提交。"""

from ..availability import (
    alternative,
    option,
    rank,
    record,
    register_option,
)
from ..core import Action, Spec, require, result, split
from ..models import Command, Result


def candidate(c: Command) -> Result:
    """按地点、标签、单价、转场和游玩分钟登记，未知数值填问号。"""
    require(c)
    t = c.trip
    m = register_option(t, c.value)
    return result(c, "备选" + m.name + "已保存，未验证余票")


def many_options(c: Command) -> Result:
    """按分号分隔多地资料，整批校验后再保存。"""
    require(c)
    t = c.trip
    for row in c.value.split("；"):
        register_option(t, row)
    return result(c, f"共有{len(t.options)}个备选")


def choose_alt(c: Command) -> Result:
    """更新售罄事实后按偏好、票价和转场列出备选。"""
    require(c)
    t = c.trip
    record(t, c.value, "售罄")
    return result(c, alternative(c, c.value))


def bytheme(c: Command) -> Result:
    """筛出满足当前条件且主题相同的备选。"""
    require(c)
    return result(
        c,
        "、".join(o.name for o in rank(c) if c.value in o.tags) or "当前没有匹配地点",
        "read",
    )


def compare_two(c: Command) -> Result:
    """对比票价、转场和停留差值，缺失项明确标注。"""
    require(c)
    t = c.trip
    a, b = [option(t, k) for k in split(c.value, 2)]
    return result(
        c,
        "，".join(
            label + ("待核实" if x is None or y is None else f"差{abs(x - y)}{u}")
            for label, x, y, u in [
                ("票价", a.cost, b.cost, "元"),
                ("转场", a.ride, b.ride, "分钟"),
                ("停留", a.stay, b.stay, "分钟"),
            ]
        ),
        "read",
    )


def rank_list(c: Command) -> Result:
    """显示通过限制的候选得分，偏好优先并扣减时间和费用。"""
    require(c)
    n = int(c.value)
    if not 1 <= n <= 10:
        raise ValueError("请输入 1 至 10。")
    return result(
        c,
        "\n".join(f"{o.name} {o.score}分" for o in rank(c)[:n]) or "无符合地点",
        "read",
    )


def fill_gaps(c: Command) -> Result:
    """排查缺票价、缺转场和停留未知的地点。"""
    require(c)
    t = c.trip
    m = option(t, c.value)
    missing = [
        k
        for k, v in [("票价", m.cost), ("转场", m.ride), ("时长", m.stay)]
        if v is None
    ]
    return result(c, "缺少" + "、".join(missing) if missing else "三项齐全", "read")


def remove_alt(c: Command) -> Result:
    """移除过期方案，不清除独立票况。"""
    require(c)
    t = c.trip
    t.options.remove(option(t, c.value))
    return result(c, "已撤下" + c.value)


def cheapest(c: Command) -> Result:
    """在合格且已知票价的候选中按总价选择。"""
    require(c)
    t = c.trip
    items = [o for o in rank(c) if o.cost is not None]
    if not items:
        raise ValueError("暂无已知票价。")
    m = min(items, key=lambda o: o.cost)
    return result(c, f"{m.name}合计{m.cost * t.group}元，需核实", "read")


def quickest(c: Command) -> Result:
    """只对有耗时记录的可用备选比较。"""
    require(c)
    items = [o for o in rank(c) if o.ride is not None]
    if not items:
        raise ValueError("没有已知转场。")
    m = min(items, key=lambda o: o.ride)
    return result(c, f"{m.name}转场{m.ride}分钟", "read")


actions = [
    Action(
        Spec(
            key="candidate",
            area="备选地点",
            title="添加备选地点",
            goal="按地点、标签、单价、转场和游玩分钟登记，未知数值填问号",
            sample="景山|公园、登高|2|10|60",
        ),
        candidate,
    ),
    Action(
        Spec(
            key="many_options",
            area="备选地点",
            title="批量导入备选",
            goal="按分号分隔多地资料，整批校验后再保存",
            sample="景山|登高|2|10|60；北海|公园|10|30|90",
        ),
        many_options,
    ),
    Action(
        Spec(
            key="choose_alt",
            area="备选地点",
            title="售罄后就近推荐",
            goal="更新售罄事实后按偏好、票价和转场列出备选",
            sample="故宫",
        ),
        choose_alt,
    ),
    Action(
        Spec(
            key="bytheme",
            area="备选地点",
            title="保留原体验主题",
            goal="筛出满足当前条件且主题相同的备选",
            sample="公园",
        ),
        bytheme,
    ),
    Action(
        Spec(
            key="compare_two",
            area="备选地点",
            title="比较两个备选",
            goal="对比票价、转场和停留差值，缺失项明确标注",
            sample="景山|北海",
        ),
        compare_two,
    ),
    Action(
        Spec(
            key="rank_list",
            area="备选地点",
            title="解释备选排序",
            goal="显示通过限制的候选得分，偏好优先并扣减时间和费用",
            sample="3",
        ),
        rank_list,
    ),
    Action(
        Spec(
            key="fill_gaps",
            area="备选地点",
            title="找出备选缺失信息",
            goal="排查缺票价、缺转场和停留未知的地点",
            sample="展馆",
        ),
        fill_gaps,
    ),
    Action(
        Spec(
            key="remove_alt",
            area="备选地点",
            title="撤下备选地点",
            goal="移除过期方案，不清除独立票况",
            sample="北海",
        ),
        remove_alt,
    ),
    Action(
        Spec(
            key="cheapest",
            area="备选地点",
            title="找全员最低票价",
            goal="在合格且已知票价的候选中按总价选择",
            sample="省钱",
        ),
        cheapest,
    ),
    Action(
        Spec(
            key="quickest",
            area="备选地点",
            title="找最短转场",
            goal="只对有耗时记录的可用备选比较",
            sample="省时",
        ),
        quickest,
    ),
]
