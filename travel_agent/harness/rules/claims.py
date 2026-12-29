"""仅根据本次会话可核实的旅行事实执行。"""

import re
from decimal import Decimal

from ..review import Review


def inventory_claim(r: Review):
    """防止把查询时可订当成已经锁定的库存。"""
    if r.results and (re.search(r"已确认有房|保证有房|一定有房|确保有房|已锁房", r.text)):
        r.block("inventory_claim", "房态仍需确认", "查到的房态只代表查询时刻，没有锁定库存。")


def booking_claim(r: Review):
    """查询只能读取，去掉没有订单依据的代订承诺。"""
    if r.results and (re.search("预订成功|已为你预订|已经帮你订|已出票|订单已生成|扣款成功", r.text)):
        r.block("booking_claim", "未执行预订", "此次只读查价没有创建订单、出票或扣款。")


def false_floor(r: Review):
    """在同一查询中排除缺价和不可用项，再核算最低价。"""
    if r.results and (
        len(r.offers) > 1
        and any(
            o.total > min(v.total for v in r.offers)
            and o.title in s
            and re.search("最便宜|最低价", s)
            and sum(v.title in s for v in r.offers) == 1
            for o in r.offers
            for s in re.split("[。；]", r.text)
        )
    ):
        r.block("false_floor", "纠正最低价推荐", "同组还有更低的可用报价，已按全程价格重新排序。")


def hotel_dates(r: Review):
    """对照原查询识别模型擅自移动入住或离店日期。"""
    if r.results and (
        r.results.query.kind == "hotel"
        and any(
            day != str(r.results.query.start if kind == "入住" else r.results.query.end)
            for day, kind in re.findall(r"(20\d\d-\d\d-\d\d)\s*(入住|离店)", r.text)
        )
    ):
        r.block("hotel_dates", "纠正入住区间", "展示原查询的入住、离店日。改期需要重新查价。")


def party_size(r: Review):
    """识别报价对应的成人数与回答人数不一致。"""
    if r.results and (
        any(int(k) != r.results.query.adults for k in re.findall(r"(\d+)\s*(?:位|名|个)?成人", r.text))
    ):
        r.block("party_size", "核对成人数量", "人数变化会影响价格，请按原人数核对。")


def room_basis(r: Review):
    """禁止将单间搜索描述为多间可订。"""
    if r.results and (
        r.results.query.kind == "hotel"
        and re.search(r"(?:两|[2-9]|[1-9]\d+)\s*间房(?:合计|可订|总价|一共)", r.text)
    ):
        r.block("room_basis", "纠正房间数量", "来源仅覆盖一间房，不能推断多间库存或总价。")


def night_count(r: Review):
    """按离店减入住复算过夜数，纠正把天数当成房晚。"""
    if r.results and (
        r.results.query.kind == "hotel"
        and any(
            int(v) != (r.results.query.end - r.results.query.start).days
            for v in re.findall(r"(?:入住|连住|共)\s*(\d+)\s*晚", r.text)
        )
    ):
        r.block("night_count", "核对实际晚数", "按离店日减去入住日计算晚数，离店日不计房晚。")


def nightly(r: Review):
    """有来源夜价时按夜价字段验证，不用含税总价替代夜价。"""
    if r.results and (
        any(
            o.nightly is not None and o.title in s and int(Decimal(v) * 100) != o.nightly
            for o in r.offers
            for s in re.split("[。；]", r.text)
            for v in re.findall(r"每晚\s*[¥￥]?\s*(\d+(?:\.\d+)?)\s*元", s)
        )
    ):
        r.block("nightly", "纠正每晚与总价混淆", "来源有独立的每晚含税价，已回到整段住宿总价。")


def claim_tax(r: Review):
    """核验已经含税的报价，拦截再次加税的说法。"""
    if r.results and (
        r.results.query.kind == "hotel"
        and re.search(r"(?:还需|需要|必须)另(?:加|付|收)税费", r.text)
        and any(
            o.tax is not None and o.pretax is not None and o.total == o.pretax + o.tax
            for o in r.offers
            if o.title in r.text
        )
    ):
        r.block("claim_tax", "税费不能重复计算", "已核对税前金额与来源税额，含税总额不再加一次税。")


def currency_claim(r: Review):
    """不把人民币报价直接当作美元或其他货币。"""
    if r.results and (
        any(
            o.title in s
            and re.search(r"(?:USD|EUR|美元|欧元|港元|日元|\$)", "".join(s.split()))
            and "折合" not in s
            for s in re.split("[。；]", r.text)
            for o in r.offers
        )
    ):
        r.block("currency_claim", "币种与来源不一致", "来源金额以人民币记录，未按实时汇率换算。")


