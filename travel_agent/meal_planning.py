"""只对旅途中实际需要的餐次分配点评门店。午餐衔接前后游览，晚餐优先考虑返店。"""
from __future__ import annotations

import re
from unicodedata import normalize
from dataclasses import dataclass
from typing import Literal

from .activity_semantics import ActivityMark, reaches
from .deals.geo import straight_km
from .dining_location import Coordinates
from .models import DayPlan
from .trip_references import MealReference, ReferenceItem
from .turn_intent import Facts

Meal = Literal["lunch", "dinner"]


@dataclass(frozen=True)
class Window:
    day: int
    meal: Meal
    before: str
    after: str
    lodging: bool
    skip: str = ""


def windows(days: list[DayPlan], marks: list[ActivityMark], facts: Facts) -> list[Window]:
    """只接收已核实游览标记。按原文位置恢复同一时段的先后顺序，不按景点字典序。"""
    result = []
    last = max(day.day for day in days)
    for day in days:
        slots = {}
        for period in ("morning", "afternoon", "evening"):
            slot = getattr(day, period)
            visits = [m.place for m in marks if m.day == day.day and m.period == period]
            slots[period] = sorted(visits, key=slot.find) or [""]
        # 结束时段是已确认的旅行边界。正文明确在当地吃过晚饭才返程时保留这顿。
        final = day.day == last
        morning_home = bool(facts.origin and reaches(facts.origin, day.morning))
        lunch = dinner = ""
        if day.day == 1 and facts.start_period != "morning" and not re.search("午餐|午饭", day.afternoon):
            lunch = "下午或晚上才开始行程，不安排当地午餐。"
        if final and (facts.end_period == "morning" or morning_home):
            lunch = "上午已结束行程，不安排当地午餐。"
        home = facts.origin and reaches(facts.origin, day.afternoon)
        local_dinner = re.search(r"(?:晚饭|晚餐)后.{0,10}(?:返|回家)", day.evening + day.afternoon)
        if final and (morning_home or ((home or facts.end_period != "evening") and not local_dinner)):
            dinner = "这时已结束当地行程，不安排当地晚餐。"
        result.append(Window(day.day, "lunch", slots["morning"][-1], slots["afternoon"][0], not final, lunch))
        # 上午游览后可能已经吃饭、回房午休。没有下午游览时，晚餐不从上午景点推算出发位置。
        result.append(Window(day.day, "dinner", slots["afternoon"][-1],
                             slots["evening"][0], not final, dinner))
    return result


@dataclass(frozen=True)
class Match:
    shop: ReferenceItem
    score: float
    reason: str


def match(window: Window, shop: ReferenceItem, points: dict[str, Coordinates],
          hotels: dict[str, Coordinates]) -> Match | None:
    """用两段直线距离衡量衔接便利度。饭后离开的最后一天不把已退房酒店当目的地。"""
    here = points.get(shop.name)
    if not here:
        return None
    legs = []
    why = []
    for label, place in (("餐前", window.before), ("餐后", window.after)):
        if place and place in points and not (label == "餐后" and place == window.before):
            distance = straight_km(*here, *points[place])
            legs.append(distance)
            if label == "餐后":
                why.append(f"饭后去{place}约 {distance:.1f} 公里")
            else:
                why.append(f"从{place}过来约 {distance:.1f} 公里")
    # 未确认入住时只比较候选，不把酒店当已预订。午餐已有前后两个游览点时不假定回酒店。
    near = None
    if hotels and window.lodging and (window.meal == "dinner" or len(legs) < 2):
        near, hotel = min((straight_km(*here, *pos), name) for name, pos in hotels.items())
        if near <= 8:
            why.append(f"离候选住宿 {hotel} 约 {near:.1f} 公里")
    if (legs and max(legs) > 8) or (not legs and (near is None or near > 8)):
        return None
    score = sum(legs) / len(legs) if legs else 0
    if near is not None:
        score += near * (2 if window.meal == "dinner" else 0.35)
    return Match(shop, score, "，".join(why))


def explain(meal: MealReference) -> None:
    """只在这顿已展示的几家店之间比价，不声称全城最低，不把人均折算成家庭餐费。"""
    prices = [s.per_person for s in meal.options if s.per_person]
    if len(prices) < 2 or min(prices) == max(prices):
        return
    for index, item in enumerate(meal.options):
        if item.per_person == min(prices):
            text = f"这餐里人均最低，比最高的一家少 {max(prices) - min(prices)} 元。"
            meal.options[index] = item.model_copy(update={"reason": text + item.reason})


