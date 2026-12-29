"""指定日期与场次的门票事实。手工信息保留来源，不购买、不抓取用户给出的网址。"""

from datetime import UTC, date, datetime, timedelta
from typing import get_args

from .core import result, split, terms
from .memory import recall
from .models import Command, Option, Status, Ticket, Trip


def now() -> datetime:
    return datetime.now(UTC)


def record(
    t: Trip,
    place: str,
    state: Status,
    day: str = "",
    slot: str = "",
    source: str = "用户提供",
    left: int | None = None,
    price: int | None = None,
) -> Ticket:
    """同一票种仅更新匹配的场次，不以某一场次售罄推断全天无票。"""
    if state not in get_args(Status):
        raise ValueError("票况可填有票、售罄、不足、未开售、闭馆、失败或未知。")
    day = date.fromisoformat(day).isoformat() if day else t.date_key
    item = Ticket(
        place=place,
        state=state,
        day=day,
        slot=slot,
        source=source,
        checked=now().isoformat(),
        left=left,
        price=price,
    )
    t.tickets = [
        r for r in t.tickets if (r.place, r.day, r.slot) != (place, day, slot)
    ] + [item]
    return item


def ticket(t: Trip, key: str) -> Ticket:
    """同一地点有多个场次时需要完整信息，避免改到错误的日期。"""
    matches = [
        r
        for r in t.tickets
        if key in (r.place, f"{r.place}/{r.day}/{r.slot}".rstrip("/"))
    ]
    if len(matches) != 1:
        raise ValueError("请填写唯一的地点或地点/日期/场次。")
    return matches[0]


def status(t: Trip, row: Ticket) -> Status:
    """余票有时效性。过期的成功结果降为待核实，绝不从失败推导售罄。"""
    if row.state in ("有票", "不足", "售罄"):
        try:
            age = now() - datetime.fromisoformat(row.checked)
            if not timedelta() <= age <= timedelta(hours=2):
                return "未知"
        except (ValueError, TypeError):
            return "未知"
        if row.left is not None:
            return "售罄" if row.left == 0 else "不足" if row.left < t.group else "有票"
    return row.state


def applies(t: Trip, row: Ticket) -> bool:
    return not row.day or not t.date_key or row.day == t.date_key


def blocked(t: Trip) -> list[str]:
    """部分场次售罄仍可考虑改时间，整日不可用才排除地点。"""
    return [
        r.place
        for r in t.tickets
        if applies(t, r)
        and not r.slot
        and status(t, r) in ("售罄", "闭馆", "不足")
        and (not r.day or r.day == t.date_key)
    ]


def option(t: Trip, key: str) -> Option:
    for o in t.options:
        if o.name == key:
            return o
    raise ValueError("请先登记备选地点。")


def rank(c: Command) -> list[Option]:
    """先过滤硬约束，再按兴趣、转场、价格排序。未知的价格不能按免费处理。"""
    t = c.trip
    excluded = set(
        t.excluded
        + blocked(t)
        + [p.name for p in t.picks if p.verdict == "拒绝" and p.exposed]
    )
    prefs = recall(c, semantic=c.op == "turn")
    ranked = []
    for o in t.options:
        if o.name in excluded:
            continue
        if any(m.key == "避开" and any(tag in m.text for tag in o.tags) for m in prefs):
            continue
        if any(x not in o.tags for x in t.required) or set(t.forbidden).intersection(
            o.tags
        ):
            continue
        if t.max_cost is not None and (o.cost is None or o.cost * t.group > t.max_cost):
            continue
        if t.max_ride is not None and (o.ride is None or o.ride > t.max_ride):
            continue
        if t.window is not None and (
            o.stay is None or o.ride is None or o.stay + o.ride > t.window
        ):
            continue
        score = sum(m.weight for m in prefs if any(tag in m.text for tag in o.tags))
        score += 100 if o.name in t.pinned else 0
        score -= (
            50 if c.profile.enabled and not t.ignore and o.name in c.profile.seen else 0
        )
        score -= o.ride if o.ride is not None else 60
        score -= o.cost // 10 if o.cost is not None else 30
        ranked.append(o.model_copy(update={"score": score}))
    return sorted(ranked, key=lambda o: -o.score)


def alternative(c: Command, place: str) -> str:
    """有明确候选才给出具体替代，否则交由对话按实际目的地寻找。"""
    choices = [o for o in rank(c) if o.name != place]
    if not choices:
        return "可换时段或改为附近免预约活动，请在对话中补充地点和时间。"
    return (
        "建议改去" + "、".join(o.name for o in choices[:3]) + "，余票与开放时间待核实。"
    )


def register_option(t: Trip, value: str) -> Option:
    """备选按名称更新，空缺值用问号表达，保留实际的零价格。"""
    name, tags, cost, ride, stay = split(value, 5)
    item = Option(
        name=name,
        tags=terms(tags),
        cost=None if cost == "?" else int(cost),
        ride=None if ride == "?" else int(ride),
        stay=None if stay == "?" else int(stay),
    )
    t.options = [x for x in t.options if x.name != name] + [item]
    return item


def replace_stop(c: Command, old: str, new: str):
    """只替换受影响的一站，保留原顺序和上次路线，供用户撤回。"""
    t = c.trip
    if old not in t.route or old in t.pinned or new in t.route:
        raise ValueError("原站不在路线中、已固定或新站已存在。")
    if new not in [o.name for o in rank(c)]:
        raise ValueError("该备选不满足当前条件。")
    t.previous = t.route[:]
    t.route[t.route.index(old)] = new
    return result(c, "已调整本机路线：" + "→".join(t.route) + "。票况待核实，未预订。")


def set_limit(c: Command, kind: str, value: int):
    """同一条件更新时仅保留一个有效值，避免重复条件向模型传达相反要求。"""
    if value < 0:
        raise ValueError("上限不能小于零。")
    if kind == "门票":
        c.trip.max_cost = value
    elif kind == "转场":
        c.trip.max_ride = value
    else:
        c.trip.window = value
    return result(c, f"{kind}上限{value}")
