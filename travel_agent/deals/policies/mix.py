"""选房策略。只对已查到的候选执行，不会触发下单或重新联网。"""

from ..compare import Board, amount, money, number, registry


def top_value(b: Board):
    """用每晚报价对照住客评分，零价和未知不参与。"""
    value = lambda o: (
        o.score * 10000 / o.nightly if o.score is not None and o.nightly else None
    )
    b.rank(value, True)
    b.show(
        lambda o: f"每百元评分 {value(o):.2f}，仅作粗略比较" if value(o) else "未参与"
    )


def quiet(b: Board):
    """只匹配名称或标签明示的安静信息，不根据高分推定隔音。"""
    evidence = lambda o: any(
        k in o.title + "".join(o.labels)
        for k in ("隔音", "安静", "安靜", "静音", "靜音")
    )
    b.say(f"有安静证据 {sum(evidence(o) for o in b.rows)} 家，其余需询问临街及隔音情况")
    b.show(lambda o: "有相关表述，仍需复核" if evidence(o) else "隔音未知")


def location_balance(b: Board):
    """按每远一公里可接受的全程差价重排。"""
    v = amount(b.v)
    score = lambda o: (
        o.total + v * o.distance if None not in (o.total, o.distance) else None
    )
    b.rank(score)
    b.show(
        lambda o: (
            "折算参考 " + money(score(o)) + "，不代表车费"
            if score(o) != None
            else "缺少价格或距离"
        )
    )


def full_budget(b: Board):
    """用总预算及计划分配比例筛选房源。"""
    limit, pct = b.fields(2)
    cap = amount(limit) * number(pct, 0, 100) / 100
    b.say("房费上限 " + money(cap))
    b.keep(lambda o: o.total is not None and o.total <= cap)


def flex_cancel(b: Board):
    """比较本页有取消标记与无标记的最低报价，不推断未标记房源不可退。"""
    yes = [o.total for o in b.priced() if any("取消" in t for t in o.labels)]
    no = [o.total for o in b.priced() if not any("取消" in t for t in o.labels)]
    b.say(
        "两组最低价差 " + money(abs(min(yes) - min(no))) + "，非同房型溢价"
        if yes and no
        else f"有取消标记 {len(yes)} 家，未标记 {len(no)} 家，缺少另一组价格，不能推算价差"
    )


def breakfast_value(b: Board):
    """按每人每顿早餐预算比较含早候选与未标明早餐的酒店。"""
    v = amount(b.v)
    cost = lambda o: (
        o.total
        + (0 if any("早餐" in k for k in o.labels) else b.q.adults * o.nights * v)
        if o.total is not None and o.nights
        else None
    )
    b.rank(cost)
    b.say("自费早餐假设，仅成人，含早份数和可用日期待核实")
    b.show(lambda o: "含早餐估算 " + money(cost(o)))


def range_compare(b: Board):
    """按全程价分成低、中、高三个自定义区间。"""
    lo, hi = map(amount, b.fields(2))
    if lo >= hi:
        raise ValueError("第二个金额应更高。")
    rows = b.priced()
    b.say(
        f"低价 {sum(o.total < lo for o in rows)} 家，中间 {sum(lo <= o.total <= hi for o in rows)} 家，高价 {sum(o.total > hi for o in rows)} 家"
    )


def distinct(b: Board):
    """分别寻找最低总价、评分最高、离搜索点最近的候选并去重。"""
    rows = b.priced()
    picked = []
    for label, fn in [
        ("低价", lambda o: o.total),
        ("高分", lambda o: -o.score if o.score is not None else None),
        ("近", lambda o: o.distance),
    ]:
        choices = [o for o in rows if o not in picked and fn(o) is not None]
        if choices:
            o = min(choices, key=fn)
            picked.append(o)
            b.note(o, label + "方向")
    b.rows = picked
    b.say("优先顺序：价格、评分、距离，各挑一家不同酒店")


def floor_grade(b: Board):
    """同一平台等级中只保留最低总价，方便判断升级成本。"""
    rows = b.priced()
    levels = sorted({o.grades for o in rows if o.grades is not None})
    b.rows = [
        min([o for o in rows if o.grades == g], key=lambda o: o.total) for g in levels
    ]
    b.show(lambda o: f"{o.grades} 档内最低价")


def redline(b: Board):
    """同时满足预算、最低评分与距离上限，任一未知均单独剔除。"""
    cap, radius_score, km = b.fields(3)
    price = amount(cap)
    rating = number(radius_score, 0, 5)
    radius = number(km)
    b.rows = [
        o
        for o in b.priced()
        if o.total <= price
        and o.score is not None
        and o.score >= rating
        and o.distance is not None
        and o.distance <= radius
    ]
    b.say(f"满足三项 {len(b.rows)} 家，未知项未纳入")


bind = registry("选房策略", ["hotel"])
rules = [
    bind(
        "top_value",
        "按每百元评分比较",
        "用每晚报价对照住客评分，零价和未知不参与",
        "",
        top_value,
    ),
    bind(
        "quiet",
        "查看安静相关依据",
        "只匹配名称或标签明示的安静信息，不根据高分推定隔音",
        "",
        quiet,
    ),
    bind(
        "location_balance",
        "平衡位置和房费",
        "按每远一公里可接受的全程差价重排",
        "60",
        location_balance,
    ),
    bind(
        "full_budget",
        "住宿占比筛选",
        "用总预算及计划分配比例筛选房源",
        "3000|30",
        full_budget,
    ),
    bind(
        "flex_cancel",
        "取消保障值多少",
        "比较本页有取消标记与无标记的最低报价，不推断未标记房源不可退",
        "",
        flex_cancel,
    ),
    bind(
        "breakfast_value",
        "含早与自费比较",
        "按每人每顿早餐预算比较含早候选与未标明早餐的酒店",
        "35",
        breakfast_value,
    ),
    bind(
        "range_compare",
        "查看价格分布",
        "按全程价分成低、中、高三个自定义区间",
        "600|1000",
        range_compare,
    ),
    bind(
        "distinct",
        "选出三种住宿方案",
        "分别寻找最低总价、评分最高、离搜索点最近的候选并去重",
        "",
        distinct,
    ),
    bind(
        "floor_grade",
        "每档最低房费",
        "同一平台等级中只保留最低总价，方便判断升级成本",
        "",
        floor_grade,
    ),
    bind(
        "redline",
        "组合底线筛选",
        "同时满足预算、最低评分与距离上限，任一未知均单独剔除",
        "1000|4.7|2",
        redline,
    ),
]
