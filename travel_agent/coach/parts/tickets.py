"""票务状态。只对本次传入的副本执行操作，校验完成后才交给页面提交。"""

from datetime import date

from ..availability import (
    alternative,
    record,
    status,
    ticket,
)
from ..core import Action, Spec, require, result, split
from ..models import Command, Result


def report(c: Command) -> Result:
    """明确填写有票、售罄、不足、未开售、闭馆、失败或未知，保留来源。"""
    require(c)
    t = c.trip
    v, state = split(c.value, 2)
    r = record(t, v, state)
    return result(
        c,
        r.place
        + r.state
        + " · "
        + r.source
        + (
            "。" + alternative(c, v)
            if state in ("售罄", "闭馆", "不足")
            else "，需出发前复核"
        ),
    )


def on_date(c: Command) -> Result:
    """只将指定日期的票况带入后续判断。"""
    require(c)
    t = c.trip
    t.date_key = date.fromisoformat(c.value).isoformat()
    return result(c, "核对" + t.date_key + "的开放与余票")


def timed(c: Command) -> Result:
    """记录日期和场次，同日其它场次不受影响。"""
    require(c)
    t = c.trip
    v, d, slot, state = split(c.value, 4)
    r = record(t, v, state, d, slot)
    return result(c, r.place + r.day + r.slot + r.state)


def party(c: Command) -> Result:
    """按同行人数计算余票是否足够。"""
    require(c)
    t = c.trip
    t.group = int(c.value)
    return result(c, f"按{t.group}人核对票数")


def inventory(c: Command) -> Result:
    """零张判售罄，非零但不够全员时提示不足。"""
    require(c)
    t = c.trip
    k, n = split(c.value, 2)
    r = record(t, k, "有票", left=int(n))
    return result(c, f"剩余{r.left}张，" + status(t, r))


def pricing(c: Command) -> Result:
    """标明人民币单价，未知不按免费处理。"""
    require(c)
    t = c.trip
    k, v = split(c.value, 2)
    m = ticket(t, k)
    m.price = int(v)
    return result(c, f"单价{m.price}元，票况不变")


def total_price(c: Command) -> Result:
    """按最新人数计算所选景点门票总额。"""
    require(c)
    t = c.trip
    m = ticket(t, c.value)
    return result(
        c,
        "价格待核实" if m.price is None else f"合计{m.price * t.group}元，未含优惠",
        "read",
    )


def gap(c: Command) -> Result:
    """显示距离全员同时入场还差多少张。"""
    require(c)
    t = c.trip
    m = ticket(t, c.value)
    return result(
        c,
        "余量待确认"
        if m.left is None or status(t, m) == "未知"
        else f"还差{max(0, t.group - m.left)}张",
        "read",
    )


def change_show(c: Command) -> Result:
    """上午无票时检查同日有票的其他场次。"""
    require(c)
    t = c.trip
    slots = [
        r.slot + "可候选"
        for r in t.tickets
        if r.place == c.value
        and r.slot
        and r.day == t.date_key
        and status(t, r) == "有票"
    ]
    return result(c, "、".join(slots) or "没有已知可选场次", "read")


def other_dates(c: Command) -> Result:
    """在已登记票况中查找其他日期，不自动变更行程。"""
    require(c)
    t = c.trip
    rows = sorted(
        r.day + r.slot
        for r in t.tickets
        if r.place == c.value
        and r.day
        and r.day != t.date_key
        and status(t, r) == "有票"
    )
    return result(c, "、".join(rows) or "无其他日期信息", "read")


actions = [
    Action(
        Spec(
            key="report",
            area="票务状态",
            title="记录景点票况",
            goal="明确填写有票、售罄、不足、未开售、闭馆、失败或未知，保留来源",
            sample="故宫|售罄",
        ),
        report,
    ),
    Action(
        Spec(
            key="on_date",
            area="票务状态",
            title="设定票务核对日期",
            goal="只将指定日期的票况带入后续判断",
            sample="2030-05-01",
        ),
        on_date,
    ),
    Action(
        Spec(
            key="timed",
            area="票务状态",
            title="登记分时预约",
            goal="记录日期和场次，同日其它场次不受影响",
            sample="故宫|2030-05-01|上午|售罄",
        ),
        timed,
    ),
    Action(
        Spec(
            key="party",
            area="票务状态",
            title="设置购票人数",
            goal="按同行人数计算余票是否足够",
            sample="3",
        ),
        party,
    ),
    Action(
        Spec(
            key="inventory",
            area="票务状态",
            title="按剩余张数判断",
            goal="零张判售罄，非零但不够全员时提示不足",
            sample="故宫|0",
        ),
        inventory,
    ),
    Action(
        Spec(
            key="pricing",
            area="票务状态",
            title="登记单张票价",
            goal="标明人民币单价，未知不按免费处理",
            sample="故宫|60",
        ),
        pricing,
    ),
    Action(
        Spec(
            key="total_price",
            area="票务状态",
            title="全员门票合计",
            goal="按最新人数计算所选景点门票总额",
            sample="故宫",
        ),
        total_price,
    ),
    Action(
        Spec(
            key="gap",
            area="票务状态",
            title="补票缺口",
            goal="显示距离全员同时入场还差多少张",
            sample="故宫",
        ),
        gap,
    ),
    Action(
        Spec(
            key="change_show",
            area="票务状态",
            title="找同日可选时段",
            goal="上午无票时检查同日有票的其他场次",
            sample="故宫",
        ),
        change_show,
    ),
    Action(
        Spec(
            key="other_dates",
            area="票务状态",
            title="查找跨日可选场次",
            goal="在已登记票况中查找其他日期，不自动变更行程",
            sample="故宫",
        ),
        other_dates,
    ),
]