def distinct_shops(shops: list[ReferenceItem], points: dict[str, Coordinates]) -> list[ReferenceItem]:
    """同一点评编号、同名门店或同一位置同一主店名只保留一份，优先有定位证据的记录。"""
    kept = []
    seen: set[str] = set()
    for item in sorted(shops, key=lambda s: s.name not in points):
        label = re.sub(r"\s+", "", normalize("NFKC", item.name)).casefold()
        keys = {"name:" + label}
        if item.url:
            keys.add("url:" + item.url.removesuffix("/photos/album"))
        if point := points.get(item.name):
            # 点评可能同时给出数字与字母编号。高德门牌已校验，同店宣传后缀不能充当另一家。
            brand = re.split(r"[·(]", label)[0]
            keys.add(f"poi:{brand}:{point}")
        if seen.isdisjoint(keys):
            kept.append(item)
        seen.update(keys)
    return kept


def assign(pools: list[list[Match]], slots: list[Window], points: dict[str, Coordinates]) -> list[list[Match]]:
    """对餐次和门店做二分图匹配。每家店全程最多一次，先覆盖每顿，再补第二家和第三家。"""
    # 一个位置对应一顿饭的一个推荐名额。餐厅少的餐次优先，有冲突时允许已安排的店互换。
    owner: dict[str, tuple[int, int]] = {}
    chosen: dict[tuple[int, int], Match] = {}
    by_distance = [sorted(pool, key=lambda m: m.score) for pool in pools]
    # 第二家优先在路程相近的候选中比价，避免为了低人均把明显更远的餐厅排在前面。
    by_price = [sorted(pool, key=lambda m: (int(m.score / 3), m.shop.per_person or 10000, m.score))
                for pool in pools]

    def fill(seat: tuple[int, int], visited: set[str]) -> bool:
        index, turn = seat
        candidates = by_price[index] if turn == 1 else by_distance[index]
        # 能直接选新店时不挪动已有首选。仅在无空闲选项时沿冲突链寻找可替换的店。
        for candidate in sorted(candidates, key=lambda m: m.shop.name in owner):
            key = candidate.shop.name
            if key in visited:
                continue
            visited.add(key)
            if key not in owner or fill(owner[key], visited):
                owner[key] = seat
                chosen[seat] = candidate
                return True
        return False

    def priority(index: int) -> tuple[int, bool, bool]:
        # 可选店数相同，优先覆盖有前后景点的餐次。只有酒店可定位时，优先留给返店晚餐。
        slot = slots[index]
        return (len(pools[index]), slot.before not in points and slot.after not in points,
                slot.meal != "dinner" or not slot.lodging)

    order = sorted(range(len(pools)), key=priority)
    for turn in range(3):
        for index in order:
            fill((index, turn), set())
    return [[chosen[i, turn] for turn in range(3) if (i, turn) in chosen] for i in range(len(pools))]


def allocate(slots: list[Window], shops: list[ReferenceItem], points: dict[str, Coordinates],
             hotels: dict[str, Coordinates], *, roads: list[list[Match]] | None = None) -> list[MealReference]:
    """先为每顿挑首选，再补人均较低和距离合适的备选。全程不重复，不为凑数扩大半径。"""
    meals = []
    pools: list[list[Match]] = []
    shops = distinct_shops(shops, points)
    for index, slot in enumerate(slots):
        # 自驾结果为空也不能再退回原来的直线排序，避免把被路网淘汰的远店重新塞回去。
        if roads is not None:
            pool = roads[index] if not slot.skip else []
        else:
            pool = [] if slot.skip else [m for s in shops if (m := match(slot, s, points, hotels))]
        pools.append(pool)
        context = "优先考虑用餐前后两站之间的距离。"
        if slot.after in points and slot.before not in points:
            context = f"饭后要去{slot.after}，先看离下一站近的店。"
        if slot.before in points and slot.after not in points:
            context = f"逛完{slot.before}再用餐，减少折返。"
        if slot.before not in points and slot.after not in points:
            context = "缺少相邻景点定位，按候选住宿位置选择。"
        if slot.lodging and hotels and slot.meal == "dinner":
            context = "优先考虑晚饭后回候选住宿的距离。"
        if roads is not None:
            context = "按实际驾车路线比较，优先少绕路、离用餐前后地点近的店。"
            if slot.meal == "dinner" and slot.lodging and hotels and not slot.after:
                context = "按游览后开车回候选住宿的路线比较。"
        if not pool:
            context = slot.skip or ("暂未核实到附近或顺路的餐厅。" if roads is not None
                                    else "附近暂无可核实的点评餐厅，未用其他区域的门店补位。")
        meals.append(MealReference(day=slot.day, meal=slot.meal, context=context))

    for meal, pool, selections in zip(meals, pools, assign(pools, slots, points)):
        # 不放宽距离或人均限制。供给不足时说明缺口，避免重复上顿的店或编造替代。
        if pool and not selections:
            meal.context = "附近核实过的门店已列在其他餐次，暂无其他合适选择。"
        elif len(selections) == 1:
            meal.context += "这餐只找到一家符合条件且不重复的店。"
        for choice in sorted(selections, key=lambda m: m.score):
            meal.options.append(choice.shop.model_copy(update={"reason": choice.reason + "。"}))
        explain(meal)
    return meals
