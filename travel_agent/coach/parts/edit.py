"""记忆管理。只对本次传入的副本执行操作，校验完成后才交给页面提交。"""

from datetime import date

from ..core import Action, Spec, require, result, split
from ..memory import PRIVATE, get
from ..models import Command, Result


def confirm(c: Command) -> Result:
    """审核原话后才可长期使用。"""
    p = require(c)
    m = get(p, c.value)
    m.confirmed = True
    m.weight = 100
    return result(c, "已确认" + m.text)


def discard(c: Command) -> Result:
    """一次撤销所有待确认提取，保留已确认偏好。"""
    p = require(c)
    if c.value != "放弃候选":
        raise ValueError("请输入放弃候选。")
    n = len(p.entries)
    p.entries = [m for m in p.entries if m.confirmed]
    return result(c, f"已放弃{n - len(p.entries)}条")


def forget(c: Command) -> Result:
    """按名称永久删除单条记忆。"""
    p = require(c)
    p.entries.remove(get(p, c.value))
    return result(c, "已忘记" + c.value)


def disable(c: Command) -> Result:
    """暂时不再用于规划，仍保留原始内容。"""
    p = require(c)
    get(p, c.value).enabled = False
    return result(c, "已停用" + c.value)


def enable(c: Command) -> Result:
    """仅恢复选中项，过期记录仍需续期。"""
    p = require(c)
    get(p, c.value).enabled = True
    return result(c, "已恢复" + c.value)


def importance(c: Command) -> Result:
    """偏好冲突时优先高分项，范围一至一百。"""
    p = require(c)
    k, v = split(c.value, 2)
    if not 1 <= int(v) <= 100:
        raise ValueError("请输入 1 至 100。")
    get(p, k).weight = int(v)
    return result(c, k + "优先级 " + v)


def why(c: Command) -> Result:
    """让规划同时考虑偏好背后的原因。"""
    p = require(c)
    k, v = split(c.value, 2)
    if PRIVATE.search(v):
        raise ValueError("请移除敏感信息。")
    get(p, k).reason = v
    return result(c, "原因已保存：" + v)


def retitle(c: Command) -> Result:
    """改名时保留原始来源、期限和权重。"""
    p = require(c)
    k, v = split(c.value, 2)
    m = get(p, k)
    if any(t.key == v and t.scope == m.scope for t in p.entries):
        raise ValueError("名称已使用。")
    m.key = v
    return result(c, "已改为" + v)


def move(c: Command) -> Result:
    """把通用偏好限定到特定城市或旅伴。"""
    p = require(c)
    k, v = split(c.value, 2)
    m = get(p, k)
    if any(t.key == m.key and t.scope == v for t in p.entries):
        raise ValueError("目标已有同名偏好。")
    m.scope = v
    return result(c, "仅用于" + v)


def extend(c: Command) -> Result:
    """按日期续期或输入长期取消期限。"""
    p = require(c)
    k, v = split(c.value, 2)
    get(p, k).until = None if v == "长期" else date.fromisoformat(v)
    return result(c, "有效至" + v)


actions = [
    Action(
        Spec(
            key="confirm",
            area="记忆管理",
            title="确认学习候选",
            goal="审核原话后才可长期使用",
            sample="候选1",
        ),
        confirm,
    ),
    Action(
        Spec(
            key="discard",
            area="记忆管理",
            title="放弃未确认学习",
            goal="一次撤销所有待确认提取，保留已确认偏好",
            sample="放弃候选",
        ),
        discard,
    ),
    Action(
        Spec(
            key="forget",
            area="记忆管理",
            title="忘记指定偏好",
            goal="按名称永久删除单条记忆",
            sample="兴趣",
        ),
        forget,
    ),
    Action(
        Spec(
            key="disable",
            area="记忆管理",
            title="停用指定偏好",
            goal="暂时不再用于规划，仍保留原始内容",
            sample="兴趣",
        ),
        disable,
    ),
    Action(
        Spec(
            key="enable",
            area="记忆管理",
            title="恢复停用偏好",
            goal="仅恢复选中项，过期记录仍需续期",
            sample="兴趣",
        ),
        enable,
    ),
    Action(
        Spec(
            key="importance",
            area="记忆管理",
            title="调整偏好优先级",
            goal="偏好冲突时优先高分项，范围一至一百",
            sample="兴趣|85",
        ),
        importance,
    ),
    Action(
        Spec(
            key="why",
            area="记忆管理",
            title="注明偏好原因",
            goal="让规划同时考虑偏好背后的原因",
            sample="兴趣|想了解当地建筑",
        ),
        why,
    ),
    Action(
        Spec(
            key="retitle",
            area="记忆管理",
            title="重命名记忆",
            goal="改名时保留原始来源、期限和权重",
            sample="兴趣|主题",
        ),
        retitle,
    ),
    Action(
        Spec(
            key="move",
            area="记忆管理",
            title="调整适用范围",
            goal="把通用偏好限定到特定城市或旅伴",
            sample="兴趣|西安",
        ),
        move,
    ),
    Action(
        Spec(
            key="extend",
            area="记忆管理",
            title="调整到期日",
            goal="按日期续期或输入长期取消期限",
            sample="兴趣|2030-01-01",
        ),
        extend,
    ),
]
