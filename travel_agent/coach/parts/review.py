"""反馈复盘。只对本次传入的副本执行操作，校验完成后才交给页面提交。"""

from ..core import Action, Spec, require, result, split
from ..memory import recall
from ..models import Command, Result
from ..recommend import find, reflection, streak, task


def history(c: Command) -> Result:
    """查看最近几次反馈的先后顺序和触发记录。"""
    require(c)
    t = c.trip
    n = int(c.value)
    if not 1 <= n <= 80:
        raise ValueError("范围为 1 到 80。")
    return result(c, "\n".join(t.events[-n:]) or "暂无反馈", "read")


def cross(c: Command) -> Result:
    """分别统计不同类别的接受与拒绝，核对是否混计。"""
    require(c)
    t = c.trip
    return result(
        c,
        "\n".join(
            f"{kind}：接受{sum(a.task == kind and a.exposed and a.verdict == '接受' for a in t.picks)}，拒绝{sum(a.task == kind and a.exposed and a.verdict == '拒绝' for a in t.picks)}"
            for kind in dict.fromkeys(a.task for a in t.picks)
        )
        or "暂无",
        "read",
    )


def restore_pick(c: Command) -> Result:
    """恢复先前误隐藏的推荐和反馈。"""
    require(c)
    t = c.trip
    find(t, c.value).exposed = True
    return result(c, "已重新显示" + c.value)


def reset_votes(c: Command) -> Result:
    """清除指定类别反馈但保留地点与标签。"""
    require(c)
    t = c.trip
    kind = task(c.value)
    items = [a for a in t.picks if a.task == kind]
    for a in items:
        a.verdict = "待定"
        a.reason = ""
    return result(c, f"已重开{len(items)}项")


def unlearn(c: Command) -> Result:
    """清除某个建议的理由但保留拒绝决定。"""
    require(c)
    t = c.trip
    m = find(t, c.value)
    m.reason = ""
    return result(c, "已清除原因，保留" + m.verdict)


def overrule(c: Command) -> Result:
    """按关键词精确定位唯一一条调整并移除。"""
    require(c)
    t = c.trip
    rows = [v for v in t.strategies if c.value in v and v.startswith(t.task + "：")]
    if len(rows) != 1:
        raise ValueError("请填写唯一的策略关键词。")
    t.strategies.remove(rows[0])
    return result(c, "已撤销" + rows[0])


def history_clear(c: Command) -> Result:
    """保留最终选择，清除历史修改过程。"""
    require(c)
    t = c.trip
    if c.value != "清除时间线":
        raise ValueError("请输入清除时间线。")
    t.events.clear()
    return result(c, "时间线已清除")


def keep_learning(c: Command) -> Result:
    """只在本人要求时将重复反馈带入长期候选。"""
    require(c)
    t = c.trip
    k, v = split(c.value, 2)
    if sum(a.reason == k for a in streak(t)) < 2:
        raise ValueError("尚未重复出现。")
    from ..memory import put

    put(c, "反馈" + k, v, confirmed=False, source="主动提炼")
    return result(c, "待确认：" + v)


def conflict(c: Command) -> Result:
    """找出仍包含想避开主题的已启用记忆。"""
    require(c)
    return result(
        c,
        "、".join(m.key + "仍含" + c.value for m in recall(c) if c.value in m.text)
        or "没有冲突",
        "read",
    )


def retry_plan(c: Command) -> Result:
    """整理本类别的排除项和策略，供继续追问。"""
    require(c)
    t = c.trip
    t.task = task(c.value)
    return result(
        c,
        "避开"
        + "、".join(a.name for a in streak(t))
        + "。"
        + reflection(t)
        + " ".join(x for x in t.strategies if x.startswith(t.task + "：")),
        "read",
    )


actions = [
    Action(
        Spec(
            key="history",
            area="反馈复盘",
            title="回看反馈顺序",
            goal="查看最近几次反馈的先后顺序和触发记录",
            sample="3",
        ),
        history,
    ),
    Action(
        Spec(
            key="cross",
            area="反馈复盘",
            title="检查各类别进展",
            goal="分别统计不同类别的接受与拒绝，核对是否混计",
            sample="汇总",
        ),
        cross,
    ),
    Action(
        Spec(
            key="restore_pick",
            area="反馈复盘",
            title="恢复隐藏记录",
            goal="恢复先前误隐藏的推荐和反馈",
            sample="故宫",
        ),
        restore_pick,
    ),
    Action(
        Spec(
            key="reset_votes",
            area="反馈复盘",
            title="重新征求本类意见",
            goal="清除指定类别反馈但保留地点与标签",
            sample="景点",
        ),
        reset_votes,
    ),
    Action(
        Spec(
            key="unlearn",
            area="反馈复盘",
            title="忘记拒绝理由",
            goal="清除某个建议的理由但保留拒绝决定",
            sample="天坛",
        ),
        unlearn,
    ),
    Action(
        Spec(
            key="overrule",
            area="反馈复盘",
            title="撤销一条换向策略",
            goal="按关键词精确定位唯一一条调整并移除",
            sample="就近",
        ),
        overrule,
    ),
    Action(
        Spec(
            key="history_clear",
            area="反馈复盘",
            title="清除反馈时间线",
            goal="保留最终选择，清除历史修改过程",
            sample="清除时间线",
        ),
        history_clear,
    ),
    Action(
        Spec(
            key="keep_learning",
            area="反馈复盘",
            title="把拒因转为待确认偏好",
            goal="只在本人要求时将重复反馈带入长期候选",
            sample="太远|少坐车",
        ),
        keep_learning,
    ),
    Action(
        Spec(
            key="conflict",
            area="反馈复盘",
            title="检查旧偏好与新要求冲突",
            goal="找出仍包含想避开主题的已启用记忆",
            sample="历史",
        ),
        conflict,
    ),
    Action(
        Spec(
            key="retry_plan",
            area="反馈复盘",
            title="预览换向依据",
            goal="整理本类别的排除项和策略，供继续追问",
            sample="景点",
        ),
        retry_plan,
    ),
]
