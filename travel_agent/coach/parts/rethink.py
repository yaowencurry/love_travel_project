"""重新推荐。只对本次传入的副本执行操作，校验完成后才交给页面提交。"""

from collections import Counter

from ..core import Action, Spec, require, result, split, terms
from ..models import Command, Result
from ..recommend import feedback, find, reflection, respond, strategy, streak, task


def reflect(c: Command) -> Result:
    """第三个不同地点被拒时复盘共同原因，给出下一步。"""
    require(c)
    response = feedback(c, "拒绝")
    recent = streak(c.trip)
    if len(recent) < 3:
        response.message += f" 还需{3 - len(recent)}个不同建议才复盘。"
        return response
    # 允许对已拒绝的第三项重新复盘，不重复写反馈、不累加计数。
    response.message = (
        "最近三项：" + "、".join(m.name for m in recent[:3]) + "。" + reflection(c.trip)
    )
    response.message += " 如有新的限制，可直接回复或在「将主要拒因改写成目标」中指定。"
    return response


def counter(c: Command) -> Result:
    """按类别显示还差几次及对应对象。"""
    require(c)
    t = c.trip
    t.task = task(c.value)
    seq = streak(t)
    return result(
        c,
        f"还差{max(0, 3 - len(seq))}项触发。" + "、".join(a.name for a in seq),
        "read",
    )


def signals(c: Command) -> Result:
    """按次数列出用户明确表达的原因。"""
    require(c)
    t = c.trip
    t.task = task(c.value)
    counts = Counter(i.reason for i in streak(t) if i.reason)
    return result(
        c,
        "、".join(f"{k} {n}次" for k, n in counts.most_common()) or "尚无明确原因",
        "read",
    )


def pattern(c: Command) -> Result:
    """找出连续拒绝中的重复标签，供用户判断。"""
    require(c)
    t = c.trip
    t.task = task(c.value)
    counts = Counter(tag for a in streak(t) for tag in a.tags)
    return result(
        c,
        "、".join(f"{k}出现{v}次" for k, v in counts.items() if v > 1)
        or "未发现共同标签",
        "read",
    )


def focus_reason(c: Command) -> Result:
    """用户指定要怎样解决重复出现的问题。"""
    require(c)
    t = c.trip
    r, v = split(c.value, 2)
    if not any(r in i.reason for i in streak(t)):
        raise ValueError("找不到这条原因。")
    return strategy(c, "针对" + r + "优先" + v)


def protect(c: Command) -> Result:
    """将被拒地点仍然喜欢的部分列为保留条件。"""
    require(c)
    t = c.trip
    k, v = split(c.value, 2)
    if find(t, k).verdict != "拒绝":
        raise ValueError("请选择被拒绝的地点。")
    return strategy(c, "另选地点但保留" + v)


def exclude_tag(c: Command) -> Result:
    """本次备选不再包含指定标签。"""
    require(c)
    t = c.trip
    t.forbidden = list(dict.fromkeys(t.forbidden + terms(c.value)))
    return result(c, "本次排除" + c.value)


def recover_tag(c: Command) -> Result:
    """恢复一个标签的推荐资格。"""
    require(c)
    t = c.trip
    t.forbidden.remove(c.value)
    return result(c, "已恢复" + c.value)


def appeal(c: Command) -> Result:
    """只在特定条件满足时重开候选。"""
    require(c)
    t = c.trip
    k, v = split(c.value, 2)
    a = find(t, k)
    respond(t, a, "待定")
    return strategy(c, "仅当" + v + "才重新推荐" + k)


def no_more(c: Command) -> Result:
    """保留已选项，其余建议暂时不再主动追加。"""
    require(c)
    t = c.trip
    t.task = task(c.value)
    return strategy(c, "停止追加" + t.task + "，保留已选结果")


actions = [
    Action(
        Spec(
            key="reflect",
            area="重新推荐",
            title="拒绝后换方向",
            goal="第三个不同地点被拒时复盘共同原因，给出下一步",
            sample="鼓楼|太远",
        ),
        reflect,
    ),
    Action(
        Spec(
            key="counter",
            area="重新推荐",
            title="核对连续拒绝计数",
            goal="按类别显示还差几次及对应对象",
            sample="景点",
        ),
        counter,
    ),
    Action(
        Spec(
            key="signals",
            area="重新推荐",
            title="统计重复拒因",
            goal="按次数列出用户明确表达的原因",
            sample="景点",
        ),
        signals,
    ),
    Action(
        Spec(
            key="pattern",
            area="重新推荐",
            title="识别共同体验特征",
            goal="找出连续拒绝中的重复标签，供用户判断",
            sample="景点",
        ),
        pattern,
    ),
    Action(
        Spec(
            key="focus_reason",
            area="重新推荐",
            title="将主要拒因改写成目标",
            goal="用户指定要怎样解决重复出现的问题",
            sample="太远|就近",
        ),
        focus_reason,
    ),
    Action(
        Spec(
            key="protect",
            area="重新推荐",
            title="换方向但保留亮点",
            goal="将被拒地点仍然喜欢的部分列为保留条件",
            sample="故宫|红墙",
        ),
        protect,
    ),
    Action(
        Spec(
            key="exclude_tag",
            area="重新推荐",
            title="避开一个体验类型",
            goal="本次备选不再包含指定标签",
            sample="排队",
        ),
        exclude_tag,
    ),
    Action(
        Spec(
            key="recover_tag",
            area="重新推荐",
            title="撤销过度排除",
            goal="恢复一个标签的推荐资格",
            sample="排队",
        ),
        recover_tag,
    ),
    Action(
        Spec(
            key="appeal",
            area="重新推荐",
            title="重新考虑某个地点",
            goal="只在特定条件满足时重开候选",
            sample="故宫|不用排队",
        ),
        appeal,
    ),
    Action(
        Spec(
            key="no_more",
            area="重新推荐",
            title="停止当前类别推荐",
            goal="保留已选项，其余建议暂时不再主动追加",
            sample="景点",
        ),
        no_more,
    ),
]
