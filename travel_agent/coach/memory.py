"""长期偏好归档。只采纳用户明确表达的事实，作用域、授权和有效期在每次召回时重新检查。"""

import re
from datetime import date

from .core import require, result
from .models import Command, Memory, Profile, Result

# 不向自动学习和手动保存开放联系方式、证件及凭证字段。
PRIVATE = re.compile(r"身份证|护照|病历|密码|密钥|手机号|银行卡|电话|sk-|令牌|住址|@|\d{11}")
PREFERENCE = re.compile(
    r"(?:我|平时|一直|通常|一般|以后|请记住|喜欢|偏爱|不吃|预算|每次).{0,32}(?:喜欢|偏爱|讨厌|不吃|避开|预算|习惯|倾向|偏好|想住|爱去)|^(?:喜欢|偏爱|不吃|预算|讨厌|避开)"
)


def usable(m: Memory) -> bool:
    """截止日当天仍可用，候选、暂停和失效的资料不参与推荐。"""
    return m.confirmed and m.enabled and (not m.until or m.until >= date.today())


def get(p: Profile, key: str) -> Memory:
    """允许输入「范围/名称」定位重名偏好，不能误改其他范围。"""
    matches = [m for m in p.entries if key in (m.key, m.scope + "/" + m.key)]
    if len(matches) != 1:
        raise ValueError("没有唯一匹配，请填写范围/名称。")
    return matches[0]


def put(
    c: Command,
    key: str,
    text: str,
    scope: str = "通用",
    *,
    confirmed: bool = True,
    source: str = "主动保存",
    until: date | None = None,
    reason: str = "",
) -> Memory:
    """同一范围内同名记录原位更新。自动候选不能覆盖已确认偏好。"""
    p = require(c)
    if not key or not text or PRIVATE.search(key + text + scope + reason):
        raise ValueError("请只填写旅行偏好，移除联系方式、证件或凭证。")
    old = next((m for m in p.entries if (m.key, m.scope) == (key, scope)), None)
    if old and not confirmed:
        if old.text == text:
            old.count += 1
        return old
    item = Memory(
        key=key,
        text=text,
        scope=scope,
        source=source,
        confirmed=confirmed,
        weight=100 if confirmed else 50,
        until=until,
        reason=reason,
    )
    if old:
        p.entries[p.entries.index(old)] = item
    else:
        p.entries.append(item)
    return item


def learn(c: Command, explicit: bool = False) -> list[str]:
    """按句提取。单次预算、他人偏好、疑问句都不自动写成个人常态。"""
    p = require(c)
    if not p.enabled or c.trip.ignore or not (explicit or p.learn):
        return []
    found = []
    for sentence in re.split(r"[。！!，,；;\n]", c.value):
        s = sentence.strip()
        if not 2 <= len(s) <= 100 or PRIVATE.search(s) or any(x in s for x in p.hidden):
            continue
        if re.search(
            "这次|本次|今天|明天|这趟|同行|本趟|仅限|临时|别保存|不要保存|朋友|孩子|[?？]|不要记|别记|忘记", s
        ):
            continue
        # 单独出现的金额不能作为日常预算；必须同时有长期语境。
        if re.search(r"预算|\d+元", s) and not re.search("每次|一贯|通常|平时|长期|一般|以后", s):
            continue
        if not PREFERENCE.search(s) or len(p.entries) >= 100:
            continue
        key = "候选" + str(len(p.entries) + 1)
        old = next((m for m in p.entries if m.text == s), None)
        if old:
            old.count += 1
        else:
            while any(m.key == key for m in p.entries):
                key += "新"
            put(c, key, s, confirmed=False, source="用户原话")
            found.append(key)
    return found


def remember_quotes(c: Command, quotes: list[str], explicit: bool) -> list[str]:
    """模型选择偏好，服务端限制授权、敏感数据、原文出处、候选状态和保存上限。"""
    p = require(c)
    if not p.enabled or c.trip.ignore or not (explicit or p.learn) or PRIVATE.search(c.value):
        return []
    found = []
    for text in dict.fromkeys(quotes):
        if not 2 <= len(text) <= 100 or text not in c.value or any(x in text for x in p.hidden):
            continue
        if len(p.entries) >= 100 or any(m.text == text for m in p.entries):
            continue
        key = "候选" + str(len(p.entries) + 1)
        while any(m.key == key for m in p.entries):
            key += "新"
        put(c, key, text, confirmed=False, source="用户原话")
        found.append(key)
    return found


def recall(c: Command, *, semantic: bool = False) -> list[Memory]:
    """优先保留当前范围和高权重。当前消息中的临时条件覆盖同类长期条件。"""
    if c.trip.ignore or not c.profile.enabled:
        return []
    context = c.value + " ".join(c.trip.constraints + [c.trip.origin])

    def matches(m: Memory) -> bool:
        if not usable(m) or (m.scope != "通用" and m.scope not in context):
            return False
        if any(x.startswith("本次" + m.key + "改为") for x in c.trip.constraints):
            return False
        # “预算”是档案表单保存的固定字段。对话只采用本轮模型核过的上限，不注入过往金额。
        if semantic:
            return m.key != "预算"
        return not (
            "预算" in m.key + m.text and re.search(r"预算.{0,10}\d|\d+元以内", c.value)
        )

    return sorted(
        filter(matches, c.profile.entries),
        key=lambda m: (m.scope != "通用", m.weight, m.updated, m.count),
        reverse=True,
    )[:20]


def save(c: Command, label: str, text: str) -> Result:
    """保存新的结构化偏好，回显用于核对的口径。"""
    put(c, label, text)
    return result(c, "已记住" + label + "：" + text)
