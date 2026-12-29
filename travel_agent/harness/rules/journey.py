"""对齐实际车次、航班与住宿资料，对冲突项退回至来源口径。"""

import re

from ..review import Review


def named(r: Review):
    """一条断言只与其点名的单一商品核对，不拿 A 航班的字段校验 B。"""
    for line in re.split(r"[。；！\n]", r.text):
        rows = [o for o in r.offers if o.title in line]
        if len(rows) == 1:
            yield rows[0], line


def depart_guard(r: Review):
    """上车站与车票不符，按车次详情核对。"""
    if not r.results or r.results.query.kind != "train":
        return
    for o, line in named(r):
        if (m := re.search(r"从([一-龥]{2,10})站(?:出发|上车)", line)) and m[1].removesuffix(
            "站"
        ) != o.departure.removesuffix("站"):
            r.block("depart_guard", "纠正上错车站风险", "上车站与车票不符，按车次详情核对。")
            return


def rail_arrival(r: Review):
    """同城车站不可互代，下车后需按票面重新安排接驳。"""
    if not r.results or r.results.query.kind != "train":
        return
    for o, line in named(r):
        if (m := re.search(r"在([一-龥]{2,10})站下车", line)) and m[1].removesuffix(
            "站"
        ) != o.arrival.removesuffix("站"):
            r.block("rail_arrival", "复核下车地点", "同城车站不可互代，下车后需按票面重新安排接驳。")
            return


def departure_clock(r: Review):
    """所述开车时刻与票面不符，请按出发站时间安排。"""
    if not r.results or r.results.query.kind != "train":
        return
    for o, line in named(r):
        if (m := re.search(r"(\d{2}:\d{2})\s*(?:发车|开车)", line)) and m[1] != o.leave[11:16]:
            r.block("departure_clock", "复核发车时刻", "所述开车时刻与票面不符，请按出发站时间安排。")
            return


def overnight_guard(r: Review):
    """实际抵达日不同，首日行程与住宿需要重新核对。"""
    if not r.results or r.results.query.kind != "train":
        return
    for o, line in named(r):
        if re.search("当天抵达|当日抵达|当日到达", line) and o.reach[:10] != str(r.results.query.start):
            r.block("overnight_guard", "跨夜不能当日到达", "实际抵达日不同，首日行程与住宿需要重新核对。")
            return


def seat_guard(r: Review):
    """未在该车次披露的席别中找到所述座席。"""
    if not r.results or r.results.query.kind != "train":
        return
    for o, line in named(r):
        if (m := re.search(r"(?:保证有|提供|含有)([一二]等座|硬卧|软卧|商务座|硬座)", line)) and m[
            1
        ] not in o.seats:
            r.block("seat_guard", "撤回无依据的座席承诺", "未在该车次披露的席别中找到所述座席。")
            return


def switch_guard(r: Review):
    """需要按实际换乘次数预留换车时间。"""
    if not r.results or r.results.query.kind != "train":
        return
    for o, line in named(r):
        if ("无需换乘" in line or "不用换车" in line) and o.transfers != 0:
            r.block("switch_guard", "核对换乘次数", "需要按实际换乘次数预留换车时间。")
            return


def duration_guard(r: Review):
    """以来源提供的总分钟数为准，不把单段时间当作全程。"""
    if not r.results or r.results.query.kind != "train":
        return
    for o, line in named(r):
        if (m := re.search(r"全程耗时\s*(\d{1,4})\s*分钟", line)) and int(m[1]) != o.duration:
            r.block(
                "duration_guard", "核对列车实际耗时", "以来源提供的总分钟数为准，不把单段时间当作全程。"
            )
            return


def airport_guard(r: Review):
    """出发和降落机场组合与来源不符。"""
    if not r.results or r.results.query.kind != "flight":
        return
    for o, line in named(r):
        if (m := re.search(r"从([A-Z]{3})(?:到|飞往)([A-Z]{3})", line)) and (
            o.departure,
            o.arrival,
        ) != m.groups():
            r.block("airport_guard", "纠正机场混淆", "出发和降落机场组合与来源不符。")
            return


