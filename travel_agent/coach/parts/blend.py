"""协同规划。只对本次传入的副本执行操作，校验完成后才交给页面提交。"""

from ..availability import blocked, rank, record, ticket
from ..core import Action, Spec, require, result
from ..memory import recall
from ..models import Command, Result
from ..recommend import streak
from ..turn import hints


def monitor(c: Command) -> Result:
    """登记待查场馆，下一次发消息时尝试授权渠道，无渠道则维持未知。"""
    require(c)
    t = c.trip
    if not t.date_key:
        raise ValueError("请先设置票务核对日期。")
    if any(r.place == c.value and r.day == t.date_key for r in t.tickets):
        raise ValueError("已有票况，请先核对。")
    record(t, c.value, "未知", t.date_key, source="授权渠道")
    return result(c, c.value + "待查。未接通渠道时不推断库存。")


def unwatch(c: Command) -> Result:
    """取消按消息查询并将渠道结果标回待确认。"""
    require(c)
    t = c.trip
    r = ticket(t, c.value)
    if r.source != "授权渠道":
        raise ValueError("此地点没有启用复核。")
    r.source = "已停止"
    r.state = "未知"
    r.left = None
    return result(c, "停止复核" + r.place)


def personal(c: Command) -> Result:
    """联用个性化排序和实际不可用地点，预览匹配原因。"""
    require(c)
    matches = [
        o.name + "匹配" + m.key
        for o in rank(c)
        if o.name != c.value
        for m in recall(c)
        if any(k in m.text for k in o.tags)
    ]
    return result(c, "、".join(matches) or "未找到符合偏好的替代", "read")


def voted(c: Command) -> Result:
    """对照备选清单找出本次因明确拒绝被排除的项。"""
    require(c)
    t = c.trip
    kind = next((a.task for a in t.picks if a.task == c.value), None)
    return result(
        c,
        "已过滤"
        + "、".join(
            a.name
            for a in t.picks
            if a.task == kind
            and a.exposed
            and a.verdict == "拒绝"
            and any(o.name == a.name for o in t.options)
        ),
        "read",
    )


def clash(c: Command) -> Result:
    """已采纳的地点后来售罄时单独预警。"""
    require(c)
    t = c.trip
    return result(
        c,
        "、".join(
            a.name + "已选但不可用"
            for a in t.picks
            if a.verdict == "接受" and a.name in blocked(t)
        )
        or "未发现冲突",
        "read",
    )


def preference_filter(c: Command) -> Result:
    """列出因个人回避标签不能入选的地点和具体标签。"""
    require(c)
    t = c.trip
    rows = [
        o.name + "含" + k
        for o in t.options
        for k in o.tags
        if any(m.key == "避开" and k in m.text for m in recall(c))
    ]
    return result(c, "、".join(rows) or "无回避冲突", "read")


def must_check(c: Command) -> Result:
    """固定地点不可用时保留原位并列出人工确认项。"""
    require(c)
    t = c.trip
    return result(
        c,
        "、".join(k + "固定且不可用，请先核实预约" for k in t.pinned if k in blocked(t))
        or "无已知冲突",
        "read",
    )


def fresh(c: Command) -> Result:
    """启用记忆时从排序结果中去掉既往足迹。"""
    p = require(c)
    t = c.trip
    if not p.enabled or t.ignore:
        raise ValueError("本次已停用记忆。")
    return result(
        c,
        "按已记足迹未去过："
        + "、".join(o.name for o in rank(c) if o.name not in p.seen),
        "read",
    )


def by_reason(c: Command) -> Result:
    """多次嫌远时预览最近且有明确转场的地点。"""
    require(c)
    t = c.trip
    if sum("太远" in x.reason for x in streak(t)) < 2:
        raise ValueError("尚无重复的距离反馈。")
    rows = [o for o in rank(c) if o.ride is not None]
    return result(
        c,
        "改为就近：" + min(rows, key=lambda o: o.ride).name
        if rows
        else "请补充转场耗时",
        "read",
    )


