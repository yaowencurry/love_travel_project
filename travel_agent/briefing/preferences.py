"""旅行偏好。规则仅在有相应输入证据时参与规划。"""

from __future__ import annotations

import re

from .core import Area, Context, Rule


def revised_limit(c: Context) -> str | None:
    """从旧总额切换到人均报价时自动调整全团上限和预算差值。"""
    old = c.number(r"原总预算(\d{1,7})(?![\d.])元")
    rate = c.number(r"每人预算改为(\d{1,7})(?![\d.])元")
    if not (old and rate):
        return None
    if c.people:
        amount = c.people * rate
        diff = amount - old
        return f"按 {c.people} 人重新报价，新总额 {amount} 元，相比原预算变化 {diff:+d} 元。"


def cashflow(c: Context) -> str | None:
    """合并已付费用和百分比应急金，再按人数天数分配剩余资金。"""
    total = c.number(r"总预算(\d{1,7})(?![\d.])元")
    spent = c.number(r"已付(\d{1,7})(?![\d.])元")
    days = c.number(r"行程(\d{1,7})(?![\d.])天")
    reserve = c.number(r"预留(\d{1,7})(?![\d.])%")
    if not (total and spent is not None and days and reserve is not None):
        return None
    if c.people and reserve <= 100:
        remaining = total - spent - (total * reserve + 99) // 100
        if remaining < 0:
            return f"已付和预留超过上限 {-remaining} 元，暂停新增项目。"
        budget, extra = divmod(remaining, days * c.people)
        return (
            f"扣除已付与备用金后，剩余 {remaining} 元。每天每人 {budget} 元，另留 {extra} 元。以此净额分配。"
        )


def duration_change(c: Context) -> str | None:
    """缩短天数时核对可用名额，优先保留不可删的景点。"""
    days = c.number(r"改成(\d{1,7})(?![\d.])天")
    cap = c.number(r"每天最多(\d{1,7})(?![\d.])站")
    must_match = c.last(r"必留[: ]+([一-龥、]+)")
    other_match = c.last(r"候选[: ]+([一-龥、]+)")
    if not (days and cap and must_match and other_match):
        return None
    must = must_match[0]
    other = other_match[0]
    required = list(dict.fromkeys(must.split("、")))
    extras = [x for x in dict.fromkeys(other.split("、")) if x not in required]
    free = days * cap - len(required)
    if free < 0:
        return f"必留项目超出 {-free} 站，先确认取舍。"
    names = "、".join(required + extras[:free])
    pending = "、".join(extras[free:]) or "无"
    return f"先保留 {names}，移到候补 {pending}。具体顺序再按位置确认。"


