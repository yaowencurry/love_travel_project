"""住宿体验。只对已查到的候选执行，不会触发下单或重新联网。"""

from ..compare import Board, number, registry


def detail_scores(b: Board):
    """拆出清洁、服务、位置和设施评分。"""
    b.show(
        lambda o: " · ".join(
            label + " " + str(o.subs.get(k, "未公布"))
            for label, k in [
                ("清洁", "CLEANLINESS"),
                ("服务", "SERVICE"),
                ("位置", "LOCATION"),
                ("设施", "FACILITY"),
            ]
        )
    )


def weakest(b: Board):
    """找出每家住客评分最低的维度，不让总分掩盖短板。"""
    names = {
        "CLEANLINESS": "清洁",
        "SERVICE": "服务",
        "LOCATION": "位置",
        "FACILITY": "设施",
    }
    b.show(
        lambda o: (
            "薄弱项 "
            + "、".join(
                names.get(k, k) for k, v in o.subs.items() if v == min(o.subs.values())
            )
            if o.subs
            else "没有分项"
        )
    )


def balanced(b: Board):
    """清洁、服务、位置、设施均需达到设定分数。"""
    floor = number(b.v, 0, 5)
    b.keep(
        lambda o: all(
            o.subs.get(k, -1) >= floor
            for k in ["LOCATION", "CLEANLINESS", "SERVICE", "FACILITY"]
        )
    )
    b.show(lambda o: f"最低分 {min(o.subs.values())}")


def priority(b: Board):
    """按清洁、服务、设施或位置指定主排序，低价打破平局。"""
    key = (
        {
            "清洁": "CLEANLINESS",
            "服务": "SERVICE",
            "设施": "FACILITY",
            "位置": "LOCATION",
        }[b.v]
        if b.v in ("清洁", "服务", "设施", "位置")
        else None
    )
    if not key:
        raise ValueError("请填清洁、服务、设施或位置。")
    b.rank(lambda o: o.total)
    b.rank(lambda o: o.subs.get(key), True)
    b.show(lambda o: "按" + b.v + "优先 · " + str(o.subs.get(key, "未公布")))


def trusted_score(b: Board):
    """用全页均值和指定等效样本量平滑小样本评分。"""
    n = number(b.v, 1)
    scores = [o.score for o in b.rows if o.score is not None]
    if not scores:
        raise ValueError("当前没有可用评分。")
    avg = sum(scores) / len(scores)
    adjust = lambda o: (
        (o.score * o.reviews + avg * n) / (o.reviews + n)
        if o.score is not None and o.reviews
        else None
    )
    b.rank(adjust, True)
    b.show(
        lambda o: (
            f"估算平滑分 {adjust(o):.3f}，先验均值 {avg:.2f}"
            if adjust(o)
            else "评论量未知"
        )
    )


def labels(b: Board):
    """查看平台原始中文权益及榜单标签，未标明的项目留空。"""
    b.show(
        lambda o: (
            "平台标签：" + "、".join(t for t in o.labels if not t.isascii())
            if any(not t.isascii() for t in o.labels)
            else "待核实权益"
        )
    )


def new_open(b: Board):
    """按新开业标记找新店，提醒确认装修时间。"""
    b.keep(lambda o: any(k in t for t in o.labels for k in ("NEWOPEN", "新开", "新開")))
    b.show(lambda o: "新店标记，开业与装修时间待核实")


def match_quality(b: Board):
    """只看相同或更低价格下找不到更高评分的方案。"""
    rows = [o for o in b.priced() if o.score is not None]
    b.rows = [
        o
        for o in rows
        if not any(
            a.total <= o.total
            and a.score >= o.score
            and (a.total < o.total or a.score > o.score)
            for a in rows
        )
    ]
    b.say("以下候选在本页价格与评分均有竞争力，不含缺失项")


def service_gap(b: Board):
    """查找服务更好但硬件较弱的备选并标出差值。"""
    gap = number(b.v, 0, 5)
    diff = lambda o: round(o.subs.get("SERVICE", -6) - o.subs.get("FACILITY", 6), 2)
    b.keep(lambda o: diff(o) >= gap)
    b.show(lambda o: f"服务高出设施 {diff(o):g} 分")


def headline(b: Board):
    """先按评论数，再按总分排列，公开样本量。"""
    b.rank(lambda o: o.score, True)
    b.rank(lambda o: o.reviews, True)
    b.show(lambda o: f"{o.reviews} 份评价" if o.reviews is not None else "评论数未知")


bind = registry("住宿体验", ["hotel"])
rules = [
    bind(
        "detail_scores",
        "查看体验分项",
        "拆出清洁、服务、位置和设施评分",
        "",
        detail_scores,
    ),
    bind(
        "weakest",
        "检查最弱体验",
        "找出每家住客评分最低的维度，不让总分掩盖短板",
        "",
        weakest,
    ),
    bind(
        "balanced",
        "筛选均衡酒店",
        "清洁、服务、位置、设施均需达到设定分数",
        "4.7",
        balanced,
    ),
    bind(
        "priority",
        "指定偏重体验",
        "按清洁、服务、设施或位置指定主排序，低价打破平局",
        "清洁",
        priority,
    ),
    bind(
        "trusted_score",
        "按评论量修正评分",
        "用全页均值和指定等效样本量平滑小样本评分",
        "500",
        trusted_score,
    ),
    bind(
        "labels",
        "核对酒店权益",
        "查看平台原始中文权益及榜单标签，未标明的项目留空",
        "",
        labels,
    ),
    bind(
        "new_open", "筛选新开酒店", "按新开业标记找新店，提醒确认装修时间", "", new_open
    ),
    bind(
        "match_quality",
        "比较高分和低价冲突",
        "只看相同或更低价格下找不到更高评分的方案",
        "",
        match_quality,
    ),
    bind(
        "service_gap",
        "识别服务与硬件差距",
        "查找服务更好但硬件较弱的备选并标出差值",
        "0.1",
        service_gap,
    ),
    bind(
        "headline", "口碑证据排序", "先按评论数，再按总分排列，公开样本量", "", headline
    ),
]
