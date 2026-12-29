"""第二篇文章的离线验证器原型。Python 3.10+，无第三方依赖。

运行 python3 docs/掘金连载/02-证据验证器.py。只覆盖人工标注的活动，不解析用户文本。
五组候选用手工映射的活动重放。补入的属性和来源都是合成数据，不是场馆资料。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from enum import IntEnum
from itertools import product
import json
import sys
from typing import Literal


class State(IntEnum):
    """数值只用于定序。合取取最小，析取取最大，不能把 UNKNOWN 当普通布尔值。"""
    FAIL = 0
    UNKNOWN = 1
    PASS = 2


@dataclass(frozen=True)
class Requirement:
    """这道题的人工答案标准。禁止项按标准地点 ID，新增项要求同一活动满足所有属性。"""
    forbidden: str
    attributes: tuple[str, ...]


@dataclass(frozen=True)
class Activity:
    """ID 由调用方分配，在一个候选版本内唯一。备选不视为已安排。"""
    id: str
    place: str
    status: Literal["scheduled", "optional"] = "scheduled"


@dataclass(frozen=True)
class Fact:
    """关联键带上版本，避免旧活动编号被复用。source 是独立证据引用，不接受模型自证。"""
    version: str
    activity_id: str
    attribute: str
    value: bool
    source: str


@dataclass(frozen=True)
class Report:
    """将删除项和必去项分别保留，便于调用方区分改活动、补证据与结束复核。"""
    deletion: State
    addition: State
    conflicts: tuple[str, ...]
    witnesses: tuple[str, ...]
    unresolved: tuple[tuple[str, str], ...]
    sources: tuple[str, ...]

    @property
    def verdict(self) -> State:
        return min(self.deletion, self.addition)


def verify(rule: Requirement, version: str, activities: tuple[Activity, ...],
           facts: tuple[Fact, ...]) -> Report:
    """只在完整、已规范化的活动清单上判定。地点无法识别、活动漏抽需要上游另外处理。"""
    if not rule.attributes or not rule.forbidden or not version:
        raise ValueError("规则或版本不完整，不能用空条件证明通过")
    if len({a.id for a in activities}) != len(activities):
        raise ValueError("同一版本活动 ID 重复，无法安全关联证据")
    # 接口假定独立资料已由上游审核。无引用、其他版本和无关属性均不参与计算。
    evidence: dict[tuple[str, str], set[bool]] = defaultdict(set)
    references: dict[tuple[str, str], set[str]] = defaultdict(set)
    for f in facts:
        if f.version == version and f.source.strip() and f.attribute in rule.attributes:
            key = (f.activity_id, f.attribute)
            evidence[key].add(f.value)
            references[key].add(f.source)
    # 每条已安排活动只扫描一次，同时保留足以复查的活动 ID 与证据引用。
    conflicts, witnesses, unresolved = [], [], []
    sources: set[str] = set()
    addition = State.FAIL
    for a in activities:
        if a.status != "scheduled":
            continue
        if a.place == rule.forbidden:
            conflicts.append(a.id)
        check = State.PASS
        for attr in rule.attributes:
            key = (a.id, attr)
            values = evidence[key]
            # 正反来源冲突和完全缺失都不能直接下结论。重复的同向来源不提升等级。
            status = State.UNKNOWN if len(values) != 1 else State.PASS if True in values else State.FAIL
            if status == State.UNKNOWN:
                unresolved.append(key)
            sources.update(references[key])
            check = min(check, status)
        if check == State.PASS:
            witnesses.append(a.id)
        addition = max(addition, check)
    deletion = State.FAIL if conflicts else State.PASS
    return Report(deletion, addition, tuple(conflicts), tuple(witnesses),
                  tuple(unresolved), tuple(sorted(sources)))


RULE = Requirement("grotto", ("museum", "indoor"))


def simulate() -> None:
    """③④的活动相同，改写摘要和补类别词都没有资格新增独立证据。"""
    old = (Activity("d1", "grotto"), Activity("d2", "gallery"))
    new = (Activity("d1", "gallery"),)
    both = (Activity("d1a", "grotto"), Activity("d1b", "gallery"))
    results = [verify(RULE, "v2", days, ()) for days in (old, old, new, new, both)]
    assert [r.verdict for r in results] == [State.FAIL, State.FAIL, State.UNKNOWN, State.UNKNOWN, State.FAIL]
    assert results[2] == results[3]
    print("人工映射①至⑤", [r.verdict.name for r in results])
    # 在独立来源中注入两个合成事实，只改变证据，不改变候选。
    museum = Fact("v2", "d1", "museum", True, "fixture:category")
    indoor = Fact("v2", "d1", "indoor", True, "fixture:indoor")
    known = verify(RULE, "v2", new, (museum, indoor))
    assert known.verdict == State.PASS and known.witnesses == ("d1",) and len(known.sources) == 2
    assert verify(RULE, "v2", new, (museum,)).verdict == State.UNKNOWN
    assert verify(RULE, "v3", new, (museum, indoor)).verdict == State.UNKNOWN
    opposite = Fact("v2", "d1", "indoor", False, "fixture:outdoor")
    assert verify(RULE, "v2", new, (museum, opposite)).verdict == State.FAIL
    assert verify(RULE, "v2", new, (museum, indoor, opposite)).verdict == State.UNKNOWN
    assert verify(RULE, "v2", (Activity("d1", "gallery", "optional"),), (museum, indoor)).verdict == State.FAIL
    assert verify(RULE, "v2", (), ()).verdict == State.FAIL
    try:
        verify(RULE, "v2", new + new, ())
    except ValueError:
        pass
    else:
        raise AssertionError("重复活动 ID 不能合并")


def reference(cells: tuple[State, ...]) -> State:
    """独立判据：穷举每个未知属性的真假补全，用普通布尔逻辑计算每个可能世界。"""
    choices = [(False, True) if x == State.UNKNOWN else (x == State.PASS,) for x in cells]
    answers = {(p and q) or (r and s) for p, q, r, s in product(*choices)}
    if len(answers) == 2:
        return State.UNKNOWN
    return State.PASS if True in answers else State.FAIL


def exhaustive() -> dict[str, tuple[int, int]]:
    """固定两项已安排且不含禁去地点的活动，比较两种量词顺序。枚举次数不代表线上概率。"""
    items = (Activity("a", "one"), Activity("b", "two"))
    columns = list(product(("a", "b"), RULE.attributes))
    matrix: Counter[tuple[str, str]] = Counter()
    # 供本地文章交互区使用，四位键依次是两项活动的类别、环境，不在页面端重写判定。
    trials = {}
    for cells in product(State, repeat=4):
        facts = tuple(Fact("v2", aid, attr, value == State.PASS, "fixture:cell")
                      for (aid, attr), value in zip(columns, cells) if value != State.UNKNOWN)
        actual = verify(RULE, "v2", items, facts).verdict
        expected = reference(cells)
        assert actual == expected, (cells, expected, actual)
        # 故意写错的基线：分别找一个博物馆、一个室内活动，允许两条证据来自不同活动。
        p, q, r, s = cells
        split = min(max(p, r), max(q, s))
        matrix[expected.name, split.name] += 1
        trials["".join(str(int(x)) for x in cells)] = (int(split), int(actual))
    assert sum(matrix.values()) == 81
    if "--json" not in sys.argv:
        print("行=独立判据，列=跨活动拼接", sorted(matrix.items()))
    return trials


if __name__ == "__main__":
    if "--json" in sys.argv:
        print(json.dumps(exhaustive()))
    else:
        simulate()
        exhaustive()
