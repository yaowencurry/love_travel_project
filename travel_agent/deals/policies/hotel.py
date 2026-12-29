"""找酒店。只对已查到的候选执行，不会触发下单或重新联网。"""

from ..compare import Board, amount, money, number, registry, words


def max_nightly(b: Board):
    """按每晚报价过滤，缺少夜价的单独跳过。"""
    cap = amount(b.v)
    b.keep(lambda o: o.nightly is not None and o.nightly <= cap)
    b.show(lambda o: "每晚报价 " + money(o.nightly))


def stay_cap(b: Board):
    """按完整住宿的总额判断，标出剩余可用金额。"""
    cap = amount(b.v)
    b.keep(lambda o: o.total is not None and o.total <= cap)
    b.show(lambda o: "剩余 " + money(cap - o.total))


def grade(b: Board):
    """区分平台钻级和用户评分，选择指定等级。"""
    v = number(b.v, 1, 5)
    b.keep(lambda o: o.grades == v)
    b.show(lambda o: f"平台等级 {o.grades}，非官方星级认证")


def rating(b: Board):
    """排除未评分和低于目标的酒店。"""
    limit = number(b.v, 0, 5)
    b.keep(lambda o: o.score is not None and o.score >= limit)


def review_floor(b: Board):
    """要求至少具有指定数量的住客评论。"""
    count = number(b.v)
    b.keep(lambda o: o.reviews is not None and o.reviews >= count)
    b.show(lambda o: f"{o.reviews} 条评价")


def refund(b: Board):
    """仅看带免费取消标签的项目并提醒核实截止时间。"""
    b.keep(
        lambda o: any("取消" in v and ("免費" in v or "免费" in v) for v in o.labels)
    )
    b.show(lambda o: "有免费取消标签，取消截止时间和适用房型待核实")


def meal(b: Board):
    """仅保留有含早餐依据的酒店，不默认包含所有入住人。"""
    b.keep(lambda o: any("早餐" in v and "不含" not in v for v in o.labels))
    b.show(lambda o: "有早餐标签，早餐份数以套餐为准")


def area(b: Board):
    """使用地址及酒店全名同时匹配地标。"""
    b.keep(lambda o: b.v.casefold() in (o.title + o.address).casefold())


def skip_chain(b: Board):
    """用多个关键词排除不考虑的品牌或门店。"""
    keys = words(b.v.casefold())
    b.keep(lambda o: not any(k in o.title.casefold() for k in keys))


def nearby(b: Board):
    """只保留平台距离已知且未超公里数的房源。"""
    km = number(b.v, 0.01, 1000)
    b.keep(lambda o: o.distance is not None and o.distance <= km)
    b.show(lambda o: f"距搜索点约 {o.distance:g} 公里，非步行里程")


bind = registry("找酒店", ["hotel"])
rules = [
    bind(
        "max_nightly",
        "每晚价格上限",
        "按每晚报价过滤，缺少夜价的单独跳过",
        "300",
        max_nightly,
    ),
    bind(
        "stay_cap",
        "控制全程房费",
        "按完整住宿的总额判断，标出剩余可用金额",
        "500",
        stay_cap,
    ),
    bind("grade", "按平台等级选房", "区分平台钻级和用户评分，选择指定等级", "4", grade),
    bind("rating", "最低住客评分", "排除未评分和低于目标的酒店", "4.8", rating),
    bind(
        "review_floor",
        "口碑样本门槛",
        "要求至少具有指定数量的住客评论",
        "12000",
        review_floor,
    ),
    bind(
        "refund", "优先可取消", "仅看带免费取消标签的项目并提醒核实截止时间", "", refund
    ),
    bind(
        "meal",
        "寻找含早餐选项",
        "仅保留有含早餐依据的酒店，不默认包含所有入住人",
        "",
        meal,
    ),
    bind("area", "寻找商圈和地标", "使用地址及酒店全名同时匹配地标", "平海路", area),
    bind(
        "skip_chain",
        "避开酒店品牌",
        "用多个关键词排除不考虑的品牌或门店",
        "中山、維景",
        skip_chain,
    ),
    bind(
        "nearby", "限制搜索半径", "只保留平台距离已知且未超公里数的房源", "1.5", nearby
    ),
]