def group_free(c: Command) -> Result:
    """超预算时只保留已知零票价备选，仍需确认是否预约。"""
    require(c)
    return result(
        c,
        "、".join(o.name + "免票，预约待核实" for o in rank(c) if o.cost == 0)
        or "无已知免费备选",
        "read",
    )


def chain(c: Command) -> Result:
    """按原路线顺序分配不重复的合格备选，固定项不动。"""
    require(c)
    t = c.trip
    if c.value != "确认连换":
        raise ValueError("请输入确认连换。")
    bad = [k for k in t.route if k in blocked(t) and k not in t.pinned]
    pool = [o.name for o in rank(c) if o.name not in t.route]
    if not bad or len(pool) < len(bad):
        raise ValueError("没有可改排站点或合格备选不足。")
    pairs = dict(zip(bad, pool))
    t.previous = t.route
    t.route = [pairs.get(k, k) for k in t.route]
    return result(c, "→".join(t.route) + "，须复核票况与衔接")


def brief(c: Command) -> Result:
    """查看模型将收到的偏好、避开项、候选与本次调整。"""
    require(c)
    h = hints(c)
    return result(
        c,
        "\n".join(
            k + "：" + "、".join(v)
            for k, v in [
                ("偏好", h.preferences),
                ("要求", h.instructions),
                ("避开", h.avoid),
                ("备选", h.alternatives),
                ("反馈", h.feedback),
            ]
            if v
        )
        or "暂无资料",
        "read",
    )


actions = [
    Action(
        Spec(
            key="monitor",
            area="协同规划",
            title="启用指定日期票务复核",
            goal="登记待查场馆，下一次发消息时尝试授权渠道，无渠道则维持未知",
            sample="故宫",
        ),
        monitor,
    ),
    Action(
        Spec(
            key="unwatch",
            area="协同规划",
            title="停止指定地点复核",
            goal="取消按消息查询并将渠道结果标回待确认",
            sample="故宫",
        ),
        unwatch,
    ),
    Action(
        Spec(
            key="personal",
            area="协同规划",
            title="按长期兴趣换站",
            goal="联用个性化排序和实际不可用地点，预览匹配原因",
            sample="故宫",
        ),
        personal,
    ),
    Action(
        Spec(
            key="voted",
            area="协同规划",
            title="检查被拒地点是否回流",
            goal="对照备选清单找出本次因明确拒绝被排除的项",
            sample="景点",
        ),
        voted,
    ),
    Action(
        Spec(
            key="clash",
            area="协同规划",
            title="复查已选地点的票况",
            goal="已采纳的地点后来售罄时单独预警",
            sample="检查",
        ),
        clash,
    ),
    Action(
        Spec(
            key="preference_filter",
            area="协同规划",
            title="找长期回避项影响",
            goal="列出因个人回避标签不能入选的地点和具体标签",
            sample="检查",
        ),
        preference_filter,
    ),
    Action(
        Spec(
            key="must_check",
            area="协同规划",
            title="固定预约风险提示",
            goal="固定地点不可用时保留原位并列出人工确认项",
            sample="检查",
        ),
        must_check,
    ),
    Action(
        Spec(
            key="fresh",
            area="协同规划",
            title="只看没去过的候选",
            goal="启用记忆时从排序结果中去掉既往足迹",
            sample="新体验",
        ),
        fresh,
    ),
    Action(
        Spec(
            key="by_reason",
            area="协同规划",
            title="按远近反馈找最近替代",
            goal="多次嫌远时预览最近且有明确转场的地点",
            sample="距离",
        ),
        by_reason,
    ),
    Action(
        Spec(
            key="group_free",
            area="协同规划",
            title="全员免费候选",
            goal="超预算时只保留已知零票价备选，仍需确认是否预约",
            sample="免费",
        ),
        group_free,
    ),
    Action(
        Spec(
            key="chain",
            area="协同规划",
            title="连换多处不可用地点",
            goal="按原路线顺序分配不重复的合格备选，固定项不动",
            sample="确认连换",
        ),
        chain,
    ),
    Action(
        Spec(
            key="brief",
            area="协同规划",
            title="预览下次规划依据",
            goal="查看模型将收到的偏好、避开项、候选与本次调整",
            sample="预览",
        ),
        brief,
    ),
]
