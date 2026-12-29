"""单人行程预算。只对已查到的候选执行，不会触发下单或重新联网。"""

from ..compare import Board, amount, money, number, registry
from .arrival import pair


def days(b: Board):
    """入住与离店均按占用一个日历日预留餐费等费用。"""
    return (b.q.end - b.q.start).days + 1


def daily_wallet(b: Board):
    """输入总预算与预留返程金额，余款按入住到离店的日历天数分摊。"""
    t = pair(b)
    cap, back = b.fields(2)
    left = amount(cap) - amount(back) - t.total
    b.show(
        lambda o: (
            "每天可用 " + money((left - o.total) // days(b))
            if o.total <= left
            else "已超支 " + money(o.total - left)
        )
    )


def dining_wallet(b: Board):
    """输入总额及每日餐费底线，扣除去程和住宿后保留餐费足够的选择。"""
    t = pair(b)
    cap, food = b.fields(2)
    reserve = days(b) * amount(food)
    b.say("餐费预留 " + money(reserve) + "，未扣返程及其他费用")
    b.keep(lambda o: o.total + t.total + reserve <= amount(cap))


def spending_buckets(b: Board):
    """输入总额、门票总额、每日市内交通，显示扣除住行后的余款或缺口。"""
    t = pair(b)
    cap, entry, ride = b.fields(3)
    rest = amount(cap) - amount(entry) - amount(ride) * days(b) - t.total
    b.show(
        lambda o: (
            "扣除住行、门票和市内交通后"
            + ("剩 " if rest >= o.total else "缺 ")
            + money(abs(rest - o.total))
        )
    )


def emergency_travel(b: Board):
    """输入总额和希望保留的百分比，显示能否覆盖住行及机动金。"""
    t = pair(b)
    cap, ratio = b.fields(2)
    pad = round(amount(cap) * number(ratio, 0, 100) / 100)
    b.say("机动金 " + money(pad))
    b.show(
        lambda o: (
            "机动金足额"
            if o.total + t.total + pad <= amount(cap)
            else "机动金或住行缺口 " + money(o.total + t.total + pad - amount(cap))
        )
    )


def upgrade_room(b: Board):
    """按最高住行总额列出相对最便宜酒店的升级差价和剩余额度。"""
    t = pair(b)
    base = min(o.total for o in b.rows)
    lim = amount(b.v) - t.total
    b.keep(lambda o: o.total <= lim)
    b.show(
        lambda o: (
            "升级差价 " + money(o.total - base) + "，还可用 " + money(lim - o.total)
        )
    )


def price_shock(b: Board):
    """输入房价涨幅、票价涨幅及总上限，识别两个价格一起上涨的风险。"""
    t = pair(b)
    room, ride, cap = b.fields(3)

    def stressed(o):
        return round(o.total * (1 + number(room, 0, 500) / 100)) + round(
            t.total * (1 + number(ride, 0, 500) / 100)
        )

    b.show(
        lambda o: (
            "涨价后合计估算 "
            + money(stressed(o))
            + ("，有超支风险" if stressed(o) > amount(cap) else "，仍在上限内")
        )
    )


def refund_reserve(b: Board):
    """输入手头可用金额和未到账退款，计算重新买去程和房间时的即时缺口。"""
    t = pair(b)
    cash, wait = b.fields(2)
    for o in b.rows:
        gap = o.total + t.total - amount(cash)
        b.note(
            o,
            "退款到账前"
            + ("够用" if gap <= 0 else "缺 " + money(gap))
            + (
                "，到账仍缺 " + money(gap - amount(wait))
                if gap > amount(wait)
                else "，到账后可覆盖"
            ),
        )


def cash_schedule(b: Board):
    """输入假设预付房费百分比，去程先付，列出当前与到店的两笔预计开销。"""
    t = pair(b)

    def deposit(o):
        return round(o.total * number(b.v, 0, 100) / 100)

    b.show(
        lambda o: (
            "预计先付 "
            + money(t.total + deposit(o))
            + "，到店再付 "
            + money(o.total - deposit(o))
            + "，以实际预付条款为准"
        )
    )


def one_itinerary(b: Board):
    """勾选唯一酒店，列出确切车站、到达时间、入住区间、分项价格和待核项目。"""
    t = pair(b)
    chosen = b.selected()
    if len(chosen) != 1:
        raise ValueError("请仅勾选一家有报价的酒店。")
    o = chosen[0]
    b.rows = chosen
    b.say(
        f"核价清单：{t.title} {t.departure}→{t.arrival}，{t.reach} 到达，{money(t.total)}。{b.q.start} 至 {b.q.end} {o.title} {money(o.total)}，共 {money(o.total + t.total)}。待核席别、退改和房型。"
    )


bind = registry("单人行程预算", ["hotel"])
rules = [
    bind(
        "daily_wallet",
        "反推每天可用生活费",
        "输入总预算与预留返程金额，余款按入住到离店的日历天数分摊",
        "2000|150",
        daily_wallet,
    ),
    bind(
        "dining_wallet",
        "保障每日餐饮额度",
        "输入总额及每日餐费底线，扣除去程和住宿后保留餐费足够的选择",
        "1800|180",
        dining_wallet,
    ),
    bind(
        "spending_buckets",
        "安排门票与市内交通",
        "输入总额、门票总额、每日市内交通，显示扣除住行后的余款或缺口",
        "1800|240|80",
        spending_buckets,
    ),
    bind(
        "emergency_travel",
        "预留机动金",
        "输入总额和希望保留的百分比，显示能否覆盖住行及机动金",
        "1500|20",
        emergency_travel,
    ),
    bind(
        "upgrade_room",
        "给升级住宿设上限",
        "按最高住行总额列出相对最便宜酒店的升级差价和剩余额度",
        "1200",
        upgrade_room,
    ),
    bind(
        "price_shock",
        "压测交通和房价同时上涨",
        "输入房价涨幅、票价涨幅及总上限，识别两个价格一起上涨的风险",
        "10|25|1000",
        price_shock,
    ),
    bind(
        "refund_reserve",
        "退改垫付资金检查",
        "输入手头可用金额和未到账退款，计算重新买去程和房间时的即时缺口",
        "900|300",
        refund_reserve,
    ),
    bind(
        "cash_schedule",
        "按付款阶段准备资金",
        "输入假设预付房费百分比，去程先付，列出当前与到店的两笔预计开销",
        "30",
        cash_schedule,
    ),
    bind(
        "one_itinerary",
        "生成一份住行核价清单",
        "勾选唯一酒店，列出确切车站、到达时间、入住区间、分项价格和待核项目",
        "",
        one_itinerary,
    ),
]
