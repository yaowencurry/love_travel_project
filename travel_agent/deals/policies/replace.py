"""不可用时换酒店。只对已查到的候选执行，不会触发下单或重新联网。"""

from ..geo import straight_km

from ..compare import Board, amount, money, number, registry
from .personal import eligible, matches


def alternatives(b: Board):
    """勾选表示希望换掉的原选项，并不自动将其标成售罄或修改记忆。"""
    selected = b.selected()
    if len(selected) != 1:
        raise ValueError("勾选一家想换掉的酒店。")
    old = selected[0]
    b.keep(lambda o: o.id != old.id)
    eligible(b)
    b.say("替换 " + old.title + "，仅看本页其他可用候选，未代订。")
    return old


def distance(a, c):
    """只比较同坐标系的直线距离，路网车程需要地图另查。"""
    x, y = a.location, c.location
    if (
        not x
        or not y
        or x.system != y.system
        or x.system not in {"AMAP", "GCJ02", "WGS84"}
    ):
        return None
    return straight_km(x.lat, x.lng, y.lat, y.lng)


def next_door(b: Board):
    """选中需要替换的原酒店，按同坐标系的直线距离从近到远推荐。"""
    old = alternatives(b)
    b.keep(lambda o: distance(old, o) != None)
    b.rank(lambda o: distance(old, o))
    b.show(lambda o: f"距原酒店直线 {distance(old, o):.2f} 公里")


def stay_radius(b: Board):
    """按原酒店附近的半径公里数找最省钱的替代，缺坐标不参与。"""
    old = alternatives(b)
    limit = number(b.v, 0.1, 200)
    b.keep(lambda o: distance(old, o) != None and distance(old, o) <= limit)
    b.rank(lambda o: o.total)
    b.say(f"活动圈内共 {len(b.rows)} 家，按全程价从低到高。")


def similar_quality(b: Board):
    """按原酒店已知分项逐一校验替代酒店，分项有缺失时不作达标判断。"""
    old = alternatives(b)
    if not old.subs:
        raise ValueError("原酒店缺少分项评分。")
    b.keep(lambda o: all(o.subs.get(k, -1) >= v for k, v in old.subs.items()))
    b.say(f"按 {len(old.subs)} 项体验底线筛选，达标 {len(b.rows)} 家。")


def carry_cancel(b: Board):
    """原方案含免费取消时，只展示也有该标签的替换项，注明需重查时限。"""
    old = alternatives(b)
    if matches(old, "cancel"):
        b.keep(lambda o: matches(o, "cancel"))
    b.rank(lambda o: o.total)
    b.say(
        "取消保障核对："
        + (
            "保留免费取消标签，截止时刻待核"
            if matches(old, "cancel")
            else "原条件未知，须另核"
        )
    )


def surcharge_cap(b: Board):
    """输入最多补差金额，列出实际可承受的替换酒店并显示补退差额。"""
    old = alternatives(b)
    if old.total is None:
        raise ValueError("原酒店尚无价格。")
    limit = old.total + amount(b.v)
    b.keep(lambda o: o.total <= limit)
    b.show(lambda o: "换房差额 " + money(o.total - old.total) + "，不含退改费")


def trade_quality(b: Board):
    """按酒店体验分项的最大落差排序并指出风险点。"""
    old = alternatives(b)
    names = {
        "FACILITY": "设施",
        "LOCATION": "位置",
        "CLEANLINESS": "卫生",
        "SERVICE": "服务",
    }
    for o in b.rows:
        diff = {
            names[k]: o.subs[k] - old.subs[k]
            for k in names
            if k in o.subs and k in old.subs
        }
        if diff:
            key = max(diff, key=lambda k: abs(diff[k]))
            b.note(o, f"变化最大：{key} {diff[key]:+.1f} 分")
        else:
            b.note(o, "变化最大项待核实")


