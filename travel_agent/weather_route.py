"""把用户给出的分日地点映射到行程日序。不能唯一确定的日期宁可空缺。"""
from __future__ import annotations

import re
from datetime import date
from .weather_dates import DAY_LABEL, day_number, dated_stops, _NUMBER
from .trip_duration import trip_duration_days
from .weather_provider import POINTS

CITIES = "|".join(map(re.escape, sorted(POINTS, key=len, reverse=True)))
KNOWN = re.compile(CITIES)
# 排除“从上海出发”“回上海”等仅作为出发点或返程交通的城市。
_TRANSIT = re.compile(rf"(?:从|返回|回到|回|离开)\s*(?:{CITIES})|(?:{CITIES})市?(?:出发|起飞|返程)")
_ORDER = re.compile(r"→|->|—|➡|再去|然后去|接着去|依次|各[一1]天|分别去|、")
_CHANGE = re.compile(rf"(?:改去|改成|改为|换成|换去|目的地改到)\s*({CITIES})")
# 未收录城市仅接受独立地名，之后仍要由地理编码服务确认结果唯一。
_PLACE = re.compile(r"^\s*[:：、.\-]?\s*(?:改去|改成|改为|去|在|到|前往)?([一-龥]{2,5}?)(?:市)?(?=玩|游玩|旅行|旅游|[,，。；、\s]|$)")


def stop_city(part: str) -> str:
    """限定在一个分段内，既不拿酒店地址查天气，也不把换乘前的城市套到目的地。"""
    # 后续的预算、返程和全程偏好可能再次提到其它城市，不能更改这个行程日的归属。
    part = part.strip(" ，,、：:；;。").strip()
    part = re.split(r"[,，。；;、\n]", part, maxsplit=1)[0]
    if change := _CHANGE.search(part):
        return change[1]
    places = list(dict.fromkeys(KNOWN.findall(_TRANSIT.sub("", part))))
    if len(places) == 1:
        return places[0]
    if (not places and not re.search("出发|返程|回家|离开|住址|姓名|联系人|电话|朋友|公司|酒店|地址|爬山|徒步|骑行|博物馆|休息", part)
            and (m := _PLACE.match(part))) and m[1] not in {
        "休息", "自由活动", "博物馆", "室内", "户外", "酒店", "返程", "出发", "待定", "不确定", "回家"
    }:
        return m[1]
    return ""


def city_stays(text: str) -> list[str]:
    """只合计明确分配给不同城市的停留天数，不把乘车人数或整程预算解析为天数。"""
    if DAY_LABEL.search(text):
        return []
    clean = _TRANSIT.sub("", text)
    stays = re.findall(rf"({CITIES})市?\s*(?:玩|停留|待|游玩)?\s*({_NUMBER}天)", clean)
    if len({city for city, _ in stays}) >= 2:
        result = [city for city, span in stays for _ in range(trip_duration_days(span) or 0)]
    elif match := re.search(rf"各\s*({_NUMBER}天)", clean):
        places = list(dict.fromkeys(KNOWN.findall(clean[:match.start()])))
        result = [city for city in places for _ in range(trip_duration_days(match[1]) or 0)] if len(places)>1 else []
    else:
        return []
    return result if 1 < len(result) <= 30 else []


def _segments(text: str, start: date, count: int) -> dict[int, str]:
    """显式日序优先。按日期列举时用首段与出发日的偏移，避免回看时相对日期滚动。"""
    marks = list(DAY_LABEL.finditer(text))
    if marks:
        result = {day_number(m): stop_city(text[m.end():marks[i+1].start() if i+1 < len(marks) else None])
                  for i, m in enumerate(marks) if 1 <= day_number(m) <= count}
        # “明天从上海去杭州，第二天去苏州”中的前段明确指定了第一站。
        if 1 not in result:
            prefix = text[:marks[0].start()]
            if first := re.search(rf"(?:去|前往|抵达|到|明天|今天|后天)\s*({CITIES})", prefix):
                result[1] = first[1]
        return result
    stays = city_stays(text)
    if stays:
        return dict(enumerate(stays, 1)) if len(stays) == count else dict.fromkeys(range(1,count+1), "")
    stops = dated_stops(text, start)
    if stops:
        dated = {(d-stops[0][0]).days+1: stop_city(part) for d, part in stops}
        if any(dated.values()):
            return dated
    # 只有顺序和天数一一对应才分配，避免三天两城时猜测住宿地点。
    cities = KNOWN.findall(_TRANSIT.sub("", text))
    if count > 1 and len(set(cities)) > 1 and (_ORDER.search(text) or re.search(r"去.+?再到",text)):
        if len(cities) == count:
            return dict(enumerate(cities, 1))
        return {i: "" for i in range(1, count + 1)}
    return {}


def daily_route(history: list[str], start: date, count: int, fallback: str,
                titles: dict[int, str] | None = None) -> list[str]:
    """普通确认保留已知路线，单日更正只影响指定天。明确整程换城市时清空旧路线。"""
    route: dict[int, str] = {}
    for text in history:
        if re.search("重新规划新行程|忘掉(?:上次|之前|原来)的行程", text):
            route.clear()
        updates = _segments(text, start, count)
        if updates:
            if len(updates) > 1 or not route:
                route = updates
            else:
                route.update({n: city for n, city in updates.items() if city})
        elif change := _CHANGE.search(text):
            route = dict.fromkeys(range(1, count + 1), change[1])
    # 草案标题可补充用户没有列出城市的日期。只接收已知的唯一城市，禁止外发标题正文。
    hints = {}
    for n, title in (titles or {}).items():
        hits = set(KNOWN.findall(_TRANSIT.sub("", title)))
        if len(hits) == 1:
            hints[n] = hits.pop()
    if not route and len(set(hints.values())) < 2 and fallback:
        return [fallback] * count
    return [route.get(n) or hints.get(n, "") for n in range(1, count + 1)]
