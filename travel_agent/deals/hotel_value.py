"""同房型比价和早餐方案试算。总费用不完整时只比较同一口径的已知金额。"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from ..budget_intent import BudgetState
from ..turn_intent import Pricing
from .hotel_fx import Reference
from .hotel_rates import HotelRate, display_name
from .hotel_reviews import Feedback
from .models import Search


def money(amount: Decimal, rate: HotelRate, fx: Reference | None) -> str:
    """价格与对照价都保留原币。缺汇率时不能把美元参与人民币试算。"""
    if rate.currency == "CNY":
        return f"¥{amount}"
    return f"约 ¥{fx.yuan(amount)}（US${amount}）" if fx else f"US${amount}"


def discount(rate: HotelRate, fx: Reference | None) -> str:
    """按同条记录的全程总额重算，避免把供应商百分比再从已折价的总额里扣一次。"""
    public = rate.public_total
    if not public or public <= rate.total:
        return ""
    percent = ((public-rate.total)*100/public).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return f"，比公开参考价{money(public, rate, fx)}低约 {percent}%"


def eligible(rows: list[HotelRate], pricing: Pricing) -> list[HotelRate]:
    """每条房价独立校验，不能把 A 的含早和 B 的可退款拼成一个合格套餐。"""
    result = []
    for rate in rows:
        offers = [r for r in (rate, *rate.alternatives)
                  if (not pricing.require_breakfast or r.breakfast is True)
                  and (not pricing.require_refund or r.refundable is True)]
        if offers:
            result.append(offers[0].model_copy(update={"alternatives": tuple(offers[1:])}))
    return result


def choices(rate: HotelRate) -> list[HotelRate]:
    """同店只补充能改变决策的备选。优先显示含早、可退，再看不同渠道或房型。"""
    others = rate.alternatives
    result = [rate]
    for key in ("breakfast", "refundable", "advertiser", "room"):
        for option in others:
            value = getattr(option, key)
            if key in ("breakfast", "refundable") and value is not True:
                continue
            if value is not None and all(getattr(r, key) != value for r in result):
                result.append(option)
                break
        if len(result) >= 3:
            break
    return result


def _yuan(rate: HotelRate, fx: Reference | None) -> Decimal | None:
    """到店另付、未知税费或仅有列表价时，不把价格当作可比较的小计。"""
    if not rate.capacity or not rate.tax_included or rate.extra_due:
        return None
    if rate.currency == "CNY":
        return rate.total
    return fx.yuan(rate.total) if fx else None


@dataclass(frozen=True)
class Estimate:
    name: str
    total: Decimal
    details: str
    included: bool


def breakfast_plan(rate: HotelRate, feedback: Feedback | None, query: Search,
                   fx: Reference | None) -> Estimate | None:
    """按每天早晨所有成人都用餐的情景测算。含早份数未回显，单列成立条件。"""
    if not query.end or (base := _yuan(rate, fx)) is None or rate.breakfast is None:
        return None
    name = rate.place.name.split("(")[0] if rate.place else display_name(rate.name)
    if rate.breakfast:
        return Estimate(name, base, "含早，需确认覆盖全部成人", True)
    unit = feedback.breakfast_cny if feedback else None
    count = query.adults * (query.end - query.start).days
    # 不把不可退款、不同景观或不同容量的房价伪装成原房型加早餐的差价。
    options = [_yuan(r, fx) for r in rate.alternatives if r.breakfast and r.room == rate.room
               and r.refundable == rate.refundable and r.capacity == rate.capacity]
    bundled = min((v for v in options if v is not None), default=None)
    if unit is None:
        return None
    separate = base + unit * count
    detail = f"按 Trip.com 成人早餐 ¥{unit} × {count} 份，另买后约 ¥{separate}"
    if bundled is not None and bundled < separate:
        detail += f"。若含早覆盖全部成人，选同房型含早价约 ¥{bundled}，比另买省 ¥{separate-bundled}"
        return Estimate(name, bundled, detail, True)
    if bundled is not None:
        detail += f"，比同房型含早价少 ¥{bundled-separate}"
    return Estimate(name, separate, detail, False)


def comparison(plans: list[Estimate], query: Search, state: BudgetState | None) -> str:
    """只加用户明确给出的全程分项参考数。预算上限、人均异价项目、套餐和餐费均不可直接相加。"""
    refs = {e.category: e.amount for e in state.expenses
            if e.scope == "total" and e.purpose == "reference"} if state else {}
    names = {"tickets": "门票", "transport": "交通"}
    items = [f"{name} ¥{refs[key]}" for key, name in names.items() if key in refs]
    missing = [name for key, name in names.items() if key not in refs]
    if query.ages:
        missing.append("儿童早餐及同住费用")
    notes = []
    if len(plans) > 1:
        first, second = sorted(plans, key=lambda p: p.total)[:2]
        if first.total < second.total:
            term = "若含早份数足够，" if first.included or second.included else ""
            notes.append(f"{term}按房费和成人早餐，{first.name}比{second.name}约少 ¥{second.total-first.total}。")
    if items and plans:
        # 套餐没有可核实的权益明细时与散买方案严格互斥。下列金额只用于用户自己的试算。
        extra = sum(refs.get(k, 0) for k in names)
        subtotals = "、".join(f"{p.name}约 ¥{p.total+extra}" for p in plans)
        notes.append(f"加上你提供的{'、'.join(items)}参考数，散买小计为{subtotals}。")
    if "package" in refs:
        notes.append(f"你提供的套餐参考价 ¥{refs['package']} 单列，核实覆盖人数、日期和权益后再比较。")
    if not plans:
        missing.append("成人早餐费用或份数")
    if missing:
        notes.append(f"{'、'.join(missing)}待核，未计入。")
    return "".join(notes)
