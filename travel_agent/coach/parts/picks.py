"""推荐清单。只对本次传入的副本执行操作，校验完成后才交给页面提交。"""

from ..core import Action, Spec, require, result, split, terms
from ..models import Command, Result
from ..recommend import find, register, task


def suggest(c: Command) -> Result:
    """给建议分配唯一标识并保存体验标签。"""
    require(c)
    t = c.trip
    v, *tags = split(c.value)
    item = register(t, v, terms(tags[0]) if tags else [])
    return result(c, "已登记" + item.name + " · " + item.id[:8])


def category(c: Command) -> Result:
    """分别记录景点、住宿、餐饮、交通或活动的反馈。"""
    require(c)
    t = c.trip
    t.task = task(c.value)
    return result(c, "当前类别" + t.task)


def shortlist(c: Command) -> Result:
    """逐个登记并按名称去重，不覆盖旧反馈。"""
    require(c)
    t = c.trip
    n = len(t.picks)
    for v in terms(c.value):
        register(t, v, [])
    return result(c, f"新增{len(t.picks) - n}个候选")


def tagging(c: Command) -> Result:
    """纠正体验分类，供反思时查找共性。"""
    require(c)
    t = c.trip
    k, v = split(c.value, 2)
    m = find(t, k)
    m.tags = terms(v)
    return result(c, "标签：" + "、".join(m.tags))


def details(c: Command) -> Result:
    """按名称查看标识、标签和决定。"""
    require(c)
    t = c.trip
    m = find(t, c.value)
    return result(
        c,
        " · ".join([m.name, m.id, m.task, "、".join(m.tags), m.verdict, m.reason]),
        "read",
    )


def pending(c: Command) -> Result:
    """只列当前类别待选且未隐藏的建议。"""
    require(c)
    t = c.trip
    kind = task(c.value)
    return result(
        c,
        "、".join(
            a.name
            for a in t.picks
            if a.task == kind and a.exposed and a.verdict == "待定"
        )
        or "没有待选项",
        "read",
    )


def matching(c: Command) -> Result:
    """在已收到的建议里找同主题地点。"""
    require(c)
    t = c.trip
    return result(
        c,
        "、".join(a.name for a in t.picks if a.exposed and c.value in a.tags)
        or "无匹配",
        "read",
    )


def alias(c: Command) -> Result:
    """纠正错字且保留反馈和标识。"""
    require(c)
    t = c.trip
    k, v = split(c.value, 2)
    if any(a.name == v and a.task == t.task for a in t.picks):
        raise ValueError("该名称已存在。")
    find(t, k).name = v
    return result(c, "已改为" + v)


def conceal(c: Command) -> Result:
    """将未实际展示的一项移出反馈统计。"""
    require(c)
    t = c.trip
    find(t, c.value).exposed = False
    return result(c, "已隐藏" + c.value)


def remove_pick(c: Command) -> Result:
    """只移除选定推荐及对应反馈。"""
    require(c)
    t = c.trip
    t.picks.remove(find(t, c.value))
    return result(c, "已删除" + c.value)


actions = [
    Action(
        Spec(
            key="suggest",
            area="推荐清单",
            title="登记单个推荐",
            goal="给建议分配唯一标识并保存体验标签",
            sample="故宫|历史、建筑",
        ),
        suggest,
    ),
    Action(
        Spec(
            key="category",
            area="推荐清单",
            title="切换推荐类别",
            goal="分别记录景点、住宿、餐饮、交通或活动的反馈",
            sample="餐饮",
        ),
        category,
    ),
    Action(
        Spec(
            key="shortlist",
            area="推荐清单",
            title="导入候选名单",
            goal="逐个登记并按名称去重，不覆盖旧反馈",
            sample="故宫、天坛、鼓楼",
        ),
        shortlist,
    ),
    Action(
        Spec(
            key="tagging",
            area="推荐清单",
            title="修订推荐标签",
            goal="纠正体验分类，供反思时查找共性",
            sample="故宫|建筑、古迹",
        ),
        tagging,
    ),
    Action(
        Spec(
            key="details",
            area="推荐清单",
            title="追溯推荐记录",
            goal="按名称查看标识、标签和决定",
            sample="故宫",
        ),
        details,
    ),
    Action(
        Spec(
            key="pending",
            area="推荐清单",
            title="找出漏选建议",
            goal="只列当前类别待选且未隐藏的建议",
            sample="景点",
        ),
        pending,
    ),
    Action(
        Spec(
            key="matching",
            area="推荐清单",
            title="按标签找推荐",
            goal="在已收到的建议里找同主题地点",
            sample="历史",
        ),
        matching,
    ),
    Action(
        Spec(
            key="alias",
            area="推荐清单",
            title="修正推荐名称",
            goal="纠正错字且保留反馈和标识",
            sample="故宫|故宫博物院",
        ),
        alias,
    ),
    Action(
        Spec(
            key="conceal",
            area="推荐清单",
            title="隐藏误录推荐",
            goal="将未实际展示的一项移出反馈统计",
            sample="故宫",
        ),
        conceal,
    ),
    Action(
        Spec(
            key="remove_pick",
            area="推荐清单",
            title="删除一条推荐历史",
            goal="只移除选定推荐及对应反馈",
            sample="天坛",
        ),
        remove_pick,
    ),
]
