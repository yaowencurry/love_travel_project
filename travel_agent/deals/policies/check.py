"""报价核对。只对已查到的候选执行，不会触发下单或重新联网。"""

from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

from ..compare import Board, money, number, registry


def scope(b: Board):
    """在商品旁确认入住区间、人数及单房范围。"""
    q = b.q
    b.say(
        f"{q.start} 至 {q.end} · {q.adults} 位成人 · {len(q.ages)} 位儿童 · 1间房 · {(q.end - q.start).days}晚"
    )


def status(b: Board):
    """区分有房、无房与未知，搜索时可订不承诺锁房。"""
    b.show(
        lambda o: {
            "AVAILABLE": "查询时可订，尚未锁房",
            "UNAVAILABLE": "当前不可订",
            "SOLD_OUT": "已售罄",
        }.get(o.availability, "库存未核实")
    )


def age(b: Board):
    """自行设置可接受的报价分钟数，超过后提示重新查询。"""
    mins = number(b.v, 1, 1440)
    age = (datetime.now(UTC) - b.r.source.checked.astimezone(UTC)).total_seconds() / 60
    b.say(
        f"距查询 {int(age)} 分钟，"
        + (
            f"在 {mins:g} 分钟有效范围内，仍以商品页为准"
            if 0 <= age < mins
            else "已过期或时间异常，请重新查询"
        )
    )


def source(b: Board):
    """显示外跳网站与是否携带渠道参数，不转发网址中的跟踪标识。"""
    b.show(
        lambda o: (
            f"来源 {urlsplit(o.link).hostname} · "
            + ("含渠道标识" if "allianceid" in o.link.lower() else "请核对预订方")
        )
    )


def compare_rate(b: Board):
    """检查每晚金额乘晚数与全程价的舍入差异。"""
    b.show(
        lambda o: (
            "缺少独立夜价"
            if o.nightly is None or not o.nights or o.total is None
            else "夜价乘晚数与全程价相差 "
            + money(abs(o.nightly * o.nights - o.total))
            + "，按全程价"
        )
    )


def tax_check(b: Board):
    """标明价税三项是否能对齐，未披露项目不当作零。"""
    b.show(
        lambda o: (
            "税费资料不全"
            if None in (o.total, o.tax, o.pretax)
            else "价税相符"
            if abs(o.pretax + o.tax - o.total) <= 1
            else "价税不一致，需复核"
        )
    )


def missing(b: Board):
    """列出影响价格、位置或入住判断的缺项。"""
    b.show(
        lambda o: (
            "缺少"
            + "、".join(
                k
                for k, v in [
                    ("夜价", o.nightly),
                    ("总价", o.total),
                    ("坐标", o.location),
                    ("余房数", o.remaining),
                ]
                if v is None
            )
            if None in (o.nightly, o.total, o.location, o.remaining)
            else "资料齐全"
        )
    )


def room_left(b: Board):
    """避免把最近订单或热度提示当成剩余房数。"""
    b.show(
        lambda o: (
            f"显示剩余 {o.remaining} 间"
            if o.remaining is not None
            else "余量未公布，不能据此判断紧张程度"
        )
    )


def verify_link(b: Board):
    """检查跳转前后的入住、离店日期是否一致。"""
    q = b.q
    for o in b.rows:
        params = {k.lower(): v[0] for k, v in parse_qs(urlsplit(o.link).query).items()}
        b.note(
            o,
            "链接日期一致"
            if params.get("checkin") == str(q.start)
            and params.get("checkout") == str(q.end)
            else "链接日期缺失或不同，请重新核对",
        )


def verify_party(b: Board):
    """识别外部预订链接丢失成人数、儿童数或间数的情况。"""
    for o in b.rows:
        params = parse_qs(urlsplit(o.link).query)
        expected = {
            "adult": str(b.q.adults),
            "children": str(len(b.q.ages)),
            "crn": "1",
        }
        b.note(
            o,
            "人数与间数一致"
            if all(params.get(k) == [v] for k, v in expected.items())
            else "入住组合需在商品页重选",
        )


def night_only(b: Board):
    """剔除缺少每晚报价的项目，保留总价供对照。"""
    b.keep(lambda o: o.nightly is not None and o.total is not None)


def ready(b: Board):
    """只保留查询时可订且有全程价和可信来源的项目。"""
    b.keep(
        lambda o: (
            o.availability == "AVAILABLE"
            and o.total is not None
            and o.link
            and o.remaining != 0
        )
    )
    b.say(f"{len(b.rows)} 项可到商品页复核，尚未预订")


def city_match(b: Board):
    """对照酒店所在市与查询城市，防止同名城市误选。"""
    b.show(
        lambda o: (
            o.city
            + " · "
            + (
                "同城"
                if o.city.removesuffix("市") == b.q.destination.removesuffix("市")
                else "请复核城市"
            )
        )
    )


