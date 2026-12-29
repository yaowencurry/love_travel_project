"""检索意图。规则仅在有相应输入证据时参与规划。"""

from __future__ import annotations

import re

from .core import Area, Context, Rule


def refine(c: Context, default: str) -> str:
    """沿用既有主题策略，仅将预览提取出的检索条件用于关键词请求，不影响分享链接阅读。"""
    # 用户重置后再指定新主题，须允许新选择生效。
    if "重置检索主题" in c.text or "清空搜索兴趣" in c.text:
        tail = re.split(r"重置检索主题|清空搜索兴趣", c.text)[-1].strip(" ,。\n")
        if not tail:
            return default.split()[0] + " 旅行攻略"
        c = Context(tuple(tail.splitlines()))
    terms = default.split()
    for rule in area.rules:
        if rule.fn(c):
            terms = transform(rule.fn.__name__, c, [t for t in terms if t != "旅行攻略"])
    if not terms:
        return "旅行攻略"
    if len(terms) == 1:
        terms.append("旅行攻略")
    return " ".join(dict.fromkeys(terms))


def transform(name: str, c: Context, terms: list[str]) -> list[str]:
    # 操作表按优先级执行；检索词只取地点、活动和短限定词。
    if name == "focus":
        found = c.last(r"(?:重点搜|只搜|只查关键词)[: ]*([一-龥]{2,16})")
        if found:
            return [terms[0], found[0]]
    if name == "omit":
        word = c.last(r"(?:不再查|不要搜|排除关键词)[: ]*([一-龥]{2,12})")
        if word:
            return [terms[0]] + [t for t in terms[1:] if word[0] not in t]
    if name == "season":
        season = c.last(r"(?<!\d)(1[012]|[1-9])月去(赏花|看雪|看红叶|看枫叶)")
        if season:
            return [*terms, season[0] + "月", season[1]]
    if name == "area_focus":
        area_name = c.last(r"(?:范围限定|仅限区域)[: ]*([一-龥]{2,12})")
        if area_name:
            return [terms[0], area_name[0], *terms[1:]]
    if name == "access":
        return [*terms, "无障碍入口", "电梯"]
    if name == "last_mile":
        return [*terms, "散场", "末班车"]
    if name == "rain":
        return [*terms, "雨天", "室内"]
    if name == "aliases":
        return [*terms, *alias_terms(c)]
    if name == "reset":
        return [terms[0], "旅行攻略"]
    if name == "privacy":
        return [t for t in terms if not re.search(r"1[3-9]\d{9}|@", t)]
    return terms


def alias_terms(c: Context) -> list[str]:
    """将肯定的活动描述合并为通用兴趣。"""
    mapping = {"遛娃": "亲子", "出片": "拍照", "找桩": "充电", "泡汤": "温泉", "爬山": "徒步"}
    return [v for k, v in mapping.items() if re.search(r"(?<!不)" + k, c.text)]


def focus(c: Context) -> str | None:
    """让明确指定的搜索主题覆盖旧偏好，避免宽泛结果。"""
    word_match = c.last(r"(?:重点搜|只搜|只查关键词)[: ]*([一-龥]{2,16})")
    if not (word_match):
        return None
    word = word_match[0]
    return f"关键词主题改为 {word}，保留目的地，不沿用之前的主题。"


def omit(c: Context) -> str | None:
    """取消一个已有主题时保留其余有效主题。"""
    word_match = c.last(r"(?:不再查|不要搜|排除关键词)[: ]*([一-龥]{2,12})")
    if not (word_match):
        return None
    word = word_match[0]
    return f"从关键词中排除 {word}，不删除其他有效的兴趣。"


def season(c: Context) -> str | None:
    """季节性景观补上月份并提醒避免使用跨季照片。"""
    month_match = c.last(r"(?<!\d)(1[012]|[1-9])月去(?:看|赏)?(?:花|雪|红叶|枫叶|赏花)")
    theme_match = c.last(r"月去(赏花|看雪|看红叶|看枫叶)")
    if not (month_match and theme_match):
        return None
    month = month_match[0]
    theme = theme_match[0]
    return f"检索加入 {month}月 {theme}，按当季花期或雪况复查。"


def area_focus(c: Context) -> str | None:
    """主目的地下指定街区时限定小范围结果。"""
    place_match = c.last(r"(?:范围限定|仅限区域)[: ]*([一-龥]{2,12})")
    if not (place_match):
        return None
    place = place_match[0]
    return f"检索范围缩小到 {place}，跨区地点只作备选。"


def access(c: Context) -> str | None:
    """补搜无障碍入口与电梯而非笼统景点介绍。"""
    access_match = c.last(r"(?:坐轮椅|带轮椅|使用轮椅|需要无障碍)")
    if not (access_match):
        return None
    return f"检索补充 无障碍入口 电梯，重点核对全程是否连续可通行。"


def last_mile(c: Context) -> str | None:
    """晚归需求补查散场接驳与末班信息。"""
    late_match = c.last(r"(?:看完演唱会怎么回|查末班车|散场后怎么走)")
    if not (late_match):
        return None
    return f"补查 散场 末班车，具体时刻以运营方为准。"


def rain(c: Context) -> str | None:
    """按原活动兴趣补查附近可替代的室内场地。"""
    wet_match = c.last(r"(?:雨天备选|下雨去哪|下雨怎么办)")
    if not (wet_match):
        return None
    return f"在原主题上加 雨天 室内，优先查不需要临时预约的替代项。"


def aliases(c: Context) -> str | None:
    """把用户常用的旅行口语转换为可复用检索词。"""
    alias_match = c.last(r"(?<!不)(?:遛娃|出片|找桩|泡汤|爬山)")
    if not (alias_match):
        return None
    return "把口语转为 " + " ".join(alias_terms(c)) + "，合并同义搜索。"


def reset(c: Context) -> str | None:
    """用户要求重置时清除历史检索主题。"""
    clear_match = c.last(r"重置检索主题|清空搜索兴趣")
    if not (clear_match):
        return None
    return f"本次恢复目的地通用攻略，不携带早前的筛选条件。"


def privacy(c: Context) -> str | None:
    """防止把含手机号或邮箱的兴趣描述交给笔记检索。"""
    contact_match = c.last(r"(?<!\d)1[3-9]\d{9}(?!\d)|[\w.-]+@[\w.-]+\.\w+")
    if not (contact_match):
        return None
    return f"检索前剔除联系方式，仅保留地点和可公开的主题。"


area = Area(
    "检索意图",
    (
        Rule("精准主题检索", focus, "source", "去杭州，重点搜：龙井村茶园"),
        Rule("排除旧偏好", omit, "source", "停车和美食，不再查停车"),
        Rule("季节限定", season, "source", "3月去赏花"),
        Rule("街区缩小范围", area_focus, "source", "找美食，范围限定：湖滨商圈"),
        Rule("轮椅路线取证", access, "source", "同行要坐轮椅"),
        Rule("末班车线索", last_mile, "source", "看完演唱会怎么回去"),
        Rule("雨天替代检索", rain, "source", "亲子游，找雨天备选"),
        Rule("俗称归并", aliases, "source", "遛娃和出片"),
        Rule("重置攻略兴趣", reset, "source", "重置检索主题"),
        Rule("查询隐私保护", privacy, "source", "联系人13900000000，想查停车"),
    ),
)
