"""合成笔记验证模型材料的取舍，包括重复作者、匿名内容和短正文。"""

from travel_agent.agent_models import XhsNoteExample
from travel_agent.briefing import normalize
from travel_agent.briefing.controls import select_notes

notes = [
    XhsNoteExample(
        title=key,
        note_id=key if key != "c" else None,
        url="https://www.xiaohongshu.com/explore/" + key,
        author="甲" if key != "c" else None,
        excerpt=body,
    )
    for key, body in zip("abc", ["停车收费每小时10元", "团购停车", "09:00排队"])
]


def test_must_text():
    selected = select_notes(normalize(["正文必须含停车"]), notes)
    assert "".join(n.title for n in selected) == "ab"


def test_reject_text():
    selected = select_notes(normalize(["过滤含团购的笔记"]), notes)
    assert "".join(n.title for n in selected) == "ac"


def test_min_size():
    selected = select_notes(normalize(["笔记至少8字"]), notes)
    assert "".join(n.title for n in selected) == "a"


def test_independent_writer():
    selected = select_notes(normalize(["同作者只留一篇"]), notes)
    assert "".join(n.title for n in selected) == "ac"


def test_identified():
    selected = select_notes(normalize(["只看有署名的笔记"]), notes)
    assert "".join(n.title for n in selected) == "ab"


def test_numeric():
    selected = select_notes(normalize(["笔记只看有价格的"]), notes)
    assert "".join(n.title for n in selected) == "a"


def test_schedule_source():
    selected = select_notes(normalize(["只看标明时刻的笔记"]), notes)
    assert "".join(n.title for n in selected) == "c"


def test_negatives():
    selected = select_notes(normalize(["避坑优先"]), notes)
    assert "".join(n.title for n in selected) == "cab"


def test_verified_id():
    selected = select_notes(normalize(["只要可回溯笔记"]), notes)
    assert "".join(n.title for n in selected) == "ab"


def test_reset_filter():
    selected = select_notes(normalize(["正文必须含停车", "清空笔记筛选"]), notes)
    assert "".join(n.title for n in selected) == "abc"
