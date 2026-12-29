"""用连续用户操作验证每个领域策略，包括输入前提、持久化契约和用户可见结果。"""

import json
from pathlib import Path

import pytest

from travel_agent.coach.catalog import actions
from travel_agent.coach.models import Command, Result

rules = {a.spec.key: a for a in actions}
examples = [
    case
    for file in sorted(Path(__file__).with_name("coach_cases").glob("*.json"))
    for case in json.loads(file.read_text())
]


def test_catalog():
    """禁止覆盖已发布的命令或遗漏领域注册。"""
    assert len(rules) == len(actions) == len(examples)
    assert len({a.spec.title for a in actions}) == len(actions)


@pytest.mark.parametrize(
    "key,value,expected,setup", examples, ids=[case[0] for case in examples]
)
def test_policy(key, value, expected, setup):
    """前序操作走同一领域策略，只在创建档案后添加可供切换的名字。"""
    command = Command()
    history = [] if setup == [] else [("create", "小舟"), *(setup or [])]
    for op, text in [*history, (key, value)]:
        command.op, command.value = op, text
        answer = Result.model_validate_json(rules[op].apply(command).model_dump_json())
        command.profile, command.trip = answer.profile, answer.trip
        if answer.action == "create":
            command.names.append(answer.profile.name)
    assert expected in answer.message
