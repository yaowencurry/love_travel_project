"""开放与预约。只对本次传入的副本执行操作，校验完成后才交给页面提交。"""

from datetime import date, datetime, timedelta

from ..availability import (
    applies,
    now,
    record,
    status,
    ticket,
)
from ..core import Action, Spec, require, result, split
from ..models import Command, Result


def hours(c: Command) -> Result:
    """按营业起止时间记录并计算可用分钟。"""
    require(c)
    t = c.trip
    k, a, b = split(c.value, 3)
    mins = int(
        (datetime.strptime(b, "%H:%M") - datetime.strptime(a, "%H:%M")).total_seconds()
        / 60
    )
    if mins <= 0:
        raise ValueError("请填同日开放及关闭时间。")
    t.constraints.append(k + "开放" + a + "至" + b)
    return result(c, f"{k}开放{mins}分钟")


def last_entry(c: Command) -> Result:
    """用预计到达时间和停止入场时间判断风险。"""
    require(c)
    k, a, b = split(c.value, 3)
    mins = int(
        (datetime.strptime(a, "%H:%M") - datetime.strptime(b, "%H:%M")).total_seconds()
        / 60
    )
    return result(
        c, k + (f"晚到{mins}分钟，请换场" if mins > 0 else f"还剩{-mins}分钟"), "read"
    )


def reserve(c: Command) -> Result:
    """按提前天数和参观日期计算开售提醒文本。"""
    require(c)
    t = c.trip
    k, v, h = split(c.value, 3)
    datetime.strptime(h, "%H:%M")
    if not 0 <= int(v) <= 365:
        raise ValueError("请核对提前天数。")
    d = date.fromisoformat(t.date_key) - timedelta(days=int(v))
    msg = f"{k}预计{d} {h}开售，须复核"
    t.constraints.append(msg)
    return result(c, msg)


def blackout(c: Command) -> Result:
    """输入每周闭馆的星期序号，对照参观日。"""
    require(c)
    t = c.trip
    k, w = split(c.value, 2)
    day = date.fromisoformat(t.date_key)
    if not 1 <= int(w) <= 7:
        raise ValueError("请填星期一至日对应的 1 到 7。")
    return result(
        c,
        k
        + (
            "当日可能闭馆，核实节假日例外"
            if day.isoweekday() == int(w)
            else "未撞常规休息日，临时公告待核实"
        ),
        "read",
    )


def appointment(c: Command) -> Result:
    """将已约场次列为固定安排，不自动调换。"""
    require(c)
    t = c.trip
    k, v = split(c.value, 2)
    m = ticket(t, k + "/" + t.date_key + "/" + v)
    if status(t, m) != "有票":
        raise ValueError("请核对该场次状态。")
    t.pinned = list(dict.fromkeys(t.pinned + [k]))
    t.constraints.append("用户已约" + k + m.day + v)
    return result(c, "已固定" + k + v + "，未代订")


def closed_list(c: Command) -> Result:
    """筛查当前日期闭馆地点及影响范围。"""
    require(c)
    t = c.trip
    return result(
        c,
        "、".join(
            r.place + "需改排" for r in t.tickets if applies(t, r) and r.state == "闭馆"
        )
        or "未登记闭馆",
        "read",
    )


def recheck(c: Command) -> Result:
    """将查询异常和未知单独列出，不当作售罄。"""
    require(c)
    t = c.trip
    return result(
        c,
        "、".join(
            r.place + status(t, r)
            for r in t.tickets
            if applies(t, r) and status(t, r) in ("失败", "未知")
        )
        or "暂无待核实项",
        "read",
    )


def resale(c: Command) -> Result:
    """仅更新用户确认的新余量，并刷新核实时间。"""
    require(c)
    t = c.trip
    k, v = split(c.value, 2)
    r = ticket(t, k)
    if int(v) <= 0:
        raise ValueError("请填写新放出的正整数余量。")
    r.left = int(v)
    r.state = "有票"
    r.checked = now().isoformat()
    r.source = "用户重新核对"
    return result(c, r.place + "重新" + status(t, r))


def reschedule(c: Command) -> Result:
    """查出与新日期不匹配的历史记录。"""
    require(c)
    t = c.trip
    day = date.fromisoformat(c.value).isoformat()
    return result(
        c,
        "、".join(r.place + "原记录不适用" for r in t.tickets if r.day and r.day != day)
        or "无跨日冲突",
        "read",
    )


def slot_change(c: Command) -> Result:
    """按日期和场次单独更新，保留同日其他票况。"""
    require(c)
    t = c.trip
    k, v = split(c.value, 2)
    r = ticket(t, k)
    record(t, r.place, v, r.day, r.slot, price=r.price)
    return result(c, r.slot + "改为" + v)


actions = [
    Action(
        Spec(
            key="hours",
            area="开放与预约",
            title="登记景点开放窗口",
            goal="按营业起止时间记录并计算可用分钟",
            sample="故宫|08:30|17:00",
        ),
        hours,
    ),
    Action(
        Spec(
            key="last_entry",
            area="开放与预约",
            title="核对最晚入场",
            goal="用预计到达时间和停止入场时间判断风险",
            sample="故宫|15:50|15:30",
        ),
        last_entry,
    ),
    Action(
        Spec(
            key="reserve",
            area="开放与预约",
            title="倒推放票日期",
            goal="按提前天数和参观日期计算开售提醒文本",
            sample="故宫|7|20:00",
        ),
        reserve,
    ),
    Action(
        Spec(
            key="blackout",
            area="开放与预约",
            title="按周休馆排查",
            goal="输入每周闭馆的星期序号，对照参观日",
            sample="展馆|3",
        ),
        blackout,
    ),
    Action(
        Spec(
            key="appointment",
            area="开放与预约",
            title="保存预约时段",
            goal="将已约场次列为固定安排，不自动调换",
            sample="故宫|下午",
        ),
        appointment,
    ),
    Action(
        Spec(
            key="closed_list",
            area="开放与预约",
            title="排查闭馆影响",
            goal="筛查当前日期闭馆地点及影响范围",
            sample="闭馆",
        ),
        closed_list,
    ),
    Action(
        Spec(
            key="recheck",
            area="开放与预约",
            title="列出失败待重查项目",
            goal="将查询异常和未知单独列出，不当作售罄",
            sample="核对",
        ),
        recheck,
    ),
    Action(
        Spec(
            key="resale",
            area="开放与预约",
            title="登记重新放票",
            goal="仅更新用户确认的新余量，并刷新核实时间",
            sample="故宫|5",
        ),
        resale,
    ),
    Action(
        Spec(
            key="reschedule",
            area="开放与预约",
            title="核对改期后失效票况",
            goal="查出与新日期不匹配的历史记录",
            sample="2030-05-02",
        ),
        reschedule,
    ),
    Action(
        Spec(
            key="slot_change",
            area="开放与预约",
            title="纠正场次状态",
            goal="按日期和场次单独更新，保留同日其他票况",
            sample="故宫/2030-05-01/上午|未开售",
        ),
        slot_change,
    ),
]
