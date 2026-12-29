"""记忆维护。只对本次传入的副本执行操作，校验完成后才交给页面提交。"""

from datetime import date

from ..core import Action, Spec, require, result, split
from ..memory import get, usable
from ..models import Command, Result


def clean(c: Command) -> Result:
    """仅删除截止日在今天以前的偏好。"""
    p = require(c)
    if c.value != "清理过期":
        raise ValueError("请输入清理过期。")
    n = len(p.entries)
    p.entries = [m for m in p.entries if not m.until or m.until >= date.today()]
    return result(c, f"清理{n - len(p.entries)}条")


def erase_scope(c: Command) -> Result:
    """一次清除某座城市的记忆，不清除通用偏好。"""
    p = require(c)
    n = len(p.entries)
    p.entries = [m for m in p.entries if m.scope != c.value]
    return result(c, f"已忘记{c.value}的{n - len(p.entries)}条偏好")


def revisit(c: Command) -> Result:
    """撤销指定足迹的降权。"""
    p = require(c)
    p.seen.remove(c.value)
    return result(c, c.value + "可重新推荐")


def find(c: Command) -> Result:
    """按关键词查询名称、正文和备注。"""
    p = require(c)
    return result(
        c,
        "\n".join(
            m.key + " · " + m.text
            for m in p.entries
            if c.value in m.key + m.text + m.reason
        )
        or "未匹配",
        "read",
    )


def provenance(c: Command) -> Result:
    """查看记录日期、出现次数和确认状态。"""
    p = require(c)
    m = get(p, c.value)
    return result(
        c,
        f"{m.source} · {m.updated} · 出现{m.count}次 · "
        + ("已确认" if m.confirmed else "待确认"),
        "read",
    )


def merge(c: Command) -> Result:
    """相同内容和范围合并次数，保留第一条设置。"""
    p = require(c)
    k, v = split(c.value, 2)
    a, b = get(p, k), get(p, v)
    if a is b or a.text != b.text or a.scope != b.scope:
        raise ValueError("需选择两条同范围且内容一致的偏好。")
    a.count += b.count
    p.entries.remove(b)
    return result(c, f"合并后{a.count}次")


def review_pending(c: Command) -> Result:
    """只列出尚未确认的原话和名称。"""
    p = require(c)
    return result(
        c,
        "\n".join(m.key + " " + m.text for m in p.entries if not m.confirmed)
        or "没有候选",
        "read",
    )


def export_text(c: Command) -> Result:
    """生成可复制的通用偏好，不带来源、候选和行程。"""
    p = require(c)
    return result(
        c,
        "；".join(
            m.key + "|" + m.text for m in p.entries if usable(m) and m.scope == "通用"
        )
        or "没有可导出的偏好",
        "read",
    )


def stale(c: Command) -> Result:
    """区分停用、待确认、到期和可用状态。"""
    p = require(c)
    m = get(p, c.value)
    return result(
        c,
        "手动停用"
        if not m.enabled
        else "待确认"
        if not m.confirmed
        else "已到期"
        if not usable(m)
        else "已启用，范围：" + m.scope,
        "read",
    )


def trim(c: Command) -> Result:
    """清除涉及指定地点的内容，需重复输入关键词。"""
    p = require(c)
    k, v = split(c.value, 2)
    if k != v:
        raise ValueError("请重复关键词确认。")
    n = len(p.entries)
    p.entries = [m for m in p.entries if k not in m.text + m.scope + m.key + m.reason]
    return result(c, f"已移除{n - len(p.entries)}条")


actions = [
    Action(
        Spec(
            key="clean",
            area="记忆维护",
            title="清除到期记录",
            goal="仅删除截止日在今天以前的偏好",
            sample="清理过期",
        ),
        clean,
    ),
    Action(
        Spec(
            key="erase_scope",
            area="记忆维护",
            title="忘记整个范围",
            goal="一次清除某座城市的记忆，不清除通用偏好",
            sample="北京",
        ),
        erase_scope,
    ),
    Action(
        Spec(
            key="revisit",
            area="记忆维护",
            title="允许故地重游",
            goal="撤销指定足迹的降权",
            sample="故宫",
        ),
        revisit,
    ),
    Action(
        Spec(
            key="find",
            area="记忆维护",
            title="查找记忆内容",
            goal="按关键词查询名称、正文和备注",
            sample="历史",
        ),
        find,
    ),
    Action(
        Spec(
            key="provenance",
            area="记忆维护",
            title="查看偏好来源",
            goal="查看记录日期、出现次数和确认状态",
            sample="候选1",
        ),
        provenance,
    ),
    Action(
        Spec(
            key="merge",
            area="记忆维护",
            title="合并同义记录",
            goal="相同内容和范围合并次数，保留第一条设置",
            sample="兴趣|主题",
        ),
        merge,
    ),
    Action(
        Spec(
            key="review_pending",
            area="记忆维护",
            title="集中审核候选",
            goal="只列出尚未确认的原话和名称",
            sample="待确认",
        ),
        review_pending,
    ),
    Action(
        Spec(
            key="export_text",
            area="记忆维护",
            title="生成偏好交接文本",
            goal="生成可复制的通用偏好，不带来源、候选和行程",
            sample="导出",
        ),
        export_text,
    ),
    Action(
        Spec(
            key="stale",
            area="记忆维护",
            title="排查失效原因",
            goal="区分停用、待确认、到期和可用状态",
            sample="兴趣",
        ),
        stale,
    ),
    Action(
        Spec(
            key="trim",
            area="记忆维护",
            title="按词清除记忆",
            goal="清除涉及指定地点的内容，需重复输入关键词",
            sample="历史|历史",
        ),
        trim,
    ),
]
