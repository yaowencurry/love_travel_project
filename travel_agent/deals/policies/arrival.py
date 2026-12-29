"""到达与入住。只对已查到的候选执行，不会触发下单或重新联网。"""

from datetime import datetime

from ..adapters import CENTERS
from ..air import CODES
from ..compare import Board, amount, money, number, registry
from ..rail import station


def inbound(b: Board):
    """只拼同日抵达同城的单成人单程。保留的不同交通是选项，不会全部计费。"""
    city = station(b.q.destination.removesuffix("市"))
    if b.q.adults != 1 or b.q.ages:
        raise ValueError("多人或儿童票计价待核实，目前只能合并单成人。")
    options = []
    for group in b.r.related:
        q = group.query
        if q.kind == "hotel" or q.adults != 1 or q.ages:
            continue
        for o in group.offers:
            if o.mismatch or o.kind != q.kind or o.reach[:10] != str(b.q.start):
                continue
            if (
                o.availability.upper() in {"SOLD_OUT", "UNAVAILABLE", "售罄"}
                or o.total is None
            ):
                continue
            # 不能仅按地名前缀拼接，例如杭州湾和杭州。未知机场不推定所属城市。
            if q.kind == "train":
                if city not in CENTERS or station(o.arrival) not in {
                    city + s for s in ("", "东", "南", "西", "北", "站", "虹桥")
                }:
                    continue
            elif not CODES.get(city) or o.arrival not in {
                CODES[city],
                *{"上海": ["PVG"], "北京": ["PEK", "PKX"], "东京": ["NRT", "HND"]}.get(
                    city, []
                ),
            }:
                continue
            options.append(o)
    if not options:
        raise ValueError("请先保留入住日抵达同城且有报价的单人车票或机票。")
    b.rows = [o for o in b.priced() if o.availability in {"AVAILABLE", "QUOTED"}]
    if not b.rows:
        raise ValueError("当前没有可核实的房价。")
    return sorted(options, key=lambda o: o.total)


def pair(b: Board):
    t = inbound(b)[0]
    b.say(
        f"单人去程取 {t.title} {money(t.total)}（{t.departure} → {t.arrival}），另加一间房费。均为参考价，不含返程。"
    )
    return t


def arrival_time(o):
    return (
        datetime.fromisoformat(o.reach).time().hour * 60
        + datetime.fromisoformat(o.reach).time().minute
    )


def clock(text: str):
    dt = datetime.strptime(text, "%H:%M")
    return dt.hour * 60 + dt.minute


def combine_trip(b: Board):
    """从保留报价中匹配入住当天到达同城的最低单人交通价，每次只加一项。"""
    t = pair(b)
    b.rank(lambda o: o.total + t.total)
    b.show(lambda o: "房费加去程 " + money(o.total + t.total))


def package_cap(b: Board):
    """输入含住宿和去程的上限，逐店计算可搭配的交通选项数。"""
    ts = inbound(b)
    limit = amount(b.v)
    b.keep(lambda o: o.total + ts[0].total <= limit)
    b.say(f"符合上限 {len(b.rows)} 家，按去程加住宿核对。")
    b.show(lambda o: f"可搭配 {sum(t.total + o.total <= limit for t in ts)} 条去程")


def arrival_deadline(b: Board):
    """输入最晚入住时间和到店接驳分钟，找出赶得上的最低价车次或航班。"""
    ts = inbound(b)
    end, transfer = b.fields(2)
    limit = clock(end) - number(transfer, 0, 1440)
    best = next((t for t in ts if arrival_time(t) <= limit), None)
    b.say(
        "入住截止前可选："
        + (best.title + " " + money(best.total) if best else "没有符合的交通，需改时间")
    )
    if best:
        b.show(lambda o: "合计 " + money(best.total + o.total))


def bag_wait(b: Board):
    """输入酒店允许入住时刻与接驳分钟，计算早到后的空档。"""
    ts = inbound(b)
    start, transfer = b.fields(2)
    for t in ts:
        gap = clock(start) - arrival_time(t) - int(number(transfer, 0, 1440))
        b.say(
            f"{t.title} 行李寄存："
            + (f"提前约 {gap} 分钟到店，可先询问寄存" if gap > 0 else "预计不早到")
        )


def first_evening(b: Board):
    """输入开场、接驳、办理入住分钟，比较各交通方案剩余的首日准备时间。"""
    ts = inbound(b)
    start, transfer, check = b.fields(3)
    for t in ts:
        spare = (
            clock(start)
            - arrival_time(t)
            - int(number(transfer, 0, 1440) + number(check, 0, 1440))
        )
        b.say(
            f"{t.title} 首日余量 {spare} 分钟" + ("，建议调活动" if spare < 0 else "")
        )


def earliest_cost(b: Board):
    """计算从最低价改成最早到达的去程会多花多少，列出时间收益。"""
    ts = inbound(b)
    first = min(ts, key=arrival_time)
    b.say(
        "早到方案 "
        + first.title
        + f"，相较最低价早 {arrival_time(ts[0]) - arrival_time(first)} 分钟，多付 "
        + money(first.total - ts[0].total)
    )


def origin_check(b: Board):
    """从同日到达的报价中锁定实际出发站或机场，防止拼错城市。"""
    ts = inbound(b)
    chosen = next((t for t in ts if station(t.departure) == station(b.v)), None)
    if not chosen:
        raise ValueError("没有此站匹配的去程。")
    b.say("指定出发地 " + chosen.departure + " · " + chosen.title)
    b.show(lambda o: "单人住行 " + money(chosen.total + o.total))


def stay_share(b: Board):
    """比较交通与住宿各自占去程加住宿预算的比例，定位值得压缩的开支。"""
    t = pair(b)
    b.show(
        lambda o: (
            f"住宿占比 {o.total / (o.total + t.total):.1%}，去程占比 {t.total / (o.total + t.total):.1%}"
            if o.total + t.total
            else "住宿占比待核实"
        )
    )


bind = registry("到达与入住", ["hotel"])
rules = [
    bind(
        "combine_trip",
        "合并去程和酒店",
        "从保留报价中匹配入住当天到达同城的最低单人交通价，每次只加一项",
        "",
        combine_trip,
    ),
    bind(
        "package_cap",
        "只看总额内的组合",
        "输入含住宿和去程的上限，逐店计算可搭配的交通选项数",
        "900",
        package_cap,
    ),
    bind(
        "arrival_deadline",
        "最晚入住倒推交通",
        "输入最晚入住时间和到店接驳分钟，找出赶得上的最低价车次或航班",
        "21:00|40",
        arrival_deadline,
    ),
    bind(
        "bag_wait",
        "估算寄存行李时间",
        "输入酒店允许入住时刻与接驳分钟，计算早到后的空档",
        "14:00|30",
        bag_wait,
    ),
    bind(
        "first_evening",
        "保住首日晚间活动",
        "输入开场、接驳、办理入住分钟，比较各交通方案剩余的首日准备时间",
        "19:30|45|20",
        first_evening,
    ),
    bind(
        "earliest_cost",
        "早到要多付多少",
        "计算从最低价改成最早到达的去程会多花多少，列出时间收益",
        "",
        earliest_cost,
    ),
    bind(
        "origin_check",
        "锁定去程出发站",
        "从同日到达的报价中锁定实际出发站或机场，防止拼错城市",
        "上海虹桥",
        origin_check,
    ),
    bind(
        "stay_share",
        "看住行支出占比",
        "比较交通与住宿各自占去程加住宿预算的比例，定位值得压缩的开支",
        "",
        stay_share,
    ),
]
