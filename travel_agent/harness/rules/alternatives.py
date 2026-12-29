"""同一路线按交通方式独立核对。"""

import re

from ...deals.parallel import Pair, money


def keep_primary(p: Pair):
    """另一个渠道报错时保留列车和价格，区分查不到与售罄。"""
    if p.primary and p.errors:
        p.note(
            "keep_primary",
            "保留成功的列车查询" if p.primary.query.kind == "train" else "保留成功的航班查询",
            p.summary() + "。另一方式查询失败，不能据此判断售罄。",
        )


def promote_alt(p: Pair):
    """主渠道故障时把已成功的另一种交通提升为可核对结果。"""
    if not p.primary and p.other and p.rows:
        p.primary, p.other = p.other, None
        p.note("promote_alt", "改用已核实的另一种交通", p.summary() + "。原查询失败，保留成功结果。")


def paired_cost(p: Pair):
    """从两组有效报价中选最低值并保留计价依据。"""
    if not re.search(r"哪种票价最低", p.text) or not p.primary or not p.other or not p.rows:
        return
    row = min(p.rows, key=lambda o: o.total)
    p.note(
        "paired_cost",
        "跨方式最低票面参考",
        f"{row.title} {money(row.total)}（{row.basis}），仅比较单人票面。",
    )


def paired_time(p: Pair):
    """比对来源标注的行程耗时而非简单用当地时刻相减。"""
    if not re.search(r"哪种在途时间最短", p.text) or not p.primary or not p.other or not p.rows:
        return
    if valid := [o for o in p.rows if o.duration and o.duration > 0]:
        row = min(valid, key=lambda o: o.duration)
        p.note("paired_time", "两种方式最快一程", f"{row.title} 约 {row.duration} 分钟，另留接驳与安检。")


def door_time(p: Pair):
    """按用户分别提供的接驳用时比较门到门总耗时。"""
    if not re.search(r"算上接驳一起比较", p.text) or not p.primary or not p.other or not p.rows:
        return
    if m := re.search(r"火车接驳(\d{1,3})分钟，飞机接驳(\d{1,3})分钟", p.text):
        times = [
            (o.duration + int(m[1 if o.kind == "train" else 2]), o.title)
            for o in p.rows
            if o.duration and o.duration > 0
        ]
        if times:
            mins, name = min(times)
            p.note("door_time", "接驳后总时长", f"{name} 最省时，含用户提供的接驳共 {mins} 分钟。")


def direct_option(p: Pair):
    """将换乘约束同时落实到高铁和航班。"""
    if not re.search(r"两种都只看无换乘", p.text) or not p.primary or not p.other or not p.rows:
        return
    rows = [o for o in p.rows if o.transfers == 0]
    p.note("direct_option", "无换乘跨方式比较", "、".join(o.title for o in rows) or "没有明确无换乘的结果")


def night_risk(p: Pair):
    """筛出跨日班次并交给模型结合住宿单独安排。"""
    if not re.search(r"标出跨夜班次", p.text) or not p.primary or not p.other or not p.rows:
        return
    rows = [o.title for o in p.rows if o.reach and o.reach[:10] > str(p.primary.query.start)]
    p.note(
        "night_risk",
        "跨方式过夜风险",
        "、".join(rows) + " 次日或更晚抵达，需另核入住日" if rows else "未发现明确的跨夜班次",
    )


def paired_premium(p: Pair):
    """把两组内部最快选项的差价换算为可比节时成本。"""
    if not re.search(r"坐飞机能省多久", p.text) or not p.primary or not p.other or not p.rows:
        return
    a = [o for o in p.rows if o.kind == "flight" and o.duration]
    b = [o for o in p.rows if o.kind == "train" and o.duration]
    if a and b:
        f, t = [min(g, key=lambda o: (o.duration, o.total)) for g in (a, b)]
        p.note(
            "paired_premium",
            "换乘飞机节省时间的代价",
            f"最快航班相比最快列车节省 {t.duration - f.duration} 分钟，单价相差 {money(abs(t.total - f.total))}。"
            if f.duration < t.duration
            else "最快航班并未缩短在途时间。",
        )
