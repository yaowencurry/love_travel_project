"""本机偏好与选择。只对已查到的候选执行，不会触发下单或重新联网。"""

import re

from ..compare import Board, amount, money, number, registry


def wanted(b: Board):
    """只解析前端允许的少量标签，不从任意偏好文本推断价格或取消条款。"""
    names = {"cancel": "免费取消", "new": "新开业", "lake": "西湖", "rating": "高评分"}
    tags = [v for v in b.r.preferences if v in names]
    if not tags:
        raise ValueError("请启用含免费取消、新开业、西湖或高评分标签的住宿偏好。")
    return {key: names[key] for key in tags}


def matches(o, key):
    text = o.title + " " + o.address + " " + " ".join(o.labels)
    return {
        "cancel": bool(re.search("免費取消|免费取消", text)),
        "new": bool(re.search("新开业|NEWOPEN", text)),
        "lake": "西湖" in text,
        "rating": (o.score or 0) >= 4.7,
    }[key]


def cap(b: Board):
    for tag in b.r.preferences:
        if re.fullmatch("cap-[0-9]{1,8}", tag):
            return int(tag[4:]) * 100
    raise ValueError("请先设置全程预算并启用本机偏好。")


def eligible(b: Board):
    b.rows = [
        o
        for o in b.priced()
        if o.availability in {"AVAILABLE", "QUOTED"} and o.id not in b.r.rejected
    ]
    if not b.rows:
        raise ValueError("无符合条件的可用酒店，请修改条件或日期。")


def why_match(b: Board):
    """逐家核实已启用偏好对应的商品依据，未命中只表示没有证据。"""
    tags = wanted(b)
    b.show(
        lambda o: (
            "已匹配："
            + (
                "、".join(label for key, label in tags.items() if matches(o, key))
                or "未见依据"
            )
        )
    )


def strict_match(b: Board):
    """只保留有依据且符合所有已识别偏好的酒店，避免默认模糊推荐。"""
    tags = wanted(b)
    eligible(b)
    b.keep(lambda o: all(matches(o, key) for key in tags))
    b.say(f"满足全部偏好 {len(b.rows)} 家，缺失证据的不计入。")


def explain_gap(b: Board):
    """汇总每个已保存条件的覆盖率，优先询问是否放宽最稀缺条件。"""
    tags = wanted(b)
    eligible(b)
    counts = {
        label: sum(matches(o, key) for o in b.rows) for key, label in tags.items()
    }
    b.say(
        "覆盖最少："
        + min(counts, key=counts.get)
        + "；"
        + "，".join(f"{k} {v}/{len(b.rows)}" for k, v in counts.items())
    )


def drop_one(b: Board):
    """按只缺一项的原因分组，用户可看清退让什么能多出哪家酒店。"""
    tags = wanted(b)
    eligible(b)

    def missing(o):
        return [label for key, label in tags.items() if not matches(o, key)]

    b.keep(lambda o: len(missing(o)) == 1)
    b.say(f"仅缺一项的候选 {len(b.rows)} 家")
    b.show(lambda o: "缺少依据：" + missing(o)[0])


def preference_price(b: Board):
    """对比每个偏好有无明确证据时的最低房费，辅助决定是否保留。"""
    tags = wanted(b)
    eligible(b)
    for key, label in tags.items():
        a = min((o.total for o in b.rows if matches(o, key)), default=None)
        z = min((o.total for o in b.rows if not matches(o, key)), default=None)
        b.say(
            label
            + " 偏好差价 "
            + money(a - z if a != None and z != None else None)
            + "（按两组最低价）"
        )


def share_memory(b: Board):
    """输入住宿占全程预算百分比，按档案中全程预算上限推算房费额度。"""
    limit = round(cap(b) * number(b.v, 1, 100) / 100)
    eligible(b)
    b.keep(lambda o: o.total <= limit)
    b.say("档案房费额度 " + money(limit) + "，本次不修改长期预算。")


def memory_reserve(b: Board):
    """输入非房费预留金额，按常用全程预算反算可选酒店和富余额。"""
    eligible(b)
    limit = cap(b) - amount(b.v)
    b.show(
        lambda o: (
            "扣除非住宿预留后"
            + ("剩余 " if limit >= o.total else "差 ")
            + money(abs(limit - o.total))
        )
    )


def preferred_front(b: Board):
    """每种匹配数量选一家最低价，说明档案总预算下的取舍。"""
    tags = wanted(b)
    eligible(b)
    b.rank(lambda o: o.total)
    best = {}
    for o in b.rows:
        count = sum(matches(o, key) for key in tags)
        best.setdefault(count, o)
    b.rows = [best[k] for k in sorted(best, reverse=True)]
    b.say(f"{len(b.rows)} 个匹配档位，每档最低价")
    for n, o in best.items():
        b.note(o, f"命中 {n}/{len(tags)} 项")


def rejection_safe(b: Board):
    """已拒绝的同名酒店不再参与，按可用性和偏好重新挑选一主一备。"""
    tags = wanted(b)
    eligible(b)
    b.rows.sort(key=lambda o: (-sum(matches(o, key) for key in tags), o.total))
    b.rows = b.rows[:2]
    b.say(f"排除 {len(b.r.rejected)} 个已拒绝项，重新主推 " + b.rows[0].title)
    if len(b.rows) > 1:
        b.note(b.rows[1], "次选，需重新核价")


bind = registry("本机偏好与选择", ["hotel"])
rules = [
    bind(
        "why_match",
        "解释偏好排序",
        "逐家核实已启用偏好对应的商品依据，未命中只表示没有证据",
        "",
        why_match,
    ),
    bind(
        "strict_match",
        "满足全部住宿偏好",
        "只保留有依据且符合所有已识别偏好的酒店，避免默认模糊推荐",
        "",
        strict_match,
    ),
    bind(
        "explain_gap",
        "找出最难满足的要求",
        "汇总每个已保存条件的覆盖率，优先询问是否放宽最稀缺条件",
        "",
        explain_gap,
    ),
    bind(
        "drop_one",
        "一次只放宽一个偏好",
        "按只缺一项的原因分组，用户可看清退让什么能多出哪家酒店",
        "",
        drop_one,
    ),
    bind(
        "preference_price",
        "估算偏好溢价",
        "对比每个偏好有无明确证据时的最低房费，辅助决定是否保留",
        "",
        preference_price,
    ),
    bind(
        "share_memory",
        "按常用预算分配住宿",
        "输入住宿占全程预算百分比，按档案中全程预算上限推算房费额度",
        "60",
        share_memory,
    ),
    bind(
        "memory_reserve",
        "先保障非住宿支出",
        "输入非房费预留金额，按常用全程预算反算可选酒店和富余额",
        "500",
        memory_reserve,
    ),
    bind(
        "preferred_front",
        "按偏好和价格分层",
        "每种匹配数量选一家最低价，说明档案总预算下的取舍",
        "",
        preferred_front,
    ),
    bind(
        "rejection_safe",
        "避免被拒后重复主推",
        "已拒绝的同名酒店不再参与，按可用性和偏好重新挑选一主一备",
        "",
        rejection_safe,
    ),
]