def terminal_guard(r: Review):
    """不能拿同城其他机场的航站楼安排值机。"""
    if not r.results or r.results.query.kind != "flight":
        return
    for o, line in named(r):
        if (m := re.search(r"(T\d[A-Z]?)航站楼值机", line)) and o.terminal != m[1]:
            r.block("terminal_guard", "核对值机航站楼", "不能拿同城其他机场的航站楼安排值机。")
            return


def baggage_guard(r: Review):
    """未取得含免费托运的明确规则。"""
    if not r.results or r.results.query.kind != "flight":
        return
    for o, line in named(r):
        if re.search("含免费托运|可免费托运", line) and "免费托运" not in o.baggage:
            r.block("baggage_guard", "不承诺免费托运", "未取得含免费托运的明确规则。")
            return


def nonstop_guard(r: Review):
    """存在中转或缺少相关信息，不能承诺直飞。"""
    if not r.results or r.results.query.kind != "flight":
        return
    for o, line in named(r):
        if re.search("是直飞|全程直飞|直达无中转", line) and o.transfers != 0:
            r.block("nonstop_guard", "纠正中转航班直飞误报", "存在中转或缺少相关信息，不能承诺直飞。")
            return


def landing_clock(r: Review):
    """落地时间与来源不一致，接机安排需调整。"""
    if not r.results or r.results.query.kind != "flight":
        return
    for o, line in named(r):
        if (m := re.search(r"(\d\d:\d\d)\s*(?:落地|降落)", line)) and m[1] != o.reach[11:16]:
            r.block("landing_clock", "落地时刻以到达地为准", "落地时间与来源不一致，接机安排需调整。")
            return


def flight_date(r: Review):
    """起飞日不能套用其他日期的报价。"""
    if not r.results or r.results.query.kind != "flight":
        return
    for o, line in named(r):
        if (m := re.search(r"(\d{4}-\d\d-\d\d)\s*起飞", line)) and m[1] != o.leave[:10]:
            r.block("flight_date", "核对航班实际出发日", "起飞日不能套用其他日期的报价。")
            return


def air_roundtrip(r: Review):
    """单程来源不含返程航班和返程价格。"""
    if not r.results or r.results.query.kind != "flight":
        return
    for o, line in named(r):
        if re.search("包含往返|往返总价", line) and "单程" in o.basis:
            r.block("air_roundtrip", "纠正往返票口径", "单程来源不含返程航班和返程价格。")
            return


def hotel_address(r: Review):
    """实际酒店地址未支持所述片区。"""
    if not r.results or r.results.query.kind != "hotel":
        return
    for o, line in named(r):
        if (m := re.search(r"位于([一-龥]{2,6}区)", line)) and m[1] not in o.address:
            r.block("hotel_address", "纠正住宿片区", "实际酒店地址未支持所述片区。")
            return


def review_size(r: Review):
    """住客评分与点评数须分开核实。"""
    if not r.results or r.results.query.kind != "hotel":
        return
    for o, line in named(r):
        if (m := re.search(r"(\d{1,8})\s*条点评", line)) and int(m[1]) != o.reviews:
            r.block("review_size", "纠正点评样本量", "住客评分与点评数须分开核实。")
            return


def walking_distance(r: Review):
    """搜索中心距离不能直接换成已核实的步行时间。"""
    if not r.results or r.results.query.kind != "hotel":
        return
    for o, line in named(r):
        if re.search(r"步行(?:只要|仅需|只需)\d+分钟", line) and line not in r.request:
            r.block("walking_distance", "撤回步行距离推断", "搜索中心距离不能直接换成已核实的步行时间。")
            return


def frontdesk(r: Review):
    """没有晚到入住保证，凌晨抵达需要直接核实。"""
    if not r.results or r.results.query.kind != "hotel":
        return
    for o, line in named(r):
        if "保证24小时办理入住" in line and not any("24小时办理入住" in v for v in o.labels):
            r.block("frontdesk", "前台营业时间待确认", "没有晚到入住保证，凌晨抵达需要直接核实。")
            return
