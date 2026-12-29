"""证据核验。规则仅在有相应输入证据时参与规划。"""

from __future__ import annotations

import re
from datetime import date
from urllib.parse import urlsplit

from .core import Area, Context, Rule, clock, minute


def ticket_source(c: Context) -> str | None:
    """量化报价偏差并保留待核验的官方口径。"""
    blog = c.number(r"笔记(?:说)?门票(\d{1,7})(?![\d.])元")
    official = c.number(r"官网门票(\d{1,7})(?![\d.])元")
    if not (blog is not None and official is not None):
        return None
    if blog != official:
        return f"两个报价相差 {abs(blog - official)} 元，先按你提供的官网价 {official} 元估算。核对适用日期和票种。"


def stale(c: Context) -> str | None:
    """按旅行日期和用户给的资料期限计算过期天数。"""
    post_match = c.last(r"发帖(\d{4}-\d\d-\d\d)")
    trip_match = c.last(r"出发(\d{4}-\d\d-\d\d)")
    age = c.number(r"资料有效(\d{1,7})(?![\d.])天")
    if not (post_match and trip_match and age):
        return None
    post = post_match[0]
    trip = trip_match[0]
    gap = (date.fromisoformat(trip) - date.fromisoformat(post)).days
    if gap > age:
        return f"出行时笔记已发布 {gap} 天，超出期限 {gap - age} 天。仅保留景观灵感，重新确认动线和价格。"


def closed_conflict(c: Context) -> str | None:
    """用两份闭馆描述识别要绕开的日期。"""
    post_match = c.last(r"攻略(?:说)?(周[一二三四五六日])闭馆")
    official_match = c.last(r"公告(周[一二三四五六日])闭馆")
    if not (post_match and official_match):
        return None
    post = post_match[0]
    official = official_match[0]
    if post != official:
        return f"优先避开{official}，{post}也保留可替换安排。出发前查当期公告和节假日例外。"


def duration_span(c: Context) -> str | None:
    """合并多篇攻略的游览耗时并给出中间值与保守值。"""
    values_match = c.last(r"(?:游览耗时样本|参考时长)([0-9、]+)分钟")
    if not (values_match):
        return None
    values = values_match[0]
    from statistics import median

    times = [int(s) for s in values.split("、") if s]
    if len(times) > 1:
        return f"建议停留中位 {median(times):g} 分钟，赶车时按 {max(times)} 分钟留时间，最短记录为 {min(times)} 分钟。"


def queue_bias(c: Context) -> str | None:
    """识别错用工作日经验导致周末缓冲不足。"""
    normal = c.number(r"工作日排队(\d{1,7})(?![\d.])分钟")
    weekend = c.number(r"周末排队(\d{1,7})(?![\d.])分钟")
    going_match = c.last(r"周末(?:出行|去|游)")
    if not (normal and weekend and going_match):
        return None
    if weekend > normal:
        return f"按周末样本多留 {weekend - normal} 分钟。若要赶预约，提前到达或改为非高峰。"


def source_domains(c: Context) -> str | None:
    """统计分享网页的独立域名数并提示同站重复。"""
    urls = re.findall(r"https?://[^\s,，。]+", c.text)
    hosts = {urlsplit(url).hostname for url in urls if urlsplit(url).hostname}
    if len(urls) > 1 and hosts:
        return f"{len(urls)} 个链接来自 {len(hosts)} 个主机。域名不同不代表内容独立，尚未读取正文。"


def min_sources(c: Context) -> str | None:
    """根据要求和已读篇数明确还缺多少篇可核对资料。"""
    need = c.number(r"至少参考(\d{1,7})(?![\d.])篇")
    have = c.number(r"已读(\d{1,7})(?![\d.])篇")
    if not (need and have is not None):
        return None
    if need > have:
        return f"按你提供的数量还缺 {need - have} 篇。未读候选不能作为佐证，保留不确定项。"


def reconcile(c: Context) -> str | None:
    """多来源开放时间不一致时选取较保守的共同窗口。"""
    a_match = c.last(r"笔记(\d{1,2}:\d\d)-")
    b_match = c.last(r"笔记\d{1,2}:\d\d-(\d{1,2}:\d\d)")
    x_match = c.last(r"公告(\d{1,2}:\d\d)-")
    y_match = c.last(r"公告\d{1,2}:\d\d-(\d{1,2}:\d\d)")
    if not (a_match and b_match and x_match and y_match):
        return None
    a = minute(a_match[0])
    b = minute(b_match[0])
    x = minute(x_match[0])
    y = minute(y_match[0])
    if a < b and x < y:
        if max(a, x) >= min(b, y):
            return "两份资料没有共同窗口，先不锁定预约。"
        return f"共同窗口 {clock(max(a, x))} 至 {clock(min(b, y))}。优先复查官方最新通知。"


def sponsored(c: Context) -> str | None:
    """估算推荐池中明确标为合作的比例。"""
    count = c.number(r"共看了(\d{1,7})(?![\d.])篇")
    ads = c.number(r"(?:合作|广告)(\d{1,7})(?![\d.])篇")
    if not (count and ads is not None):
        return None
    if ads <= count:
        return f"标注合作的内容占 {ads / count:.0%}，余下 {count - ads} 篇也须核实。以非商业来源补充评价。"


def paste_comparison(c: Context) -> str | None:
    """粘贴两份景点清单后提炼共同候选和独有选择。"""
    a_match = c.last(r"攻略甲[: ]+([一-龥、]+)")
    b_match = c.last(r"攻略乙[: ]+([一-龥、]+)")
    if not (a_match and b_match):
        return None
    a = a_match[0]
    b = b_match[0]
    left, right = set(a.split("、")), set(b.split("、"))
    shared = "、".join(sorted(left & right)) or "无"
    unique = "、".join(sorted(left.symmetric_difference(right))) or "无"
    return f"共同推荐 {shared}，单方推荐 {unique}。先核对共同项，独有项按兴趣挑选。"


area = Area(
    "证据核验",
    (
        Rule("官方与游记票价分歧", ticket_source, "warning", "笔记说门票80元，官网门票60元"),
        Rule("游记时效判断", stale, "warning", "发帖2025-04-02，出发2026-04-02，资料有效30天"),
        Rule("闭馆信息冲突", closed_conflict, "warning", "攻略说周一闭馆，公告周二闭馆"),
        Rule("停留时间取值范围", duration_span, "suggestion", "游览耗时样本60、150、90分钟"),
        Rule("工作日与周末排队修正", queue_bias, "warning", "周末出行，工作日排队10分钟，周末排队55分钟"),
        Rule(
            "来源集中度",
            source_domains,
            "source",
            "https://example.com/1 https://example.com/2 https://demo.org/post",
        ),
        Rule("最低证据缺口", min_sources, "warning", "至少参考5篇，已读2篇"),
        Rule("开放时段求交", reconcile, "suggestion", "笔记09:00-18:00，公告10:00-17:00"),
        Rule("商业内容占比", sponsored, "source", "共看了8篇，其中合作6篇"),
        Rule(
            "提取多份攻略交集", paste_comparison, "suggestion", "攻略甲：龙井村、九溪，攻略乙：九溪、灵隐寺"
        ),
    ),
)
