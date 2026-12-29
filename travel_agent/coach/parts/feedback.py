"""反馈记录。只对本次传入的副本执行操作，校验完成后才交给页面提交。"""

from ..core import Action, Spec, require, result, split, terms
from ..models import Command, Result
from ..recommend import feedback, find, respond, task


def reject(c: Command) -> Result:
    """写明拒绝对象与可选理由，同一项只计一次。"""
    require(c)
    return feedback(c, "拒绝")


def accept(c: Command) -> Result:
    """接受后重置当前类别的连续拒绝次数。"""
    require(c)
    return feedback(c, "接受")


def ask(c: Command) -> Result:
    """将问价或咨询单独记录，避免当成否决。"""
    require(c)
    return feedback(c, "咨询")


def hold(c: Command) -> Result:
    """暂缓选择，保留后续跟进。"""
    require(c)
    return feedback(c, "暂缓")


def compare(c: Command) -> Result:
    """同时将两个地点加入对照，不重复计算拒绝。"""
    require(c)
    t = c.trip
    a, b = split(c.value, 2)
    if a == b:
        raise ValueError("请选择两个不同地点。")
    respond(t, find(t, a), "比较")
    respond(t, find(t, b), "比较")
    return result(c, a + "与" + b + "待比较")


def undo_vote(c: Command) -> Result:
    """将单项改为待定并重新计算连续次数。"""
    require(c)
    return feedback(c, "待定")


def reason(c: Command) -> Result:
    """修改原因不累计第二次拒绝。"""
    require(c)
    t = c.trip
    k, v = split(c.value, 2)
    a = find(t, k)
    if a.verdict != "拒绝":
        raise ValueError("请选择已拒绝的建议。")
    a.reason = v
    return result(c, "原因：" + v)


def later(c: Command) -> Result:
    """重新放入候选并清除暂缓原因。"""
    require(c)
    t = c.trip
    m = find(t, c.value)
    if m.verdict != "暂缓":
        raise ValueError("请填写暂缓的建议。")
    respond(t, m, "待定")
    return result(c, "重新候选" + m.name)


def batch_no(c: Command) -> Result:
    """对一组不同地点应用共同原因，第三项触发重新考虑。"""
    require(c)
    t = c.trip
    ks, r = split(c.value, 2)
    out = [respond(t, find(t, k), "拒绝", r) for k in terms(ks)]
    return result(c, "\n".join(out))


def favorites(c: Command) -> Result:
    """按任务找出已采纳和相应理由。"""
    require(c)
    t = c.trip
    kind = task(c.value)
    return result(
        c,
        "已采纳："
        + "、".join(
            a.name + a.reason for a in t.picks if a.task == kind and a.verdict == "接受"
        ),
        "read",
    )


actions = [
    Action(
        Spec(
            key="reject",
            area="反馈记录",
            title="不喜欢这个推荐",
            goal="写明拒绝对象与可选理由，同一项只计一次",
            sample="故宫|排队久",
        ),
        reject,
    ),
    Action(
        Spec(
            key="accept",
            area="反馈记录",
            title="采纳推荐",
            goal="接受后重置当前类别的连续拒绝次数",
            sample="天坛",
        ),
        accept,
    ),
    Action(
        Spec(
            key="ask",
            area="反馈记录",
            title="只想了解细节",
            goal="将问价或咨询单独记录，避免当成否决",
            sample="故宫|门票多少",
        ),
        ask,
    ),
    Action(
        Spec(
            key="hold",
            area="反馈记录",
            title="稍后再看",
            goal="暂缓选择，保留后续跟进",
            sample="故宫",
        ),
        hold,
    ),
    Action(
        Spec(
            key="compare",
            area="反馈记录",
            title="标记想比较的两项",
            goal="同时将两个地点加入对照，不重复计算拒绝",
            sample="故宫|天坛",
        ),
        compare,
    ),
    Action(
        Spec(
            key="undo_vote",
            area="反馈记录",
            title="撤销误选",
            goal="将单项改为待定并重新计算连续次数",
            sample="故宫",
        ),
        undo_vote,
    ),
    Action(
        Spec(
            key="reason",
            area="反馈记录",
            title="补充拒绝原因",
            goal="修改原因不累计第二次拒绝",
            sample="故宫|没有时间",
        ),
        reason,
    ),
    Action(
        Spec(
            key="later",
            area="反馈记录",
            title="恢复暂缓建议",
            goal="重新放入候选并清除暂缓原因",
            sample="故宫",
        ),
        later,
    ),
    Action(
        Spec(
            key="batch_no",
            area="反馈记录",
            title="拒绝一组同类建议",
            goal="对一组不同地点应用共同原因，第三项触发重新考虑",
            sample="故宫、天坛、鼓楼|太远",
        ),
        batch_no,
    ),
    Action(
        Spec(
            key="favorites",
            area="反馈记录",
            title="查看已选结果",
            goal="按任务找出已采纳和相应理由",
            sample="景点",
        ),
        favorites,
    ),
]
