"""将对话中的明确酒店筛选条件落实到原始商品上，在模型读取前生效。"""

import re

from ...deals.compare import amount
from ..routing import Work


def stay_total(w: Work):
    """直接过滤超出整段房费上限的选项，不按单晚误判。"""
    if w.source.query.kind != "hotel":
        return
    if m := re.search(
        r"(?:全程房费|住宿总价|酒店总价)(?:不超过|最多|上限)\s*(\d{1,7}(?:\.\d{1,2})?)\s*元", w.text
    ):
        w.select(
            "stay_total",
            "按整段住宿预算查房",
            "只计算已知的一间全程含税价",
            lambda o: o.total is not None and o.total <= amount(m[1]),
        )


def night_cap(w: Work):
    """用全程含税总额和实际晚数核算每晚均价。"""
    if w.source.query.kind != "hotel":
        return
    if m := re.search(r"(?:平均每晚|每晚均价)(?:不超过|最多|上限)\s*(\d{1,7})\s*元", w.text):
        w.select(
            "night_cap",
            "按平均夜价筛选",
            "总额按实际晚数折算，不承诺每晚同价",
            lambda o: (
                o.total is not None
                and o.total <= amount(m[1]) * (w.source.query.end - w.source.query.start).days
            ),
        )


def require_refund(w: Work):
    """合并简繁标签并排除不明确的退改政策。"""
    if w.source.query.kind != "hotel":
        return
    if re.search("只看免费取消|必须能免费取消|只要可免费取消", w.text):
        w.select(
            "require_refund",
            "只保留明确可取消方案",
            "仅根据来源的免费取消标签，截止时间需复核",
            lambda o: any(t in ("免费取消", "免費取消", "可免费取消") for t in o.labels),
        )


def breakfast_filter(w: Work):
    """筛掉未标明提供早餐以及明确不含餐的房源。"""
    if w.source.query.kind != "hotel":
        return
    if re.search("必须含早|只看含早|一定要有早餐", w.text):
        w.select(
            "breakfast_filter",
            "早餐随房核对",
            "不含早及需要加购的不计",
            lambda o: any(
                re.search("含.*早|赠送早餐", t) and not re.search("不含|未含|另付|加购", t)
                for t in o.labels
            ),
        )


def hotel_rating(w: Work):
    """把客评和酒店等级分开比较，缺评分的不能当作达标。"""
    if w.source.query.kind != "hotel":
        return
    if m := re.search(r"(?:住客评分|酒店评分)(?:至少|不低于)\s*([0-5](?:\.\d)?)", w.text):
        w.select(
            "hotel_rating",
            "按住客评分执行门槛",
            "使用平台五分制住客评分",
            lambda o: o.score is not None and o.score >= float(m[1]),
        )


def rating_sample(w: Work):
    """拒绝用少量点评的高分房源冒充稳定口碑。"""
    if w.source.query.kind != "hotel":
        return
    if m := re.search(r"至少\s*(\d{1,8})\s*条(?:评论|点评)", w.text):
        w.select(
            "rating_sample",
            "口碑样本数门槛",
            "仅使用明确的历史点评数量",
            lambda o: o.reviews is not None and o.reviews >= int(m[1]),
        )


def stay_district(w: Work):
    """在查询城市内核对来源地址是否实际包含指定区名。"""
    if w.source.query.kind != "hotel":
        return
    if m := re.search(r"(?:只住|限定在)([一-龥]{1,8}区)(?:[，。 ]|$)", w.text):
        w.select(
            "stay_district",
            "酒店行政区匹配",
            "用酒店地址核实行政区，不按店名猜测",
            lambda o: m[1] in o.address,
        )


def exclude_hotel(w: Work):
    """用户明确排除某家时同步移出模型候选与结果页。"""
    if w.source.query.kind != "hotel":
        return
    if names := [
        o.title for o in w.rows if any(t + o.title in w.text for t in ("排除", "不住", "不要推荐"))
    ]:
        w.select(
            "exclude_hotel",
            "按本轮点名排除酒店",
            "已排除本轮点名的酒店，不写入长期偏好",
            lambda o: o.title not in names,
        )


def stock_filter(w: Work):
    """允许用户避开已标最后一间的房源，未知余量单独处理。"""
    if w.source.query.kind != "hotel":
        return
    from ...deals.occupancy import minimum_stock

    limit = minimum_stock(w.text)
    if limit:
        title = "移除仅剩一间的住宿" if limit == 2 else f"至少剩余 {limit} 间的住宿"
        w.select(
            "stock_filter",
            title,
            "仅核对已知余量，按一间房查价",
            lambda o: o.remaining is not None and o.remaining >= limit,
        )


def cleanliness(w: Work):
    """按清洁项而非酒店综合分落实卫生需求。"""
    if w.source.query.kind != "hotel":
        return
    if m := re.search(r"清洁分(?:至少|不低于)\s*([0-5](?:\.\d)?)", w.text):
        w.select(
            "cleanliness",
            "清洁分单独达标",
            "仅使用已披露的清洁分项",
            lambda o: o.subs.get("CLEANLINESS", -1) >= float(m[1]),
        )
