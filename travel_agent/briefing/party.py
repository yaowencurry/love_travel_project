"""人数与预算。规则仅在有相应输入证据时参与规划。"""

from __future__ import annotations

from .core import Area, Context, Rule
from .limits_update import total_limit


def group_cap(c: Context) -> str | None:
    """多人只报每人预算时，先换算总额再让模型分配资金。"""
    from .limits_update import latest_limit

    limit = latest_limit(c)
    if limit and limit.per_person and c.people:
        return f"{c.people} 位同行，每人 {limit.value} 元，总上限 {limit.total(c.people)} 元。请按全团金额评估报价。"


def split_limit(c: Context) -> str | None:
    """多人报总预算，明确每人可用金额和整元余量。"""
    total = total_limit(c)
    if total and c.people and c.people > 1:
        share, rest = divmod(total, c.people)
        return f"按 {c.people} 人均分，每人最多 {share} 元，另有 {rest} 元公共余量。"


def daily_limit(c: Context) -> str | None:
    """按行程天数分摊总额，避免前几天透支。"""
    total = total_limit(c)
    days = c.number(r"(?<!第)(?<!\d)(\d{1,3})天(?!后|前)")
    if days and total:
        return f"全团 {days} 天日均 {total // days} 元，是否含大交通按你的要求，有固定开支时优先扣除。"


def committed(c: Context) -> str | None:
    """锁定已花费用并识别超支，避免重复分配。"""
    total = total_limit(c)
    paid = c.number(r"(?:已支付|已花|已付|已用)(?:合计|共)?\s*(\d+)元")
    if total and paid and not c.last(r"不含已付|已付另算"):
        if paid > total:
            return f"已付超过预算 {paid - total} 元，先核实预算范围，再增加支出。"
        return f"按已付包含在总额内计算，剩余 {total - paid} 元。已付款项不重复安排。"


def reserve(c: Context) -> str | None:
    """把指定百分比的机动金从可排金额中剔除。"""
    total = total_limit(c)
    rate = c.number(r"(?:预留|留出|保留)\s*(\d{1,3})\s*%")
    if total and rate and rate <= 100:
        reserve = (total * rate + 99) // 100
        return f"留出 {reserve} 元备用，本次安排上限 {total - reserve} 元，超额先替换可选项目。"


def room_limit(c: Context) -> str | None:
    """按间夜核对住房支出，避免把房价按人头重复计算。"""
    nights = c.number(r"(?:住|连住)?(\d+)晚")
    rooms = c.number(r"(\d+)间(?:房|客房|标间|大床房)")
    rate = c.number(r"每间每晚\s*(\d+)元")
    if rooms and nights and rate:
        units = rooms * nights
        return f"住宿共 {units} 间夜，{units * rate} 元，另核实税费和加床政策。"


def mixed_party(c: Context) -> str | None:
    """区分成人和儿童费用，避免统一按成人价计费。"""
    party = c.last(r"(\d+)大\s*(\d+)小")
    adult = c.number(r"成人票\s*(\d+)元")
    child = c.number(r"儿童票\s*(\d+)元")
    if party and adult and child is not None:
        cost = int(party[0]) * adult + int(party[1]) * child
        return f"按给出的分龄票价，全家 {cost} 元。带孩子的证件，复核年龄和身高要求。"


def conflict(c: Context) -> str | None:
    """预算口径不一致时给出差额和安全上限。"""
    total = total_limit(c)
    share = c.number(r"(?:人均|每人)预算\s*(\d+)元")
    if total and share and c.people and share * c.people > total:
        return (
            f"按人均会超出总额 {share * c.people - total} 元。先按较低的 {total} 元排，确认是否有独立开支。"
        )


def pass_value(c: Context) -> str | None:
    """核对通票能否回本并给出单买备选。"""
    cart = c.number(r"单买(?:门票)?(?:共|合计)\s*(\d+)元")
    price = c.number(r"通票\s*(\d+)元")
    if cart and price:
        pick = f"通票省 {cart - price} 元" if price < cart else f"单买不贵，多付通票差额为 {price - cart} 元"
        return pick + "。仅在覆盖所选项目、日期和可预约时段时采用通票。"


def exchange(c: Context) -> str | None:
    """用用户的汇率和手续费核算境外真实成本。"""
    from decimal import Decimal

    price = c.last(r"(\d+(?:\.\d+)?)(美元|欧元|日元|港币|泰铢)")
    rate = c.last(r"汇率\s*(\d+(?:\.\d+)?)")
    fee = c.last(r"手续费\s*(\d+(?:\.\d+)?)%")
    if price and rate and fee and Decimal(rate[0]) > 0:
        cost = Decimal(price[0]) * Decimal(rate[0]) * (1 + Decimal(fee[0]) / 100)
        return f"按每单位{price[1]}兑换 {rate[0]} 元、含手续费折算，约人民币 {cost:.2f} 元。非实时牌价。"


area = Area(
    "人数与预算",
    (
        Rule("人均换算全程上限", group_cap, "constraint", "上海去杭州，4人出行，每人预算1500元。"),
        Rule("多人分摊上限", split_limit, "constraint", "3个人去大理，总预算5000元"),
        Rule("日均可用额度", daily_limit, "constraint", "去青岛5天，总预算2800元"),
        Rule("已付后可用金额", committed, "constraint", "含机票总预算5000元，已支付1800元"),
        Rule("应急金隔离", reserve, "constraint", "成都总预算3500元，预留15%应急金"),
        Rule("多间房总价", room_limit, "constraint", "住3晚，订2间房，每间每晚400元"),
        Rule("成人与儿童分价", mixed_party, "constraint", "乐园2大1小，成人票350元，儿童票180元"),
        Rule("人均和总额冲突", conflict, "warning", "3人，人均预算2000元，总预算5000元"),
        Rule("通票与单买比较", pass_value, "suggestion", "单买门票合计460元，通票390元"),
        Rule("外币含手续费折算", exchange, "constraint", "消费120美元，汇率7.2，手续费2%"),
    ),
)
