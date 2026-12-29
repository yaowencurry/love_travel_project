"""旅途玩法。规则仅在有相应输入证据时参与规划。"""

from __future__ import annotations

from .core import Area, Context, Rule


def mission(c: Context) -> str | None:
    """根据当天地点分配不同观察任务并保留安全边界。"""
    names_match = c.last(r"寻宝地点[: ]+([一-龥、]+)")
    if not (names_match):
        return None
    names = names_match[0]
    tasks = ["找三种颜色", "找一种重复的图案", "记住一个故事", "听两种声音", "画下轮廓"]
    return (
        "，".join(n + tasks[i % len(tasks)] for i, n in enumerate(names.split("、")[:10]))
        + "。只观察，不采集、不离队。"
    )


def photo_story(c: Context) -> str | None:
    """用路线地点生成有开头和结尾的旅行短片镜头表。"""
    names_match = c.last(r"拍摄路线[: ]+([一-龥、]+)")
    if not (names_match):
        return None
    names = names_match[0]
    places = names.split("、")
    if len(places) > 1:
        shots = (
            [places[0] + "开场远景"]
            + [v + ("环境声" if i % 2 else "细节特写") for i, v in enumerate(places[1:-1])]
            + [places[-1] + "收尾定格"]
        )
        return " → ".join(shots) + "。拍人前先取得同意。"


def rotating_guide(c: Context) -> str | None:
    """将每站讲解分配给不同同行人，按顺序轮流主持。"""
    people_match = c.last(r"导游[: ]+([一-龥、]+)")
    places_match = c.last(r"讲解点[: ]+([一-龥、]+)")
    if not (people_match and places_match):
        return None
    people = people_match[0]
    places = places_match[0]
    team = list(dict.fromkeys(people.split("、")))
    return (
        "，".join(team[i % len(team)] + "讲" + spot for i, spot in enumerate(places.split("、")[:16]))
        + "。每人讲一个现场发现。"
    )


def team_draw(c: Context) -> str | None:
    """按报名顺序蛇形分桌，让各组人数相近。"""
    people_match = c.last(r"报名[: ]+([一-龥、]+)")
    count = c.number(r"分(\d{1,7})(?![\d.])队")
    if not (people_match and count):
        return None
    people = people_match[0]
    members = people.split("、")
    if 1 < count <= min(12, len(members)):
        teams = [[] for _ in range(count)]
        for i, person in enumerate(members):
            row, col = divmod(i, count)
            teams[col if row % 2 == 0 else count - 1 - col].append(person)
        return "，".join(f"第{i + 1}队 " + "、".join(group) for i, group in enumerate(teams))


def vote(c: Context) -> str | None:
    """合并同行投票并保留并列首选，平票不代选。"""
    names_match = c.last(r"投票[: ]+([一-龥、]+)")
    if not (names_match):
        return None
    names = names_match[0]
    from collections import Counter

    counts = Counter(names.split("、"))
    top = max(counts.values())
    choices = [x for x in counts if counts[x] == top]
    return f"最高 {top} 票，" + ("并列 " if len(choices) > 1 else "首选 ") + "、".join(choices)


def snack_game(c: Context) -> str | None:
    """按小组共同预算和每份价格规划能挑战几种小吃。"""
    total = c.number(r"小吃挑战(\d{1,7})(?![\d.])元")
    price = c.number(r"每份(\d{1,7})(?![\d.])元")
    packs = c.number(r"每种买(\d{1,7})(?![\d.])份")
    if not (total and price and packs):
        return None
    k, rest = divmod(total, price * packs)
    return f"可尝 {k} 种，还剩 {rest} 元。每种投一次口味票，先排除过敏食材。"


def chain(c: Context) -> str | None:
    """基于当天地点的首尾字生成一组可玩的地名接龙。"""
    names_match = c.last(r"接龙[: ]+([一-龥、]+)")
    if not (names_match):
        return None
    names = names_match[0]
    places = [x for x in dict.fromkeys(names.split("、")) if x][:15]
    chains = []
    for first in places:
        chain = [first]
        while candidate := next((x for x in places if x not in chain and x[0] == chain[-1][-1]), None):
            chain.append(candidate)
        chains.append(chain)
    if chains:
        best = max(chains, key=len)
        return " → ".join(best) + f"。下一人找一个以「{best[-1][-1]}」开头的地点。仅为游戏顺序。"


def album(c: Context) -> str | None:
    """将有限相册页数按旅行天数分配并保留封面。"""
    days = c.number(r"手记(\d{1,7})(?![\d.])天")
    pages = c.number(r"共(\d{1,7})(?![\d.])页")
    cover = c.number(r"封面(\d{1,7})(?![\d.])页")
    if not (days and pages and cover is not None):
        return None
    if pages >= cover:
        average, extra = divmod(pages - cover, days)
        return f"每天 {average} 页，剩 {extra} 页做跨日花絮。每天留一句当天最难忘的话。"


def postcard(c: Context) -> str | None:
    """把当天地点、感受和收件人组合成可编辑的旅行纪念文字。"""
    name_match = c.last(r"给([一-龥]+)的明信片")
    place_match = c.last(r"明信片,在([一-龥]+)")
    note_match = c.last(r"记住了([一-龥]+)")
    if not (name_match and place_match and note_match):
        return None
    name = name_match[0]
    place = place_match[0]
    note = note_match[0]
    return f"{name}，我在{place}。今天最想带回家的是{note}。等见面了，再把这段路讲给你听。"


def memory_quiz(c: Context) -> str | None:
    """从手记列出的地点和线索生成不直接泄题的同行竞猜。"""
    clues_match = c.last(r"回忆竞猜[: ]+([一-龥、]+)")
    answer_match = c.last(r"谜底地点[: ]+([一-龥]+)")
    if not (clues_match and answer_match):
        return None
    clues = clues_match[0]
    answer = answer_match[0]
    hint = next((x[len(answer) :] for x in clues.split("、") if x.startswith(answer)), None)
    if hint:
        return f"我们在哪里{hint}？每人写下地点，再由出题人展示当天的照片。"


area = Area(
    "旅途玩法",
    (
        Rule("亲子寻宝任务", mission, "suggestion", "寻宝地点：西湖、茶园、博物馆"),
        Rule("旅途摄影分镜", photo_story, "suggestion", "拍摄路线：车站、山谷、古镇、江边"),
        Rule("轮值小导游", rotating_guide, "suggestion", "导游：阿文、小兰，讲解点：古桥、茶山、码头"),
        Rule("同行分队", team_draw, "suggestion", "报名：甲、乙、丙、丁、戊，分2队"),
        Rule("目的地投票计票", vote, "suggestion", "投票：山谷、海边、海边、山谷、茶山"),
        Rule("小吃挑战预算", snack_game, "suggestion", "小吃挑战300元，每份15元，每种买2份"),
        Rule("旅行接龙题", chain, "suggestion", "接龙：灵隐寺、西湖、湖滨、滨江"),
        Rule("手记照片配额", album, "suggestion", "手记6天，共25页，封面1页"),
        Rule("生成同行明信片草稿", postcard, "suggestion", "给妈妈的明信片，在大理，记住了傍晚的风"),
        Rule(
            "回忆竞猜卡",
            memory_quiz,
            "suggestion",
            "回忆竞猜：古桥看日落、海边捡贝壳、茶山喝茶，谜底地点：古桥",
        ),
    ),
)
