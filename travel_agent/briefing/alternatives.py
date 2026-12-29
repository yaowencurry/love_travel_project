"""备选安排。规则仅在有相应输入证据时参与规划。"""

from __future__ import annotations

import re

from .core import Area, Context, Rule, clock, minute


def parallel(c: Context) -> str | None:
    """两渠道获准后同时执行，笔记超时时保留网页资料并禁止混淆出处。"""
    parallel_match = c.last(r"并行查攻略|同时查网页和小红书")
    if not (parallel_match):
        return None
    return f"渠道均获允许且启用本地笔记服务时，网页和笔记同时查。仅返回其中一路时保留实际出处。"


def offline_route(c: Context) -> str | None:
    """从粘贴的编号站点中恢复顺序并识别跳号。"""
    text_match = c.last(r"我的攻略[: ]+([一-龥0-9.、 ]+)")
    if not (text_match):
        return None
    text = text_match[0]
    stops = sorted((int(n), name) for n, name in re.findall(r"(\d+)[.、]([一-龥]+)", text))
    if len(stops) > 1:
        missing = [str(i) for i in range(1, len(stops) + 1) if i not in {n for n, _ in stops}]
        return (
            "用户提供的路线 "
            + " → ".join(t for _, t in stops)
            + ("，检查缺号 " + ",".join(missing) if missing else "，还未联网复核。")
        )


def pending_facts(c: Context) -> str | None:
    """把用户要查的字段和手头已经确认的字段做差，避免重复核实。"""
    ask_match = c.last(r"待查[: ]+([一-龥、]+)")
    known_match = c.last(r"已确认[: ]+([一-龥、]+)")
    if not (ask_match and known_match):
        return None
    ask = ask_match[0]
    known = known_match[0]
    pending = [x for x in dict.fromkeys(ask.split("、")) if x not in known.split("、")]
    return "还需核实 " + "、".join(pending) if pending else "清单中的项目均已由你确认。"


def fallback_cost(c: Context) -> str | None:
    """在户外取消时按退款和室内替代费用核算追加预算。"""
    paid = c.number(r"原票(\d{1,7})(?![\d.])元")
    refund = c.number(r"可退(\d{1,7})(?![\d.])元")
    other = c.number(r"备选票(\d{1,7})(?![\d.])元")
    if not (paid and refund is not None and other):
        return None
    if paid >= refund:
        extra = f"多花 {other - refund} 元" if other >= refund else f"节省 {refund - other} 元"
        return f"改方案后实际支出 {paid - refund + other} 元，比原安排{extra}。退款到账时间另查。"


def backup_radius(c: Context) -> str | None:
    """筛出剩余时间内能到达并完成的替代地点。"""
    options_match = c.last(r"备选路程[: ]+([一-龥0-9、]+)分钟")
    left = c.number(r"剩余(\d{1,7})(?![\d.])分钟")
    visit = c.number(r"至少逛(\d{1,7})(?![\d.])分钟")
    if not (options_match and left and visit):
        return None
    options = options_match[0]
    valid = sorted(
        (int(t), name) for name, t in re.findall(r"([一-龥]+)(\d+)", options) if int(t) + visit <= left
    )
    return (
        "单程可行，按近到远 " + "、".join(n for _, n in valid) + "。另留回程。"
        if valid
        else "现有备选来不及，改就近休整。"
    )


def timeout_budget(c: Context) -> str | None:
    """根据替代场次最晚入场给出必须放弃原队伍的时间。"""
    end_match = c.last(r"候补最晚入场(\d{1,2}:\d\d)")
    road = c.number(r"改道(\d{1,7})(?![\d.])分钟")
    now_match = c.last(r"当前(\d{1,2}:\d\d)")
    if not (end_match and road and now_match):
        return None
    end = minute(end_match[0])
    now = minute(now_match[0])
    slack = end - road - now
    return (
        f"最多再等 {slack} 分钟，{clock(end - road)} 前动身去候补点。"
        if slack >= 0
        else "现在改道也赶不上候补点，建议寻找更近的选项。"
    )


