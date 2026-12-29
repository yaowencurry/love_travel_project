"""策略调整。只对本次传入的副本执行操作，校验完成后才交给页面提交。"""

from ..core import Action, Spec, require, result, split, terms
from ..models import Command, Result
from ..recommend import find, strategy


def replace_axis(c: Command) -> Result:
    """指定从原主题转向哪类活动。"""
    require(c)
    old, new = split(c.value, 2)
    if old == new:
        raise ValueError("请换一个方向。")
    return strategy(c, "从" + old + "转向" + new)


def radius(c: Command) -> Result:
    """排除超出转场分钟上限或耗时未知的备选。"""
    require(c)
    t = c.trip
    t.max_ride = int(c.value)
    return result(c, f"转场不超过{t.max_ride}分钟")


def cap(c: Command) -> Result:
    """为同行全员设置门票总上限，缺价不入选。"""
    require(c)
    t = c.trip
    t.max_cost = int(c.value)
    return result(c, f"门票合计不超过{t.max_cost}元")


def tradeoff(c: Command) -> Result:
    """对多项冲突条件按重要度排序。"""
    require(c)
    vs = terms(c.value)
    if len(vs) < 2:
        raise ValueError("至少填两项。")
    return strategy(c, "优先于".join(vs))


def clarify(c: Command) -> Result:
    """拒因不同时先确定一条底线。"""
    require(c)
    return strategy(c, "最不能接受" + split(c.value)[0])


def diverse(c: Command) -> Result:
    """按指定方向各给一项，避免同类型轮换。"""
    require(c)
    tags = terms(c.value)
    if not 2 <= len(tags) <= 4:
        raise ValueError("请给出二到四个方向。")
    return strategy(c, "、".join(tags) + "各推荐一项并解释差异")


def anchor(c: Command) -> Result:
    """以用户已接受的地点为中心寻找下一站。"""
    require(c)
    t = c.trip
    a = find(t, c.value)
    if a.verdict != "接受":
        raise ValueError("请先采纳该建议。")
    t.origin = a.name
    return strategy(c, "围绕" + a.name + "找不绕路的下一站")


def relax(c: Command) -> Result:
    """指定放宽条件及触发前提，其他条件保留。"""
    require(c)
    k, v = split(c.value, 2)
    return strategy(c, v + "可放宽" + k + "，其余限制保留")


def cadence(c: Command) -> Result:
    """每次只给一至三个不同选项并等待回应。"""
    require(c)
    n = int(c.value)
    if not 1 <= n <= 3:
        raise ValueError("请填 1 至 3。")
    return strategy(c, f"每次只给{n}个新建议，等我回复")


def test_fit(c: Command) -> Result:
    """按有效兴趣和推荐标签计算可解释的匹配。"""
    require(c)
    t = c.trip
    matches = [
        a.name + "匹配" + c.value
        for a in t.picks
        if a.exposed and a.verdict == "待定" and c.value in a.tags
    ]
    return result(c, "、".join(matches) or "没有匹配的待选项", "read")


actions = [
    Action(
        Spec(
            key="replace_axis",
            area="策略调整",
            title="更换体验主题",
            goal="指定从原主题转向哪类活动",
            sample="古迹|市集",
        ),
        replace_axis,
    ),
    Action(
        Spec(
            key="radius",
            area="策略调整",
            title="按转场时间收窄范围",
            goal="排除超出转场分钟上限或耗时未知的备选",
            sample="25",
        ),
        radius,
    ),
    Action(
        Spec(
            key="cap",
            area="策略调整",
            title="按总票价换方案",
            goal="为同行全员设置门票总上限，缺价不入选",
            sample="150",
        ),
        cap,
    ),
    Action(
        Spec(
            key="tradeoff",
            area="策略调整",
            title="指定取舍顺序",
            goal="对多项冲突条件按重要度排序",
            sample="近、免费、室内",
        ),
        tradeoff,
    ),
    Action(
        Spec(
            key="clarify",
            area="策略调整",
            title="记录最不能接受的一点",
            goal="拒因不同时先确定一条底线",
            sample="路上超过半小时",
        ),
        clarify,
    ),
    Action(
        Spec(
            key="diverse",
            area="策略调整",
            title="跨主题试探",
            goal="按指定方向各给一项，避免同类型轮换",
            sample="夜市、散步",
        ),
        diverse,
    ),
    Action(
        Spec(
            key="anchor",
            area="策略调整",
            title="围绕已采纳建议扩展",
            goal="以用户已接受的地点为中心寻找下一站",
            sample="故宫",
        ),
        anchor,
    ),
    Action(
        Spec(
            key="relax",
            area="策略调整",
            title="允许放宽一项软条件",
            goal="指定放宽条件及触发前提，其他条件保留",
            sample="室内|无雨时",
        ),
        relax,
    ),
    Action(
        Spec(
            key="cadence",
            area="策略调整",
            title="减少一次给出的建议",
            goal="每次只给一至三个不同选项并等待回应",
            sample="1",
        ),
        cadence,
    ),
    Action(
        Spec(
            key="test_fit",
            area="策略调整",
            title="用偏好筛选未决项",
            goal="按有效兴趣和推荐标签计算可解释的匹配",
            sample="历史",
        ),
        test_fit,
    ),
]
