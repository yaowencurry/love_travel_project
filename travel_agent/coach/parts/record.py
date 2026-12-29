"""偏好记录。只对本次传入的副本执行操作，校验完成后才交给页面提交。"""

from datetime import date, timedelta

from ..core import Action, Spec, require, result, split, terms
from ..memory import learn, put, save
from ..models import Command, Result


def remember(c: Command) -> Result:
    """按名称保存内容，同名覆盖旧值。"""
    require(c)
    k, v = split(c.value, 2)
    return save(c, k, v)


def spending(c: Command) -> Result:
    """区分人均和全程，按人民币记录上下限。"""
    require(c)
    unit, lo, hi = split(c.value, 3)
    if unit not in ("人均", "全程", "每天") or not 0 <= int(lo) <= int(hi) <= 10000000:
        raise ValueError("请核对预算口径和上下限。")
    return save(c, "预算", f"{unit}{int(lo)}至{int(hi)}元")


def scoped(c: Command) -> Result:
    """只在用户提到对应目的地时召回。"""
    require(c)
    city, k, v = split(c.value, 3)
    put(c, k, v, city)
    return result(c, "已保存" + city + "专属" + k)


def expiry(c: Command) -> Result:
    """设置有效天数，适用于短期忌口或通票。"""
    require(c)
    k, v, days = split(c.value, 3)
    if not 1 <= int(days) <= 3650:
        raise ValueError("请填 1 至 3650 天。")
    put(c, k, v, until=date.today() + timedelta(days=int(days) - 1))
    return result(c, days + " 天内有效")


def extract(c: Command) -> Result:
    """只提取长期倾向，结果先进入待确认区。"""
    require(c)
    found = learn(c, True)
    return result(c, "待确认：" + "、".join(found) if found else "没有新的长期偏好。")


def bulk(c: Command) -> Result:
    """用分号分隔多条名称与偏好，错误时整批取消。"""
    require(c)
    rows = c.value.replace(";", "；").split("；")
    for row in rows:
        k, v = split(row, 2)
        put(c, k, v)
    return result(c, f"已导入{len(rows)}条")


def visited(c: Command) -> Result:
    """规划时降低已去景点的优先级。"""
    p = require(c)
    p.seen = list(dict.fromkeys(p.seen + terms(c.value)))
    return result(c, "已去过" + "、".join(p.seen))


def wish(c: Command) -> Result:
    """优先考虑尚未去过的心愿地，按输入顺序保存。"""
    p = require(c)
    return save(c, "心愿地", "、".join(x for x in terms(c.value) if x not in p.seen))


def avoidance(c: Command) -> Result:
    """多次追加不重复，规划优先避开。"""
    p = require(c)
    old = next((m.text for m in p.entries if m.key == "避开" and m.scope == "通用"), "")
    return save(c, "避开", "、".join(terms(old + "、" + c.value)))


def pair(c: Command) -> Result:
    """提到特定同行关系时启用对应组合。"""
    require(c)
    tag, k, v = split(c.value, 3)
    put(c, k, v, tag, reason="同行组合")
    return result(c, tag + "出行采用" + v)


actions = [
    Action(
        Spec(
            key="remember",
            area="偏好记录",
            title="记住一条偏好",
            goal="按名称保存内容，同名覆盖旧值",
            sample="兴趣|历史文化",
        ),
        remember,
    ),
    Action(
        Spec(
            key="spending",
            area="偏好记录",
            title="常用预算区间",
            goal="区分人均和全程，按人民币记录上下限",
            sample="人均|800|1500",
        ),
        spending,
    ),
    Action(
        Spec(
            key="scoped",
            area="偏好记录",
            title="按目的地记忆",
            goal="只在用户提到对应目的地时召回",
            sample="北京|早餐|豆汁",
        ),
        scoped,
    ),
    Action(
        Spec(
            key="expiry",
            area="偏好记录",
            title="限期偏好",
            goal="设置有效天数，适用于短期忌口或通票",
            sample="通票|优先免费景点|7",
        ),
        expiry,
    ),
    Action(
        Spec(
            key="extract",
            area="偏好记录",
            title="从原话提取偏好",
            goal="只提取长期倾向，结果先进入待确认区",
            sample="我喜欢逛博物馆，这次想住酒店",
        ),
        extract,
    ),
    Action(
        Spec(
            key="bulk",
            area="偏好记录",
            title="批量导入旅行清单",
            goal="用分号分隔多条名称与偏好，错误时整批取消",
            sample="兴趣|历史；餐饮|清淡",
        ),
        bulk,
    ),
    Action(
        Spec(
            key="visited",
            area="偏好记录",
            title="标记去过的地方",
            goal="规划时降低已去景点的优先级",
            sample="鼓楼、天坛",
        ),
        visited,
    ),
    Action(
        Spec(
            key="wish",
            area="偏好记录",
            title="长期心愿地",
            goal="优先考虑尚未去过的心愿地，按输入顺序保存",
            sample="洛阳、泉州",
        ),
        wish,
    ),
    Action(
        Spec(
            key="avoidance",
            area="偏好记录",
            title="长期避开清单",
            goal="多次追加不重复，规划优先避开",
            sample="高空、漂流",
        ),
        avoidance,
    ),
    Action(
        Spec(
            key="pair",
            area="偏好记录",
            title="按旅伴保存偏好",
            goal="提到特定同行关系时启用对应组合",
            sample="带娃|节奏|午休两小时",
        ),
        pair,
    ),
]
