"""档案管理。只对本次传入的副本执行操作，校验完成后才交给页面提交。"""

from ..core import Action, Spec, require, result, split, terms
from ..models import Command, Result, Trip


def learning(c: Command) -> Result:
    """开启或关闭从新消息提取待确认偏好。"""
    p = require(c)
    if c.value not in ("开启", "关闭"):
        raise ValueError("请填开启或关闭。")
    p.learn = c.value == "开启"
    return result(c, "自动学习已" + c.value + "，候选需确认才长期使用。")


def cleartrip(c: Command) -> Result:
    """只重置当前行程的推荐、票况和策略，保留长期偏好。"""
    require(c)
    if c.value != "清除本次":
        raise ValueError("请输入清除本次。")
    c.trip = Trip(ignore=c.trip.ignore)
    return result(c, "本次已重置，长期偏好未变。")


def block(c: Command) -> Result:
    """屏蔽后续自动提取涉及这些词的句子。"""
    p = require(c)
    p.hidden = list(dict.fromkeys(p.hidden + terms(c.value)))
    return result(c, "已屏蔽" + "、".join(p.hidden))


def unblock(c: Command) -> Result:
    """恢复指定话题的候选提取，保留其他屏蔽项。"""
    p = require(c)
    if c.value not in p.hidden:
        raise ValueError("没有这条屏蔽记录。")
    p.hidden.remove(c.value)
    return result(c, "已解除" + c.value + "，仍屏蔽" + "、".join(p.hidden))


def privacy(c: Command) -> Result:
    """核对档案授权、行程例外和话题黑名单。"""
    p = require(c)
    return result(
        c,
        ("本次可用" if p.enabled and not c.trip.ignore else "暂停使用")
        + "，自动学习"
        + ("开启" if p.learn else "关闭")
        + "，屏蔽话题："
        + ("、".join(p.hidden) or "无"),
        "read",
    )


def wipe(c: Command) -> Result:
    """清空个人偏好、足迹和笔记并停止学习，保留本次路线。"""
    p = require(c)
    if c.value != "清空记忆":
        raise ValueError("请输入清空记忆。")
    p.entries.clear()
    p.seen.clear()
    p.notes.clear()
    p.learn = False
    return result(c, "已清空长期记忆，自动学习已关。")


def guest(c: Command) -> Result:
    """为本次同行单独补充要求，不影响其他行程。"""
    require(c)
    v = "本次同行：" + split(c.value)[0]
    c.trip.constraints = [
        x for x in c.trip.constraints if not x.startswith("本次同行：")
    ] + [v]
    return result(c, v)


actions = [
    Action(
        Spec(
            key="learning",
            area="档案管理",
            title="管理自动学习授权",
            goal="开启或关闭从新消息提取待确认偏好",
            sample="开启",
        ),
        learning,
    ),
    Action(
        Spec(
            key="cleartrip",
            area="档案管理",
            title="清除本次调整",
            goal="只重置当前行程的推荐、票况和策略，保留长期偏好",
            sample="清除本次",
        ),
        cleartrip,
    ),
    Action(
        Spec(
            key="block",
            area="档案管理",
            title="禁止学习指定话题",
            goal="屏蔽后续自动提取涉及这些词的句子",
            sample="收入、住址",
        ),
        block,
    ),
    Action(
        Spec(
            key="unblock",
            area="档案管理",
            title="解除话题屏蔽",
            goal="恢复指定话题的候选提取，保留其他屏蔽项",
            sample="收入",
        ),
        unblock,
    ),
    Action(
        Spec(
            key="privacy",
            area="档案管理",
            title="检查记忆权限",
            goal="核对档案授权、行程例外和话题黑名单",
            sample="检查",
        ),
        privacy,
    ),
    Action(
        Spec(
            key="wipe",
            area="档案管理",
            title="清空长期记忆",
            goal="清空个人偏好、足迹和笔记并停止学习，保留本次路线",
            sample="清空记忆",
        ),
        wipe,
    ),
    Action(
        Spec(
            key="guest",
            area="档案管理",
            title="本次同行约定",
            goal="为本次同行单独补充要求，不影响其他行程",
            sample="带老人，少走台阶",
        ),
        guest,
    ),
]
