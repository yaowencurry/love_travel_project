"""召回规则。只对本次传入的副本执行操作，校验完成后才交给页面提交。"""

from ..core import Action, Spec, require, result, split, terms
from ..memory import get, recall, usable
from ..models import Command, Result


def preview(c: Command) -> Result:
    """输入模拟需求查看会采用哪些偏好。"""
    require(c)
    return result(
        c, "\n".join(m.key + "：" + m.text for m in recall(c)) or "无适用记忆", "read"
    )


def exception(c: Command) -> Result:
    """仅本次覆盖指定记忆，保留长期设置。"""
    p = require(c)
    k, v = split(c.value, 2)
    m = get(p, k)
    tag = "本次" + m.key + "改为"
    c.trip.constraints = [x for x in c.trip.constraints if not x.startswith(tag)] + [
        tag + v
    ]
    return result(c, tag + v)


def gaps(c: Command) -> Result:
    """根据本次可用偏好找出预算、兴趣和节奏空缺。"""
    require(c)
    keys = [m.key for m in recall(c)]
    return result(
        c,
        "可补充：" + "、".join(k for k in ("预算", "兴趣", "节奏") if k not in keys),
        "read",
    )


def overlap(c: Command) -> Result:
    """对照旅伴意向列出共同兴趣，其他档案无需上传。"""
    require(c)
    return result(
        c,
        "共同兴趣："
        + "、".join(x for x in terms(c.value) if any(x in m.text for m in recall(c))),
        "read",
    )


def pin_memory(c: Command) -> Result:
    """将软偏好明确升为当前行程的约束。"""
    p = require(c)
    m = get(p, c.value)
    if not usable(m):
        raise ValueError("请先确认且启用这条偏好。")
    v = "本次必须满足" + m.key + "：" + m.text
    c.trip.constraints = list(dict.fromkeys(c.trip.constraints + [v]))
    return result(c, v)


actions = [
    Action(
        Spec(
            key="preview",
            area="召回规则",
            title="预览下次召回",
            goal="输入模拟需求查看会采用哪些偏好",
            sample="去北京玩",
        ),
        preview,
    ),
    Action(
        Spec(
            key="exception",
            area="召回规则",
            title="临时替代偏好",
            goal="仅本次覆盖指定记忆，保留长期设置",
            sample="兴趣|徒步",
        ),
        exception,
    ),
    Action(
        Spec(
            key="gaps",
            area="召回规则",
            title="列出规划缺项",
            goal="根据本次可用偏好找出预算、兴趣和节奏空缺",
            sample="去杭州",
        ),
        gaps,
    ),
    Action(
        Spec(
            key="overlap",
            area="召回规则",
            title="核对同行共同偏好",
            goal="对照旅伴意向列出共同兴趣，其他档案无需上传",
            sample="历史文化、摄影",
        ),
        overlap,
    ),
    Action(
        Spec(
            key="pin_memory",
            area="召回规则",
            title="把偏好固定为本次要求",
            goal="将软偏好明确升为当前行程的约束",
            sample="兴趣",
        ),
        pin_memory,
    ),
]
