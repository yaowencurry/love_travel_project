"""按明确条件在已有候选中执行，不再联网。"""

from ..routing import Work


def optimal_cost(w: Work):
    """缺价排在最后。"""
    if w.source.query.kind != "hotel" or "按价格从低到高排" not in w.text:
        return

    def metric(o):
        return o.total

    w.rows.sort(key=lambda o: (metric(o) is None, metric(o)))
    w.note("optimal_cost", "先看有价的最低报价", "缺价排在最后。")


def optimal_reputation(w: Work):
    """同分优先看点评数量。"""
    if w.source.query.kind != "hotel" or "按评分从高到低排" not in w.text:
        return

    def metric(o):
        return (-o.score, -(o.reviews or 0)) if o.score is not None else None

    w.rows.sort(key=lambda o: (metric(o) is None, metric(o)))
    w.note("optimal_reputation", "按口碑和可信度排序", "同分优先看点评数量。")


def optimal_location(w: Work):
    """按来源距离排序，不当作驾车时间。"""
    if w.source.query.kind != "hotel" or "按离搜索中心由近到远排" not in w.text:
        return

    def metric(o):
        return o.distance

    w.rows.sort(key=lambda o: (metric(o) is None, metric(o)))
    w.note("optimal_location", "按参考点距离排序", "按来源距离排序，不当作驾车时间。")


def optimal_value(w: Work):
    """每百元对应评分仅供性价比对比。"""
    if w.source.query.kind != "hotel" or "按每百元评分从高到低排" not in w.text:
        return

    def metric(o):
        return -o.score / o.total if o.score and o.total else None

    w.rows.sort(key=lambda o: (metric(o) is None, metric(o)))
    w.note("optimal_value", "按同等房费的评分收益排序", "每百元对应评分仅供性价比对比。")
