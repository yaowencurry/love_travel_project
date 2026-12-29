"""票源核对。只对本次传入的副本执行操作，校验完成后才交给页面提交。"""

from datetime import date, datetime
from urllib.parse import urlsplit

from ..availability import now, record, status, ticket
from ..core import Action, Spec, require, result, split
from ..models import Command, Result


def proof(c: Command) -> Result:
    """保存可复查的公开 HTTPS 地址，不主动请求该地址。"""
    require(c)
    t = c.trip
    k, v = split(c.value, 2)
    url = urlsplit(v)
    if (
        url.scheme != "https"
        or not url.hostname
        or url.username
        or url.password
        or url.query
    ):
        raise ValueError("请移除账号和查询参数，使用公开 HTTPS 链接。")
    ticket(t, k).link = v
    return result(c, "来源已附：" + url.hostname)


def cite(c: Command) -> Result:
    """记录消息来自何处并标明由用户转述。"""
    require(c)
    t = c.trip
    k, v = split(c.value, 2)
    r = ticket(t, k)
    r.source = "用户转述：" + v
    return result(c, r.source)


def receipt(c: Command) -> Result:
    """核对具体场次、来源链接和最近记录时间。"""
    require(c)
    t = c.trip
    r = ticket(t, c.value)
    return result(
        c,
        " · ".join(
            (
                r.place,
                r.day,
                r.slot,
                status(t, r),
                r.source,
                r.checked,
                r.link or "未附网址",
            )
        ),
        "read",
    )


def age(c: Command) -> Result:
    """按查询时间计算已过分钟，过期时要求复查。"""
    require(c)
    t = c.trip
    r = ticket(t, c.value)
    n = int((now() - datetime.fromisoformat(r.checked)).total_seconds() / 60)
    return result(c, f"{n}分钟前记录，当前按{status(t, r)}处理", "read")


def uncertain(c: Command) -> Result:
    """将有争议的信息降为未知，保留来源。"""
    require(c)
    t = c.trip
    m = ticket(t, c.value)
    m.state = "未知"
    m.left = None
    return result(c, "已降为未知，建议查官方渠道")


def check_sources(c: Command) -> Result:
    """列出尚未附来源地址的记录。"""
    require(c)
    t = c.trip
    return result(
        c,
        "、".join(r.place + "缺网址" for r in t.tickets if not r.link) or "均附网址",
        "read",
    )


def source_diff(c: Command) -> Result:
    """对照另一来源的状态，未经确认不覆盖。"""
    require(c)
    t = c.trip
    k, v = split(c.value, 2)
    r = ticket(t, k)
    state = status(t, r)
    return result(
        c,
        state + "与" + v + "冲突，优先核实相同场次" if v != state else "两方一致",
        "read",
    )


def drop_ticket(c: Command) -> Result:
    """移除唯一匹配的一条，其他日期不变。"""
    require(c)
    t = c.trip
    r = ticket(t, c.value)
    t.tickets.remove(r)
    return result(c, "移除" + r.place + "票况")


def calendar_view(c: Command) -> Result:
    """按日期汇集场次与当前判断。"""
    require(c)
    t = c.trip
    d = date.fromisoformat(c.value).isoformat()
    return result(
        c,
        "\n".join(
            r.place + r.slot + " " + status(t, r) for r in t.tickets if r.day == d
        )
        or "当天无记录",
        "read",
    )


def bulk_ticket(c: Command) -> Result:
    """从手动整理的景区信息按行导入地点与状态。"""
    require(c)
    t = c.trip
    rows = c.value.split("；")
    for row in rows:
        k, v = split(row, 2)
        record(t, k, v)
    return result(c, f"已导入{len(rows)}条票况，均为用户提供")


actions = [
    Action(
        Spec(
            key="proof",
            area="票源核对",
            title="附票务来源地址",
            goal="保存可复查的公开 HTTPS 地址，不主动请求该地址",
            sample="故宫|https://www.dpm.org.cn/Visit.html",
        ),
        proof,
    ),
    Action(
        Spec(
            key="cite",
            area="票源核对",
            title="标注票况出处",
            goal="记录消息来自何处并标明由用户转述",
            sample="故宫|景区小程序",
        ),
        cite,
    ),
    Action(
        Spec(
            key="receipt",
            area="票源核对",
            title="查看票况凭据",
            goal="核对具体场次、来源链接和最近记录时间",
            sample="故宫",
        ),
        receipt,
    ),
    Action(
        Spec(
            key="age",
            area="票源核对",
            title="提示信息时效",
            goal="按查询时间计算已过分钟，过期时要求复查",
            sample="故宫",
        ),
        age,
    ),
    Action(
        Spec(
            key="uncertain",
            area="票源核对",
            title="撤回不可靠票况",
            goal="将有争议的信息降为未知，保留来源",
            sample="故宫",
        ),
        uncertain,
    ),
    Action(
        Spec(
            key="check_sources",
            area="票源核对",
            title="找出缺少票务依据的地点",
            goal="列出尚未附来源地址的记录",
            sample="来源",
        ),
        check_sources,
    ),
    Action(
        Spec(
            key="source_diff",
            area="票源核对",
            title="核对冲突票源",
            goal="对照另一来源的状态，未经确认不覆盖",
            sample="故宫|有票",
        ),
        source_diff,
    ),
    Action(
        Spec(
            key="drop_ticket",
            area="票源核对",
            title="移除过时票务记录",
            goal="移除唯一匹配的一条，其他日期不变",
            sample="故宫",
        ),
        drop_ticket,
    ),
    Action(
        Spec(
            key="calendar_view",
            area="票源核对",
            title="查看某天预约全表",
            goal="按日期汇集场次与当前判断",
            sample="2030-05-01",
        ),
        calendar_view,
    ),
    Action(
        Spec(
            key="bulk_ticket",
            area="票源核对",
            title="批量导入票况",
            goal="从手动整理的景区信息按行导入地点与状态",
            sample="故宫|售罄；天坛|未知",
        ),
        bulk_ticket,
    ),
]