def coverage(b: Board):
    """避免把当前页最低价误称全城最低价。"""
    n = b.r.source.count
    b.say(
        f"仅比较本页 {len(b.all)} 家，搜索匹配 "
        + (str(n) if n is not None else "数量未知")
        + "，不代表全站最低价"
    )


def receipt(b: Board):
    """提取勾选酒店的入住日期、参考价、查询时间及复核事项。"""
    rows = b.selected()
    if not rows:
        raise ValueError("请先勾选要核价的酒店。")
    b.say(
        "核价备忘 · "
        + str(b.q.start)
        + " 至 "
        + str(b.q.end)
        + "，查询于 "
        + b.r.source.checked.isoformat(timespec="minutes")
        + "\n"
        + "\n".join(o.title + " " + money(o.total) for o in rows)
        + "\n出发前核实房型、入住人、税费与取消截止时间。"
    )


def swap_city(b: Board):
    """只保留明确带城市、门牌地址和定位坐标的房源。"""
    b.keep(lambda o: o.city and o.address and o.location is not None)
    b.say(f"{len(b.rows)} 家可核对地址与坐标")


def audit_id(b: Board):
    """核对结构化酒店编号与链接内编号是否一致。"""
    for o in b.rows:
        params = parse_qs(urlsplit(o.link).query)
        b.note(
            o,
            "商品编号匹配 " + o.id[1:]
            if params.get("hotelid") == [o.id[1:]]
            else "商品编号待核实，请谨慎跳转",
        )


def warnings(b: Board):
    """对勾选项合并退改、早餐、余量、金额不确定因素。"""
    for o in b.selected():
        labels = " ".join(o.labels)
        missing = [
            k
            for k, v in [
                ("早餐", "早餐" in labels),
                ("取消条款", "取消" in labels),
                ("余量", o.remaining is not None),
                ("全程价格", o.total is not None),
            ]
            if not v
        ]
        b.note(o, "下单前请确认：" + ("、".join(missing) or "最终结算价格"))


bind = registry("报价核对", ["hotel"])
rules = [
    bind("scope", "核对入住口径", "在商品旁确认入住区间、人数及单房范围", "", scope),
    bind(
        "status",
        "查看可订状态",
        "区分有房、无房与未知，搜索时可订不承诺锁房",
        "",
        status,
    ),
    bind(
        "age",
        "核对报价时效",
        "自行设置可接受的报价分钟数，超过后提示重新查询",
        "20",
        age,
    ),
    bind(
        "source",
        "辨别预订渠道",
        "显示外跳网站与是否携带渠道参数，不转发网址中的跟踪标识",
        "",
        source,
    ),
    bind(
        "compare_rate",
        "复算夜价与全程差异",
        "检查每晚金额乘晚数与全程价的舍入差异",
        "",
        compare_rate,
    ),
    bind(
        "tax_check",
        "检查税费是否齐全",
        "标明价税三项是否能对齐，未披露项目不当作零",
        "",
        tax_check,
    ),
    bind("missing", "定位资料缺口", "列出影响价格、位置或入住判断的缺项", "", missing),
    bind(
        "room_left",
        "查看余房证据",
        "避免把最近订单或热度提示当成剩余房数",
        "",
        room_left,
    ),
    bind(
        "verify_link",
        "复核链接入住日期",
        "检查跳转前后的入住、离店日期是否一致",
        "",
        verify_link,
    ),
    bind(
        "verify_party",
        "核对链接入住人数",
        "识别外部预订链接丢失成人数、儿童数或间数的情况",
        "",
        verify_party,
    ),
    bind(
        "night_only",
        "仅保留可核对夜价的房源",
        "剔除缺少每晚报价的项目，保留总价供对照",
        "",
        night_only,
    ),
    bind(
        "ready",
        "列出可继续核实的报价",
        "只保留查询时可订且有全程价和可信来源的项目",
        "",
        ready,
    ),
    bind(
        "city_match",
        "核对跨城返回",
        "对照酒店所在市与查询城市，防止同名城市误选",
        "",
        city_match,
    ),
    bind(
        "coverage", "看本页覆盖范围", "避免把当前页最低价误称全城最低价", "", coverage
    ),
    bind(
        "receipt",
        "生成核价备忘",
        "提取勾选酒店的入住日期、参考价、查询时间及复核事项",
        "",
        receipt,
    ),
    bind(
        "swap_city",
        "隔离可疑定位",
        "只保留明确带城市、门牌地址和定位坐标的房源",
        "",
        swap_city,
    ),
    bind(
        "audit_id",
        "核对商品身份",
        "核对结构化酒店编号与链接内编号是否一致",
        "",
        audit_id,
    ),
    bind(
        "warnings",
        "汇总下单前风险",
        "对勾选项合并退改、早餐、余量、金额不确定因素",
        "",
        warnings,
    ),
]
