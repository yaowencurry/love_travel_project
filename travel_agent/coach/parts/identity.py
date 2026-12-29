"""本机档案。只对本次传入的副本执行操作，校验完成后才交给页面提交。"""

from ..core import Action, Spec, name, require, result
from ..memory import usable
from ..models import Command, Profile, Result, Trip


def create(c: Command) -> Result:
    """分开保存不同出行者的偏好，首次创建默认不开启自动学习。"""
    label = name(c)
    if label in c.names or len(c.names) >= 20:
        raise ValueError("已有同名档案或已达上限，请选择已有档案。")
    c.profile = Profile(name=label)
    c.trip = Trip()
    return result(c, "已创建 " + label + "，本机保存，自动学习默认关闭。", "create")


def activate(c: Command) -> Result:
    """沿用所选档案的已有资料，当前行程不跨人复制。"""
    label = name(c)
    if label not in c.names:
        raise ValueError("请从本机档案中选择。")
    c.profile = Profile(name=label)
    return result(c, "已切换至" + label, "switch")


def logout(c: Command) -> Result:
    """共用设备暂时退出，保留资料供下次使用。"""
    require(c)
    if c.value != "退出":
        raise ValueError("请输入退出。")
    return result(c, "已退出，此浏览器不再带入该档案偏好。", "close")


def rename(c: Command) -> Result:
    """保留历史偏好和各行程的反馈。"""
    p = require(c)
    label = name(c)
    if label in c.names:
        raise ValueError("名称已使用。")
    p.name = label
    return result(c, "改名为" + label, "rename")


def clone(c: Command) -> Result:
    """为同行者建立独立起点，不复制票况和推荐记录。"""
    p = require(c)
    label = name(c)
    if label in c.names or len(c.names) >= 20:
        raise ValueError("重名或数量已满。")
    c.profile = Profile(name=label, entries=[m for m in p.entries if usable(m)])
    c.trip = Trip()
    return result(c, "已为" + label + "复制可用偏好。", "create")


def erase(c: Command) -> Result:
    """输入当前档案全名才删除该人的偏好与行程反馈。"""
    p = require(c)
    if name(c) != p.name:
        raise ValueError("请核对当前档案全名。")
    return result(c, "已移除" + p.name, "delete")


def pause(c: Command) -> Result:
    """不删除偏好，切换整个档案的记忆使用状态。"""
    p = require(c)
    if c.value not in ("暂停", "恢复"):
        raise ValueError("请填暂停或恢复。")
    p.enabled = c.value == "恢复"
    return result(c, "已" + c.value + "个性化")


def incognito(c: Command) -> Result:
    """仅对这一趟禁用偏好读取与自动学习。"""
    require(c)
    if c.value not in ("跳过", "使用"):
        raise ValueError("请填跳过或使用。")
    c.trip.ignore = c.value == "跳过"
    return result(c, "本次已" + c.value + "长期偏好")


actions = [
    Action(
        Spec(
            key="create",
            area="本机档案",
            title="创建本机档案",
            goal="分开保存不同出行者的偏好，首次创建默认不开启自动学习",
            sample="小满",
        ),
        create,
    ),
    Action(
        Spec(
            key="activate",
            area="本机档案",
            title="切换出行者",
            goal="沿用所选档案的已有资料，当前行程不跨人复制",
            sample="小舟",
        ),
        activate,
    ),
    Action(
        Spec(
            key="logout",
            area="本机档案",
            title="退出本机档案",
            goal="共用设备暂时退出，保留资料供下次使用",
            sample="退出",
        ),
        logout,
    ),
    Action(
        Spec(
            key="rename",
            area="本机档案",
            title="修改档案名",
            goal="保留历史偏好和各行程的反馈",
            sample="小舟同学",
        ),
        rename,
    ),
    Action(
        Spec(
            key="clone",
            area="本机档案",
            title="复制已确认偏好",
            goal="为同行者建立独立起点，不复制票况和推荐记录",
            sample="小满",
        ),
        clone,
    ),
    Action(
        Spec(
            key="erase",
            area="本机档案",
            title="永久移除档案",
            goal="输入当前档案全名才删除该人的偏好与行程反馈",
            sample="小舟",
        ),
        erase,
    ),
    Action(
        Spec(
            key="pause",
            area="本机档案",
            title="暂停并恢复个性化",
            goal="不删除偏好，切换整个档案的记忆使用状态",
            sample="暂停",
        ),
        pause,
    ),
    Action(
        Spec(
            key="incognito",
            area="本机档案",
            title="本次行程跳过记忆",
            goal="仅对这一趟禁用偏好读取与自动学习",
            sample="跳过",
        ),
        incognito,
    ),
]
