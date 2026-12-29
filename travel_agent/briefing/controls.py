"""笔记筛选。规则仅在有相应输入证据时参与规划。"""

from __future__ import annotations

import re

from ..agent_models import XhsNoteExample
from .core import Area, Context, Rule


def select_notes(c: Context, notes: list[XhsNoteExample]) -> list[XhsNoteExample]:
    """仅在已读资料中按用户明确的条件筛选，不改变原文或扩大查询范围。"""
    c = Context(tuple(c.text.rsplit("清空笔记筛选", 1)[-1].splitlines()))
    result = [n for n in notes if n.excerpt and n.excerpt.strip()]
    if match := c.last(r"正文必须含([一-龥]{1,18})"):
        result = [n for n in result if match[0] in (n.excerpt or "")]
    if match := c.last(r"过滤含([一-龥]{1,18})的笔记"):
        result = [n for n in result if match[0] not in n.title + (n.excerpt or "")]
    if minimum := c.number(r"笔记至少(\d{1,7})字"):
        result = [n for n in result if len("".join((n.excerpt or "").split())) >= minimum]
    if c.last(r"同作者只留一篇|每位作者一篇"):
        seen = set()
        distinct = []
        for note in result:
            if note.author and note.author in seen:
                continue
            distinct.append(note)
            if note.author:
                seen.add(note.author)
        result = distinct
    if c.last(r"只看有署名的笔记"):
        result = [n for n in result if n.author and n.author.strip()]
    if c.last(r"笔记只看有价格的"):
        result = [n for n in result if re.search(r"¥\s*\d|￥\s*\d|\d\s*元", n.excerpt or "")]
    if c.last(r"只看标明时刻的笔记"):
        result = [
            n for n in result if re.search(r"(?<!\d)(?:[01]?\d|2[0-3])[:：][0-5]\d(?!\d)", n.excerpt or "")
        ]
    if c.last(r"避坑优先|优先看避坑"):
        result.sort(
            key=lambda n: not re.search(r"排队|踩雷|停运|绕路|闭馆|避坑", n.title + (n.excerpt or ""))
        )
    if c.last(r"只要可回溯笔记"):
        from ..note_queries import NOTE_LINK

        result = [n for n in result if n.note_id and NOTE_LINK.fullmatch(n.url)]

    return result


def must_text(c: Context) -> str | None:
    """限定正文必须出现的词，排除只有标题命中的笔记。"""
    word_match = c.last(r"正文必须含([一-龥]{1,18})")
    if not (word_match):
        return None
    word = word_match[0]
    return f"只保留正文含 {word} 的笔记。标题不能替代正文。"


def reject_text(c: Context) -> str | None:
    """在标题和正文中过滤用户指定的推广词。"""
    word_match = c.last(r"过滤含([一-龥]{1,18})的笔记")
    if not (word_match):
        return None
    word = word_match[0]
    return f"排除含 {word} 的标题或正文。这不能保证其余内容没有推广。"


def min_size(c: Context) -> str | None:
    """过滤有效字数不足的笔记，降低仅有标签的干扰。"""
    size = c.number(r"笔记至少(\d{1,7})(?![\d.])字")
    if not (size):
        return None
    return f"去掉空白后少于 {size} 字的正文不作为依据。"


def independent_writer(c: Context) -> str | None:
    """合并同作者重复推荐，未知作者不强行合并。"""
    writers_match = c.last(r"同作者只留一篇|每位作者一篇")
    if not (writers_match):
        return None
    return f"已知同作者仅保留首篇。匿名内容单独保留，不能视为不同作者。"


def identified(c: Context) -> str | None:
    """只接受可追溯作者署名的笔记。"""
    known_match = c.last(r"只看有署名的笔记")
    if not (known_match):
        return None
    return f"去除缺少作者署名的笔记。渠道未提供作者时可能无可用来源。"


def numeric(c: Context) -> str | None:
    """只把正文提到具体人民币金额的资料交给预算规划。"""
    price_match = c.last(r"笔记只看有价格的")
    if not (price_match):
        return None
    return f"保留含具体金额的笔记作为预算线索，不能当实时价格。"


def schedule_source(c: Context) -> str | None:
    """查询交通和营业信息时优先过滤掉没有具体时刻的泛攻略。"""
    schedule_match = c.last(r"只看标明时刻的笔记")
    if not (schedule_match):
        return None
    return f"只保留正文写有具体时刻的攻略，需另核是否属于出行日。"


def negatives(c: Context) -> str | None:
    """检索候选中主动优先呈现负面经历，供规划规避风险。"""
    order_match = c.last(r"避坑优先|优先看避坑")
    if not (order_match):
        return None
    return f"让含排队、踩雷、停运等避坑信息排在前面。正面资料仍保留。"


def verified_id(c: Context) -> str | None:
    """需要逐段引用时优先使用有笔记标识和有效出处的正文。"""
    id_match = c.last(r"只要可回溯笔记")
    if not (id_match):
        return None
    return f"只保留同时有笔记编号和小红书原文地址的材料。可访问性仍需验证。"


def reset_filter(c: Context) -> str | None:
    """用户换关注点后解除前面设置的正文和作者过滤条件。"""
    reset_match = c.last(r"清空笔记筛选")
    if not (reset_match):
        return None
    return f"恢复全部已读正文的候选资格，不改变联网授权或解除来源限制。"


area = Area(
    "笔记筛选",
    (
        Rule("正文必含词", must_text, "source", "正文必须含停车"),
        Rule("排除推广线索", reject_text, "source", "过滤含团购的笔记"),
        Rule("短文门槛", min_size, "source", "笔记至少8字"),
        Rule("同一作者限一篇", independent_writer, "source", "同作者只留一篇"),
        Rule("拒收匿名材料", identified, "source", "只看有署名的笔记"),
        Rule("提取有金额依据的笔记", numeric, "source", "笔记只看有价格的"),
        Rule("筛选有时刻的攻略", schedule_source, "source", "只看标明时刻的笔记"),
        Rule("避坑反馈优先", negatives, "source", "避坑优先"),
        Rule("仅保留可定位原文", verified_id, "source", "只要可回溯笔记"),
        Rule("清空资料筛选", reset_filter, "source", "清空笔记筛选"),
    ),
)