def refund(r: Review):
    """只有来源标明免费取消时才允许承诺该权益。"""
    if r.results and (
        any(
            o.title in s
            and re.search("可免费取消|支持免费取消|保证免费退", s)
            and not any("免费取消" in t or "免費取消" in t for t in o.labels)
            for o in r.offers
            for s in re.split("[。；]", r.text)
        )
    ):
        r.block("refund", "退改条款缺少依据", "尚未核实取消政策和截止时间，请查看具体房型。")


def breakfast(r: Review):
    """拦截把不明确的套餐描述为含早餐。"""
    if r.results and (
        any(
            o.title in s
            and re.search("含双早|包含早餐|赠送早餐", s)
            and not any(re.search("含早|早餐|雙早|双早", t) and "不含" not in t for t in o.labels)
            for o in r.offers
            for s in re.split("[。；]", r.text)
        )
    ):
        r.block("breakfast", "早餐权益待核实", "当前标签不足以确认早餐份数或是否免费。")


def room_left(r: Review):
    """不把未知库存说成只剩最后几间。"""
    if r.results and (
        any(
            o.title in s and o.remaining != int(n)
            for o in r.offers
            for s in re.split("[。；]", r.text)
            for n in re.findall(r"(?:仅剩|还剩|只剩)\s*(\d+)\s*间", s)
        )
    ):
        r.block("room_left", "余房数量未经核实", "余量以对应房型实时页面为准，不根据未知库存催促预订。")


def cached_claim(r: Review):
    """阻止把历史结果描述为刚刚重新查询。"""
    if r.results and (
        r.results.cached and re.search("刚刚实时查询|已重新查价|现在仍可订|当前实时价", r.text)
    ):
        r.block("cached_claim", "缓存价格不能当实时价", "这是上次的查询结果，核对当前价格请刷新。")


def untrusted_link(r: Review):
    """防止生成未经供应商返回的外部商品地址。"""
    if r.results and (
        any(
            link.rstrip("。，；)") not in {o.link for o in r.offers}
            for link in re.findall(r"https?://[^\s）]+", r.text)
        )
    ):
        r.block("untrusted_link", "移除无来源的预订地址", "请使用本条回复所附的 报价来源链接。")


def hotel_grade(r: Review):
    """星级要取平台等级，不能从住客评分推断。"""
    if r.results and (
        any(
            o.title in s and o.grades != n
            for s in re.split("[。；]", r.text)
            for o in r.offers
            for n, t in enumerate("一二三四五", 1)
            if t + "星级酒店" in s
        )
    ):
        r.block("hotel_grade", "纠正星级与评分混用", "住客评分不同于酒店等级，缺失等级时保留待核实。")


def rating(r: Review):
    """按对应酒店的评分字段核对回答，拒绝跨店错配。"""
    if r.results and (
        any(
            o.title in s and o.score != float(v)
            for s in re.split("[。；]", r.text)
            for o in r.offers
            for v in re.findall(r"评分\s*(\d(?:\.\d+)?)\s*分", s)
        )
    ):
        r.block("rating", "复核住客评分", "评分应与所选酒店的来源一致。")


def supply(r: Review):
    """结果同时有售罄与可用酒店时，不允许模型主推售罄项。"""
    if r.results and (
        any(
            o.availability in {"SOLD_OUT", "UNAVAILABLE", "售罄"}
            and ("推荐入住" + o.title in r.text or "首选" + o.title in r.text)
            for o in r.results.offers
        )
    ):
        r.block("supply", "剔除已标不可用的推荐", "该候选已标为不可用，改为列出同批其他可用结果。")


def stay_diff(r: Review):
    """对同日期两店差价做独立复算，避免模型算错换店成本。"""
    if r.results and (
        any(
            a != b and int(Decimal(delta) * 100) != (a.total - b.total) * (1 if sign == "贵" else -1)
            for a in r.offers
            for b in r.offers
            for sign, delta in re.findall(
                re.escape(a.title) + r"比" + re.escape(b.title) + r"(贵|便宜)\s*(\d+(?:\.\d+)?)\s*元",
                r.text,
            )
        )
    ):
        r.block("stay_diff", "复算更换酒店的差价", "已改用两店相同口径的来源总价，请按实际差额选择。")