def extra_night(c: Context) -> str | None:
    """交通取消临时住一晚并改签时算出应急金缺口。"""
    hotel = c.number(r"临时住宿(\d{1,7})(?![\d.])元")
    fee = c.number(r"改签费(\d{1,7})(?![\d.])元")
    reserve = c.number(r"剩余应急金(\d{1,7})(?![\d.])元")
    if not (hotel and fee is not None and reserve is not None):
        return None
    gap = hotel + fee - reserve
    return (
        f"合计 {hotel + fee} 元，应急金还差 {gap} 元。先查承运方保障。"
        if gap > 0
        else f"应急金可覆盖，余 {-gap} 元。"
    )


def food_backup(c: Context) -> str | None:
    """比较原店等位与备选店步行加排队的实际时间。"""
    wait = c.number(r"原店等位(\d{1,7})(?![\d.])分钟")
    road = c.number(r"备选步行(\d{1,7})(?![\d.])分钟")
    second = c.number(r"新店等位(\d{1,7})(?![\d.])分钟")
    if not (wait is not None and road and second is not None):
        return None
    gap = wait - road - second
    return f"换店省 {gap} 分钟，先确认仍接单。" if gap > 0 else f"原店快 {-gap} 分钟，保留排号。"


def rail_alternative(c: Context) -> str | None:
    """给定到站时间和候选车次，筛出能满足进站缓冲的最早替代。"""
    arrival_match = c.last(r"到站时刻(\d{1,2}:\d\d)")
    buffer = c.number(r"进站预留(\d{1,7})(?![\d.])分钟")
    options_match = c.last(r"候选车次([0-9:、]+)")
    if not (arrival_match and buffer is not None and options_match):
        return None
    arrival = minute(arrival_match[0])
    options = options_match[0]
    valid = sorted(t for t in map(minute, options.split("、")) if t >= arrival + buffer)
    return (
        f"最早可赶 {clock(valid[0])}，有 {valid[0] - arrival - buffer} 分钟额外余量。需确认余票。"
        if valid
        else "当天列出的班次都赶不上，请扩展候选。"
    )


def indoor_first(c: Context) -> str | None:
    """把受雨影响的室外活动推到雨停后并计算空档。"""
    end_match = c.last(r"雨停(\d{1,2}:\d\d)")
    start_match = c.last(r"(\d{1,2}:\d\d)开始")
    inside = c.number(r"室内(\d{1,7})(?![\d.])分钟")
    gap = c.number(r"转到户外(\d{1,7})(?![\d.])分钟")
    if not (end_match and start_match and inside and gap is not None):
        return None
    end = minute(end_match[0])
    start = minute(start_match[0])
    arrival = start + inside + gap
    return f"先玩室内再转场，等待 {max(0, end - arrival)} 分钟，最早 {clock(max(end, arrival))} 开始户外。现场天气优先。"


area = Area(
    "备选安排",
    (
        Rule("网页与笔记同时检索", parallel, "source", "杭州，并行查攻略和小红书"),
        Rule("从自带攻略提取路线", offline_route, "source", "我的攻略：3.茶园 1.西湖 2.灵隐寺"),
        Rule("缺失信息核对表", pending_facts, "source", "待查：票价、预约、停车，已确认：预约"),
        Rule("备选切换差价", fallback_cost, "suggestion", "原票180元，可退120元，备选票150元"),
        Rule(
            "可达备选排序",
            backup_radius,
            "suggestion",
            "备选路程：博物馆40、茶馆10、书店15分钟，剩余70分钟，至少逛50分钟",
        ),
        Rule("候补排队止损", timeout_budget, "suggestion", "候补最晚入场14:30，改道25分钟，当前13:45"),
        Rule("停运留宿现金压力", extra_night, "warning", "临时住宿450元，改签费120元，剩余应急金400元"),
        Rule("用餐替代临界点", food_backup, "suggestion", "原店等位50分钟，备选步行12分钟，新店等位15分钟"),
        Rule(
            "赶不上首选时查下一班",
            rail_alternative,
            "suggestion",
            "到站时刻16:05，进站预留20分钟，候选车次16:10、17:00、16:35",
        ),
        Rule(
            "雨停后重排室内外活动",
            indoor_first,
            "suggestion",
            "雨停15:00，13:00开始，室内90分钟，转到户外20分钟",
        ),
    ),
)
