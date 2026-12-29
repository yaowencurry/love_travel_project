"""住宿对照。只对已查到的候选执行，不会触发下单或重新联网。"""

from statistics import median

from ..compare import Board, money, number, registry


def pair(b: Board):
    """对照用户实际勾选项，不用系统排名擅自代选。"""
    selected = b.selected()
    if len(selected) != 2:
        raise ValueError("请在结果中勾选两家酒店。")
    return selected


def only_marked(b: Board):
    """把意向酒店集中到一屏，源报价保持不变。"""
    if not b.selected():
        raise ValueError("请先勾选。")
    b.rows = b.selected()


def price_diff(b: Board):
    """对照两家全程报价，给出便宜的一家与差额。"""
    a, c = pair(b)
    if a.total is None or c.total is None:
        raise ValueError("缺少全程报价。")
    b.say(
        "价格相同"
        if a.total == c.total
        else min((a, c), key=lambda o: o.total).title
        + " 节省 "
        + money(abs(a.total - c.total))
    )


def quality_diff(b: Board):
    """逐项指出两家评分领先的维度和具体分差。"""
    a, c = pair(b)
    labels = {
        "LOCATION": "位置",
        "FACILITY": "设施",
        "CLEANLINESS": "清洁",
        "SERVICE": "服务",
    }
    b.say(
        "体验对比："
        + "，".join(
            v
            + (
                "持平"
                if a.subs[k] == c.subs[k]
                else ("首家" if a.subs[k] > c.subs[k] else "第二家")
                + f"高 {abs(a.subs[k] - c.subs[k]):.1f}"
            )
            for k, v in labels.items()
            if k in a.subs and k in c.subs
        )
    )


def compare_benefit(b: Board):
    """对照已披露的取消和早餐权益，缺失不等于不含。"""
    a, c = pair(b)
    b.rows = [a, c]
    b.show(
        lambda o: " · ".join(
            k + ("有标记" if any(k in v for v in o.labels) else "待确认")
            for k in ["早餐", "取消"]
        )
    )


def compare_position(b: Board):
    """核对到同一搜索点的距离差异，不当作两店间隔。"""
    a, c = pair(b)
    if None in (a.distance, c.distance):
        raise ValueError("缺少平台距离。")
    b.say(
        min((a, c), key=lambda o: o.distance).title
        + f" 距搜索点近 {abs(a.distance - c.distance):.1f} 公里"
    )


def upgrade(b: Board):
    """从已勾选中找最低等级和最高等级差额，折到每晚。"""
    a, c = pair(b)
    if None in (a.total, c.total, a.grades, c.grades) or not a.nights:
        raise ValueError("缺失必要价格或等级。")
    b.say(
        f"等级差 {abs(a.grades - c.grades)}，每晚相差 "
        + money(abs(a.total - c.total) / a.nights)
    )


def short_alt(b: Board):
    """按首家酒店等级寻找更低价且评分不低的其他选择。"""
    seed = b.selected()[0] if b.selected() else None
    if not seed or seed.score is None or seed.total is None:
        raise ValueError("请选择基准酒店。")
    b.rows = [
        o
        for o in b.priced()
        if o.grades == seed.grades
        and o.score is not None
        and o.score >= seed.score
        and o.total < seed.total
    ]
    b.say(f"同档可替代 {len(b.rows)} 家")


def reserve_budget(b: Board):
    """指定应急比例对比预留后所需金额。"""
    pct = number(b.v, 0, 100)
    b.show(
        lambda o: (
            "预留后 " + money(round(o.total * (1 + pct / 100)))
            if o.total is not None
            else "房费待确认"
        )
    )


def outlier(b: Board):
    """标出超过本页中位数指定倍数的房源。"""
    v = number(b.v, 1, 10)
    rows = b.priced()
    if not rows:
        raise ValueError("暂无可比价格。")
    m = median(o.total for o in rows)
    b.say("本页中位数 " + money(m))
    b.show(
        lambda o: (
            "偏高，核对套餐和日期" if o.total is not None and o.total > v * m else ""
        )
    )


def floor(b: Board):
    """与本页已知可订最低价对比，标记差价。"""
    rows = [o for o in b.priced() if o.availability == "AVAILABLE"]
    if not rows:
        raise ValueError("暂无已核实的可订价。")
    v = min(o.total for o in rows)
    b.show(
        lambda o: (
            (
                "比最低价多 " + money(o.total - v)
                if o.total > v
                else "本页最低可订参考价"
            )
            if o in rows
            else "不参与比较"
        )
    )


bind = registry("住宿对照", ["hotel"])
rules = [
    bind(
        "only_marked",
        "只看已勾选",
        "把意向酒店集中到一屏，源报价保持不变",
        "",
        only_marked,
    ),
    bind(
        "price_diff",
        "比较两家总价",
        "对照两家全程报价，给出便宜的一家与差额",
        "",
        price_diff,
    ),
    bind(
        "quality_diff",
        "比较住客体验",
        "逐项指出两家评分领先的维度和具体分差",
        "",
        quality_diff,
    ),
    bind(
        "compare_benefit",
        "比较套餐权益",
        "对照已披露的取消和早餐权益，缺失不等于不含",
        "",
        compare_benefit,
    ),
    bind(
        "compare_position",
        "两店离目标差多远",
        "核对到同一搜索点的距离差异，不当作两店间隔",
        "",
        compare_position,
    ),
    bind(
        "upgrade",
        "算升级一档的成本",
        "从已勾选中找最低等级和最高等级差额，折到每晚",
        "",
        upgrade,
    ),
    bind(
        "short_alt",
        "从同档里找平替",
        "按首家酒店等级寻找更低价且评分不低的其他选择",
        "",
        short_alt,
    ),
    bind(
        "reserve_budget",
        "按房费预留退改空间",
        "指定应急比例对比预留后所需金额",
        "10",
        reserve_budget,
    ),
    bind("outlier", "识别异常高价", "标出超过本页中位数指定倍数的房源", "2", outlier),
    bind("floor", "最低可订价基准", "与本页已知可订最低价对比，标记差价", "", floor),
]
