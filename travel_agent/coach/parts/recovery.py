"""纠错与恢复。只对本次传入的副本执行操作，校验完成后才交给页面提交。"""

from ..availability import (
    applies,
    option,
    rank,
    ticket,
)
from ..core import Action, Spec, require, result, split
from ..memory import recall
from ..models import Command, Result


def drop_constraints(c: Command) -> Result:
    """移除包含关键词的唯一要求，保护长期记忆。"""
    require(c)
    t = c.trip
    rows = [k for k in t.constraints if c.value in k]
    if len(rows) != 1:
        raise ValueError("请定位唯一的一条。")
    t.constraints.remove(rows[0])
    return result(c, "已移除" + rows[0])


def remove_expired(c: Command) -> Result:
    """切换出行日期后只清除其他日期信息。"""
    require(c)
    t = c.trip
    if not t.date_key or c.value != "清除异日":
        raise ValueError("请先设置核对日期，输入清除异日。")
    n = len(t.tickets)
    t.tickets = [r for r in t.tickets if applies(t, r)]
    return result(c, f"移除{n - len(t.tickets)}场")


def archive_choices(c: Command) -> Result:
    """从当前类别移除已接受或拒绝的记录，保留未决建议。"""
    require(c)
    t = c.trip
    if c.value != "清理已决":
        raise ValueError("请输入清理已决。")
    n = len(t.picks)
    t.picks = [
        a for a in t.picks if a.task != t.task or a.verdict not in ("接受", "拒绝")
    ]
    return result(c, f"移除{n - len(t.picks)}条已决定推荐")


def no_limits(c: Command) -> Result:
    """重置预算、转场和时长，保留已排除地点和标签。"""
    require(c)
    t = c.trip
    if c.value != "解除上限":
        raise ValueError("请输入解除上限。")
    t.window = t.max_ride = t.max_cost = None
    t.strategies = [
        s for s in t.strategies if "门票合计不超过" not in s and "转场不超过" not in s
    ]
    return result(c, f"恢复{len(rank(c))}个备选")


def reopen(c: Command) -> Result:
    """一次解除一个必备标签，保留其余筛选。"""
    require(c)
    t = c.trip
    t.required.remove(c.value)
    return result(c, "已取消必备" + c.value)


def reset_topic(c: Command) -> Result:
    """只清空当前类别的换向约定，不影响拒绝历史。"""
    require(c)
    t = c.trip
    n = len(t.strategies)
    t.strategies = [x for x in t.strategies if not x.startswith(c.value + "：")]
    return result(c, f"已撤销{n - len(t.strategies)}条策略")


def hide_source(c: Command) -> Result:
    """清除保存的公开链接但保留票况和时间。"""
    require(c)
    t = c.trip
    ticket(t, c.value).link = ""
    return result(c, "网址已移除，票况仍保留")


def restart_trip(c: Command) -> Result:
    """移除当前和上次站序，保留候选、偏好及预约记录。"""
    require(c)
    t = c.trip
    if c.value != "清除路线":
        raise ValueError("请输入清除路线。")
    t.route.clear()
    t.previous.clear()
    return result(c, "路线已清除，固定项仍保留")


def release_all(c: Command) -> Result:
    """重启地点探索，保留明确的拒绝和售罄状态。"""
    require(c)
    t = c.trip
    if c.value != "重启探索":
        raise ValueError("请输入重启探索。")
    n = len(t.excluded)
    t.excluded = []
    return result(c, f"放回{n}个地点，仍检查票况和拒绝")


def review_scope(c: Command) -> Result:
    """区分不适用范围、开关和未确认记忆。"""
    p = require(c)
    chosen = recall(c)
    return result(
        c,
        "、".join(m.key + "未参与" for m in p.entries if m not in chosen) or "全部参与",
        "read",
    )


def restore_cost(c: Command) -> Result:
    """恢复未知金额，避免后续按零元误算。"""
    require(c)
    t = c.trip
    ticket(t, c.value).price = None
    return result(c, "票价改为待核实")


def estimate_retry(c: Command) -> Result:
    """调整游玩分钟并复查剩余候选。"""
    require(c)
    t = c.trip
    k, v = split(c.value, 2)
    o = option(t, k)
    o.stay = int(v)
    return result(c, f"当前匹配{len(rank(c))}个")


actions = [
    Action(
        Spec(
            key="drop_constraints",
            area="纠错与恢复",
            title="删除单个临时要求",
            goal="移除包含关键词的唯一要求，保护长期记忆",
            sample="带娃",
        ),
        drop_constraints,
    ),
    Action(
        Spec(
            key="remove_expired",
            area="纠错与恢复",
            title="清除非本日票况",
            goal="切换出行日期后只清除其他日期信息",
            sample="清除异日",
        ),
        remove_expired,
    ),
    Action(
        Spec(
            key="archive_choices",
            area="纠错与恢复",
            title="清理已决定推荐",
            goal="从当前类别移除已接受或拒绝的记录，保留未决建议",
            sample="清理已决",
        ),
        archive_choices,
    ),
    Action(
        Spec(
            key="no_limits",
            area="纠错与恢复",
            title="解除路线筛选限制",
            goal="重置预算、转场和时长，保留已排除地点和标签",
            sample="解除上限",
        ),
        no_limits,
    ),
    Action(
        Spec(
            key="reopen",
            area="纠错与恢复",
            title="取消必备条件",
            goal="一次解除一个必备标签，保留其余筛选",
            sample="公园",
        ),
        reopen,
    ),
    Action(
        Spec(
            key="reset_topic",
            area="纠错与恢复",
            title="撤销本类全部策略",
            goal="只清空当前类别的换向约定，不影响拒绝历史",
            sample="景点",
        ),
        reset_topic,
    ),
    Action(
        Spec(
            key="hide_source",
            area="纠错与恢复",
            title="移除来源网址",
            goal="清除保存的公开链接但保留票况和时间",
            sample="故宫",
        ),
        hide_source,
    ),
    Action(
        Spec(
            key="restart_trip",
            area="纠错与恢复",
            title="清空路线草案",
            goal="移除当前和上次站序，保留候选、偏好及预约记录",
            sample="清除路线",
        ),
        restart_trip,
    ),
    Action(
        Spec(
            key="release_all",
            area="纠错与恢复",
            title="清除本次排除名单",
            goal="重启地点探索，保留明确的拒绝和售罄状态",
            sample="重启探索",
        ),
        release_all,
    ),
    Action(
        Spec(
            key="review_scope",
            area="纠错与恢复",
            title="检查本次未用记忆",
            goal="区分不适用范围、开关和未确认记忆",
            sample="北京",
        ),
        review_scope,
    ),
    Action(
        Spec(
            key="restore_cost",
            area="纠错与恢复",
            title="取消错误票价",
            goal="恢复未知金额，避免后续按零元误算",
            sample="故宫",
        ),
        restore_cost,
    ),
    Action(
        Spec(
            key="estimate_retry",
            area="纠错与恢复",
            title="修正备选停留时长",
            goal="调整游玩分钟并复查剩余候选",
            sample="景山|10",
        ),
        estimate_retry,
    ),
]
