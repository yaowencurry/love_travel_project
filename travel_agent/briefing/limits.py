"""偏好与边界。规则仅在有相应输入证据时参与规划。"""

from __future__ import annotations

from .core import Area, Context, Rule, clock, minute


def room_count(c: Context) -> str | None:
    """多人按允许入住人数算最少房间和空床位。"""
    size = c.number(r"(?:同行|一行|共)(\d{1,7})(?![\d.])个?人")
    cap = c.number(r"每间最多住(\d{1,7})(?![\d.])人")
    rate = c.number(r"每晚(\d{1,7})(?![\d.])元")
    if not (size and cap and rate):
        return None
    rooms = (size + cap - 1) // cap
    return f"至少订 {rooms} 间，余 {rooms * cap - size} 个名额，每晚合计 {rooms * rate} 元。另问是否限成人或儿童人数。"


def bag_load(c: Context) -> str | None:
    """按给出的件重清单检查单件超限并计算重分后是否仍需加购。"""
    weights_match = c.last(r"行李重量([0-9、]+)公斤")
    cap = c.number(r"每件限(\d{1,7})(?![\d.])公斤")
    if not (weights_match and cap):
        return None
    weights = weights_match[0]
    bags = [int(v) for v in weights.split("、") if v]
    over = "、".join(str(i + 1) for i, v in enumerate(bags) if v > cap)
    if over:
        gap = max(0, sum(bags) - cap * len(bags))
        return f"第 {over} 件超重，同件数重分后还差 {gap} 公斤额度。核实是否可合并额度。"


def transfer_count(c: Context) -> str | None:
    """按允许换乘上限筛选直达和多段行程。"""
    legs = c.number(r"全程(\d{1,7})(?![\d.])段车")
    changes = c.number(r"最多换乘(\d{1,7})(?![\d.])次")
    if not (legs and changes is not None):
        return None
    if legs - 1 > changes:
        return f"若各段都换车，需少换乘 {legs - 1 - changes} 次，优先选直达或同车续乘。"


def fleet(c: Context) -> str | None:
    """考虑行李占座后给出用车数和分组。"""
    riders = c.number(r"乘客(\d{1,7})(?![\d.])人")
    seats = c.number(r"每辆载客(\d{1,7})(?![\d.])人")
    lost = c.number(r"行李每车占(\d{1,7})(?![\d.])座")
    if not (riders and seats and lost is not None):
        return None
    usable = seats - lost
    if usable > 0:
        cars = (riders + usable - 1) // usable
        return f"每车可坐 {usable} 人，需要 {cars} 辆车，末车 {riders - (cars - 1) * usable} 人。"


def aisle(c: Context) -> str | None:
    """对照轮椅宽度核算入口净宽不足。"""
    width = c.number(r"轮椅宽(\d{1,7})(?![\d.])厘米")
    door = c.number(r"(?:入口|门)净宽(\d{1,7})(?![\d.])厘米")
    if not (width and door):
        return None
    if door <= width:
        return f"入口比轮椅通行需求差 {width - door} 厘米，且还需操作余量。先改查无障碍入口或备用场地。"


def age_gate(c: Context) -> str | None:
    """对照项目身高门槛筛出无法参与的孩子。"""
    height = c.number(r"(?:孩子|儿童)身高(\d{1,7})(?![\d.])厘米")
    required = c.number(r"(?:最低身高|限高至少)(\d{1,7})(?![\d.])厘米")
    if not (height and required):
        return None
    if height < required:
        return f"低于门槛 {required - height} 厘米，跳过该项目，改查同区域亲子体验，避免先购票。"


def meal_gap(c: Context) -> str | None:
    """从上一餐和最长空腹时间推算下次用餐窗口。"""
    last_match = c.last(r"(?:早餐|午餐|上一餐)(\d{1,2}:\d\d)")
    gap = c.number(r"最多间隔(\d{1,7})(?![\d.])小时")
    queue = c.number(r"排队(\d{1,7})(?![\d.])分钟")
    if not (last_match and gap and queue is not None):
        return None
    last = minute(last_match[0])
    return (
        f"最迟 {clock(last + 60 * gap)} 吃饭，{clock(last + 60 * gap - queue)} 前开始排队，远离餐厅时备餐。"
    )


def split_party(c: Context) -> str | None:
    """按同行人各自回程时间安排分开活动后的汇合。"""
    meet_match = c.last(r"集合(\d{1,2}:\d\d)")
    first = c.number(r"甲组回程(\d{1,7})(?![\d.])分钟")
    second = c.number(r"乙组回程(\d{1,7})(?![\d.])分钟")
    if not (meet_match and first and second):
        return None
    meet = minute(meet_match[0])
    return f"甲组 {clock(meet - first)}、乙组 {clock(meet - second)} 前各自出发，约定同一出口和迟到联系办法。"


def food_filter(c: Context) -> str | None:
    """对照过敏清单和菜品配料给出不可直接采用的推荐。"""
    items_match = c.last(r"过敏原[: ]+([一-龥、]+)")
    meal_match = c.last(r"配料[: ]+([一-龥、]+)")
    if not (items_match and meal_match):
        return None
    items = items_match[0]
    meal = meal_match[0]
    unsafe = set(items.split("、")) & set(meal.split("、"))
    if unsafe:
        allergens = "、".join(sorted(unsafe))
        return f"含已声明过敏原 {allergens}，排除此餐。其余餐食也要向店家核对配料和交叉接触。"


def must_avoid(c: Context) -> str | None:
    """找出必去清单和排除清单中重复的地点并要求选择。"""
    wish_match = c.last(r"必去[: ]+([一-龥、]+)")
    avoid_match = c.last(r"(?:不去|排除)[: ]+([一-龥、]+)")
    if not (wish_match and avoid_match):
        return None
    wish = wish_match[0]
    avoid = avoid_match[0]
    conflict = sorted(set(wish.split("、")) & set(avoid.split("、")))
    if conflict:
        names = "、".join(conflict)
        return f"{names} 同时被列入必去和排除项。先留空，确认分组游览还是全员跳过。"


area = Area(
    "偏好与边界",
    (
        Rule("分房下限", room_count, "constraint", "同行7个人，每间最多住3人，每晚500元"),
        Rule("托运行李缺口", bag_load, "warning", "行李重量28、16、21公斤，每件限23公斤"),
        Rule("换乘次数过滤", transfer_count, "warning", "全程4段车，最多换乘1次"),
        Rule("同行分车", fleet, "constraint", "乘客8人，每辆载客4人，行李每车占1座"),
        Rule("无障碍入口通行", aisle, "warning", "轮椅宽72厘米，入口净宽68厘米"),
        Rule("儿童身高资格", age_gate, "warning", "孩子身高108厘米，项目最低身高120厘米"),
        Rule("用餐间隔保护", meal_gap, "constraint", "早餐08:20，最多间隔4小时，排队25分钟"),
        Rule("分头游后集合", split_party, "constraint", "集合16:00，甲组回程20分钟，乙组回程35分钟"),
        Rule("过敏原交叉检查", food_filter, "warning", "过敏原：花生、虾，配料：牛肉、花生"),
        Rule("同行愿望冲突", must_avoid, "warning", "必去：西湖、灵隐寺，不去：西湖、宋城"),
    ),
)