def safe_stock(b: Board):
    """换房时区分明确有多间与没有数量信息的候选，先排除明确仅余一间的房源。"""
    alternatives(b)
    b.keep(lambda o: o.remaining is None or o.remaining > 1)
    b.rank(lambda o: o.remaining, True)
    b.say("余量复核：排除明确不足两间的结果；未披露数量的不保证库存。")


def backup_pair(b: Board):
    """选中不可用的酒店，保留最近的一家和其余最低价的一家，避免重复。"""
    old = alternatives(b)
    near = min(
        (o for o in b.rows if distance(old, o) != None),
        key=lambda o: distance(old, o),
        default=None,
    )
    if not near:
        raise ValueError("没有可比位置。")
    cheap = min((o for o in b.rows if o != near), key=lambda o: o.total, default=None)
    b.rows = [near]
    b.note(near, "位置优先")
    if cheap:
        b.note(cheap, "其他候选中价格最低")
        b.rows.append(cheap)


def avoid_chain(b: Board):
    """输入原品牌关键词，排除同名连锁并优先保留原位置附近的酒店。"""
    old = alternatives(b)
    if b.v not in old.title:
        raise ValueError("请填写原酒店名称中可核实的品牌关键词。")
    b.keep(lambda o: b.v not in o.title)
    b.rank(lambda o: distance(old, o))
    b.say("同品牌排除仅按名称核对，未匹配的别名需自行确认。")


def move_checklist(b: Board):
    """比较原地址和最邻近替代地址，给出接送点更改、房费变化与车程复查项。"""
    old = alternatives(b)
    b.keep(lambda o: distance(old, o) != None)
    b.rank(lambda o: distance(old, o))
    b.rows = b.rows[:1]
    b.show(
        lambda o: (
            "接送改址："
            + (old.address or "原址待核")
            + " → "
            + (o.address or "新址待核")
            + "；房费变化 "
            + money(o.total - old.total if old.total != None else None)
            + "，重新核实首站及赶车时间后再改订。"
        )
    )


bind = registry("不可用时换酒店", ["hotel"])
rules = [
    bind(
        "next_door",
        "换到原酒店附近",
        "选中需要替换的原酒店，按同坐标系的直线距离从近到远推荐",
        "",
        next_door,
    ),
    bind(
        "stay_radius",
        "锁定原行程活动圈",
        "按原酒店附近的半径公里数找最省钱的替代，缺坐标不参与",
        "5",
        stay_radius,
    ),
    bind(
        "similar_quality",
        "不降低体验的替换",
        "按原酒店已知分项逐一校验替代酒店，分项有缺失时不作达标判断",
        "",
        similar_quality,
    ),
    bind(
        "carry_cancel",
        "保留原有取消保障",
        "原方案含免费取消时，只展示也有该标签的替换项，注明需重查时限",
        "",
        carry_cancel,
    ),
    bind(
        "surcharge_cap",
        "控制换房补差",
        "输入最多补差金额，列出实际可承受的替换酒店并显示补退差额",
        "50",
        surcharge_cap,
    ),
    bind(
        "trade_quality",
        "找出替换后最需注意的变化",
        "按酒店体验分项的最大落差排序并指出风险点",
        "",
        trade_quality,
    ),
    bind(
        "safe_stock",
        "避开最后一间",
        "换房时区分明确有多间与没有数量信息的候选，先排除明确仅余一间的房源",
        "",
        safe_stock,
    ),
    bind(
        "backup_pair",
        "按位置和价格各留一手",
        "选中不可用的酒店，保留最近的一家和其余最低价的一家，避免重复",
        "",
        backup_pair,
    ),
    bind(
        "avoid_chain",
        "避开原品牌重选",
        "输入原品牌关键词，排除同名连锁并优先保留原位置附近的酒店",
        "中山",
        avoid_chain,
    ),
    bind(
        "move_checklist",
        "列出改订后要调整的行程",
        "比较原地址和最邻近替代地址，给出接送点更改、房费变化与车程复查项",
        "",
        move_checklist,
    ),
]
