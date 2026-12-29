"""资料筛选。规则仅在有相应输入证据时参与规划。"""

from __future__ import annotations

from .core import Area, Context, Rule


def share_order(c: Context) -> str | None:
    """在多链接消息中说明默认读哪一篇，实际转到末篇。"""
    from ..note_queries import NOTE_LINK

    links = list(dict.fromkeys(NOTE_LINK.findall(c.messages[-1]))) if c.messages else []
    if len(links) > 1 and not c.last(r"只读第\d+篇"):
        return f"收到 {len(links)} 篇，默认读第 {len(links)} 篇。可以指定只读第几篇。"


def unlink(c: Context) -> str | None:
    """允许放弃过往笔记，回到按当前目的地检索。"""
    stop_match = c.last(r"忽略(?:之前的|旧)?链接|不看这篇|重新按关键词搜")
    if not (stop_match):
        return None
    return f"不再沿用旧链接。仅在允许检索时按当前地点和主题重新搜索。"


def choose_share(c: Context) -> str | None:
    """允许选择分享列表中间的一篇作为资料范围。"""
    pick = c.number(r"只读第(\d{1,7})(?![\d.])篇")
    if not (pick):
        return None
    return f"指定第 {pick} 篇，从最近一批分享中选择。正文读取成功前不引用。"


def unique_share(c: Context) -> str | None:
    """同一链接粘贴多次时按首次出现顺序编排，避免选错。"""
    from ..note_queries import NOTE_LINK

    links = [url.rstrip(".") for url in NOTE_LINK.findall(c.messages[-1])] if c.messages else []
    if len(links) > len(set(links)):
        return f"去重后 {len(set(links))} 篇，已按首次出现的顺序编号。"


def invalid_pick(c: Context) -> str | None:
    """指定笔记不存在时禁止退回宽泛搜索。"""
    pick = c.number(r"只读第(\d{1,7})(?![\d.])篇")
    if not (pick is not None):
        return None
    from ..note_queries import NOTE_LINK

    batch = next((NOTE_LINK.findall(m) for m in reversed(c.messages) if NOTE_LINK.search(m)), [])
    count = len(set(batch))
    if not 1 <= pick <= count:
        return f"只有 {count} 篇可选，序号 {pick} 无效，暂停笔记搜索并等待补充。"


def local_only(c: Context) -> str | None:
    """用户粘贴攻略后能禁止补查其他攻略。"""
    local_match = c.last(r"只用(?:我贴的|粘贴的|我的)资料|仅参考原文")
    if not (local_match):
        return None
    return f"仅参考用户资料，不发起攻略搜索。票价、开放日等没有依据的字段保留待核实。"


def online_only(c: Context) -> str | None:
    """对不稳定的笔记渠道可单独关闭并保留网页能力。"""
    allow_match = c.last(r"只查网页|仅查网页|跳过小红书|禁用小红书")
    if not (allow_match):
        return None
    return f"跳过小红书，不复用历史笔记。在允许联网时保留网页攻略。"


def notes_only(c: Context) -> str | None:
    """限制预取和后续工具都不访问网页攻略。"""
    only_match = c.last(r"只查小红书|仅查小红书")
    if not (only_match):
        return None
    return f"只用小红书线索，不补查网页。失败后保留待核实项。"


def need_share(c: Context) -> str | None:
    """要求只读分享却没有链接时暂停关键词搜索。"""
    only_match = c.last(r"只读分享链接")
    if not (only_match):
        return None
    from ..note_queries import latest_link

    if not latest_link(list(c.messages)):
        return "缺少可读链接，请贴入小红书分享链接。本轮不执行关键词搜索。"


def new_city(c: Context) -> str | None:
    """跨城修改时避免把上个目的地的笔记当成本地依据。"""
    new_match = c.last(r"目的地改(?:为|成)|换个城市|换目的地")
    if not (new_match):
        return None
    return f"本次不沿用旧城市的分享链接。需要跨城对比时请重新指定材料。"


area = Area(
    "资料筛选",
    (
        Rule(
            "多篇选择顺序",
            share_order,
            "source",
            "看看 https://www.xiaohongshu.com/explore/a 和 https://www.xiaohongshu.com/explore/b",
        ),
        Rule("退出旧分享", unlink, "source", "不看这篇，换成搜停车"),
        Rule(
            "按序指定笔记",
            choose_share,
            "source",
            "https://www.xiaohongshu.com/explore/a https://www.xiaohongshu.com/explore/b 只读第1篇",
        ),
        Rule(
            "重复分享去重",
            unique_share,
            "source",
            "https://www.xiaohongshu.com/explore/a https://www.xiaohongshu.com/explore/a",
        ),
        Rule("序号越界保护", invalid_pick, "warning", "https://www.xiaohongshu.com/explore/a 只读第5篇"),
        Rule("只用自带资料", local_only, "source", "只用我贴的资料，西湖下午游览"),
        Rule("允许网页跳过笔记", online_only, "source", "杭州亲子，只查网页"),
        Rule("只用笔记检索", notes_only, "source", "只查小红书，推荐上海停车场"),
        Rule("缺少指定链接保护", need_share, "warning", "只读分享链接，先看看我发的那篇"),
        Rule("更换城市解除旧出处", new_city, "source", "目的地改为厦门"),
    ),
)