def shared_days(c: Context) -> str | None:
    """按实际参与天数拆分共同开支，避免中途加入者承担整程费用。"""
    people_match = c.last(r"同行天数[: ]+([一-龥0-9、]+)")
    cost = c.number(r"共同费用(\d{1,7})(?![\d.])元")
    if not (people_match and cost):
        return None
    people = people_match[0]
    from decimal import Decimal

    items = re.findall(r"([一-龥]+)(\d{1,3})", people)
    total = sum(int(n) for _, n in items)
    if total:
        paid = 0
        rows = []
        for i, (name, n) in enumerate(items):
            cents = (cost * 100 * int(n) // total) if i < len(items) - 1 else cost * 100 - paid
            paid += cents
            rows.append(f"{name}{Decimal(cents) / 100:.2f}元")
        return "按人天分摊，" + "、".join(rows)


def stay_switch(c: Context) -> str | None:
    """计入退房损失和交通成本后再判断是否值得换酒店。"""
    old = c.number(r"原酒店每晚(\d{1,7})(?![\d.])元")
    new = c.number(r"新酒店每晚(\d{1,7})(?![\d.])元")
    days = c.number(r"剩(\d{1,7})(?![\d.])晚")
    loss = c.number(r"退房损失(\d{1,7})(?![\d.])元")
    ride = c.number(r"搬运行李(\d{1,7})(?![\d.])元")
    if not (old and new and days and loss is not None and ride is not None):
        return None
    save = (old - new) * days - loss - ride
    return (
        f"换酒店净省 {save} 元，再考虑搬运行李耗时。"
        if save > 0
        else f"换酒店不会省钱，额外成本 {-save} 元。"
    )


def avoid_list(c: Context) -> str | None:
    """从候选菜单去掉包含明确忌口的菜品，保留其余候选供核对。"""
    avoid_match = c.last(r"忌口[: ]+([一-龥、]+)")
    menu_match = c.last(r"菜单[: ]+([一-龥、]+)")
    if not (avoid_match and menu_match):
        return None
    avoid = avoid_match[0]
    menu = menu_match[0]
    terms = avoid.split("、")
    kept = [name for name in menu.split("、") if not any(t in name for t in terms)]
    return (
        "按菜名初筛，待核实 " + "、".join(kept) + "。配料、汤底和交叉接触须向店家确认。"
        if kept
        else "候选都命中忌口，需更换菜单。"
    )


def shared_interests(c: Context) -> str | None:
    """提炼共同偏好及双方单独保留的活动，避免只关注一人。"""
    a_match = c.last(r"我喜欢[: ]+([一-龥、]+)")
    b_match = c.last(r"同行喜欢[: ]+([一-龥、]+)")
    if not (a_match and b_match):
        return None
    a = a_match[0]
    b = b_match[0]
    left, right = set(a.split("、")), set(b.split("、"))
    same = "、".join(sorted(left & right)) or "暂无"
    solo = "、".join(sorted(left - right)) or "无"
    other = "、".join(sorted(right - left)) or "无"
    return f"共同安排 {same}。为你保留 {solo}，为同行保留 {other}。可轮流选一站。"


def stay_distance(c: Context) -> str | None:
    """将住宿差价和每天往返车费统一成全程费用后选择住处。"""
    center = c.number(r"中心房价(\d{1,7})(?![\d.])元")
    outer = c.number(r"郊区房价(\d{1,7})(?![\d.])元")
    nights = c.number(r"住(\d{1,7})(?![\d.])晚")
    days = c.number(r"进城(\d{1,7})(?![\d.])天")
    fare = c.number(r"每天往返(\d{1,7})(?![\d.])元")
    if not (center and outer and nights and days and fare):
        return None
    gap = outer * nights + days * fare - center * nights
    return (
        f"按中心无需进城车费算，中心便宜 {gap} 元，并节省通勤。"
        if gap >= 0
        else f"含通勤郊区便宜 {-gap} 元，核实末班车。"
    )


def reallocate(c: Context) -> str | None:
    """在指定分类间转移额度，保持总额不变。"""
    a = c.number(r"购物预算(\d{1,7})(?![\d.])元")
    b = c.number(r"体验预算(\d{1,7})(?![\d.])元")
    transfer = c.number(r"购物转给体验(\d{1,7})(?![\d.])元")
    if not (a is not None and b is not None and transfer):
        return None
    if transfer > a:
        return f"购物额度不足，还差 {transfer - a} 元，不先挪用其他费用。"
    return f"购物 {a - transfer} 元，体验 {b + transfer} 元，两项合计仍为 {a + b} 元。"


def decide(c: Context) -> str | None:
    """在交通已计入的情况下自动挑选满足预算与时限且偏好总分最高的活动组合。"""
    data_match = c.last(r"活动[: ]+([一-龥0-9、]+)")
    budget = c.number(r"可用(\d{1,7})(?![\d.])元")
    time = c.number(r"共(\d{1,7})(?![\d.])分钟")
    if not (data_match and budget and time):
        return None
    data = data_match[0]
    from itertools import combinations

    options = [
        (name, int(price), int(duration), int(score))
        for name, price, duration, score in re.findall(r"([一-龥]+)(\d+)元(\d+)分钟(\d+)分", data)
    ]
    if not 1 <= len(options) <= 12:
        return None
    best = (0, 0, 0, ())
    for k in range(1, len(options) + 1):
        for group in combinations(options, k):
            amount = sum(x[1] for x in group)
            duration = sum(x[2] for x in group)
            score = sum(x[3] for x in group)
            if amount <= budget and duration <= time:
                best = max(best, (score, -amount, -duration, tuple(x[0] for x in group)))
    names = "、".join(best[3])
    return (
        f"优先 {names}，偏好合计 {best[0]} 分，花费 {-best[1]} 元，用时 {-best[2]} 分钟。默认耗时已含交通，同分先省钱再省时。"
        if names
        else "现有项目均不满足两项上限，先找更短或更便宜的候选。"
    )


area = Area(
    "旅行偏好",
    (
        Rule(
            "改人均预算后重算报价基准",
            revised_limit,
            "constraint",
            "原总预算6000元，改成4人出行，每人预算改为1100元",
        ),
        Rule("可安排日均余额", cashflow, "constraint", "4人出行，行程3天，总预算6000元，已付1800元，预留10%"),
        Rule(
            "缩短旅行保留重点",
            duration_change,
            "suggestion",
            "改成2天，每天最多2站，必留：古桥、茶山，候选：书店、码头、乐园",
        ),
        Rule("同行人中途加入费用", shared_days, "constraint", "同行天数：阿文4、小兰2，共同费用1800元"),
        Rule(
            "换酒店综合取舍",
            stay_switch,
            "suggestion",
            "原酒店每晚500元，新酒店每晚380元，剩3晚，退房损失180元，搬运行李60元",
        ),
        Rule("跨清单过滤忌口", avoid_list, "suggestion", "忌口：牛肉、虾，菜单：虾仁、牛肉面、青菜、豆腐"),
        Rule("同行共同兴趣", shared_interests, "suggestion", "我喜欢：书店、看展，同行喜欢：看展、美食"),
        Rule(
            "住宿地点通勤回本",
            stay_distance,
            "suggestion",
            "中心房价550元，郊区房价400元，住3晚，进城4天，每天往返130元",
        ),
        Rule(
            "按偏好重新分配预算", reallocate, "constraint", "购物预算900元，体验预算500元，购物转给体验300元"
        ),
        Rule(
            "按预算和时限选可玩的组合",
            decide,
            "suggestion",
            "活动：茶园70元60分钟5分、划船80元45分钟3分、看展30元50分钟4分，可用120元，共110分钟",
        ),
    ),
)
