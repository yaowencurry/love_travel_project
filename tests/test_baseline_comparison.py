"""评测分母与配对规则不能因本次模型输出而改变。只用临时合成数据，不发请求。"""
import json
from pathlib import Path

import pytest

from scripts.baseline import compare, report, workspace


def test_p0_09_card_only_cannot_pass_plan_checks():
    """P04-1 和 P46-3 只发改排卡。统计不应崩溃或把卡片当成日程和主题命中。"""
    case = next(c for c in report.CASES if c["id"] == "P04")
    turn = dict(answers=[], days=[], trip=None, card=case["focus"])
    checks = report.plan_checks(case, turn, {})
    assert not checks["schedule"] and not checks["focus"]


def test_original_suite_has_fixed_cases_and_repeat_boundaries():
    """新增题目应另开批次。保留原 100 条、15 条多轮与各类预设日期。"""
    assert len({c['id'] for c in report.CASES}) == len(report.CASES) == 100
    assert sum(len(c['messages']) == 2 for c in report.CASES)==15
    for prefix, dates in report.DATES.items():
        assert [c['id'] for c in report.CASES if c['id'].startswith(prefix)] == [
            f"{prefix}{i:02}" for i in range(1,len(dates)+1)]


def test_batch_name_rejects_parent_directory(monkeypatch):
    monkeypatch.setenv('TRAVEL_EVAL_BATCH','agent-../../somewhere')
    with pytest.raises(ValueError):
        workspace.batch_path()


def fixture(folder: Path, case, run: int, timeout=False):
    """一份正确行程与可选的超时。失败时故意保留已有草稿，确保它不会被计为重新完成。"""
    sid = f'{folder.name}-{run}'
    stage = 'error' if timeout else 'completed'
    message = '理解旅行要求超时' if timeout else '看西湖'
    trip = {k:case[k] for k in ('origin','destination','days','travelers','budget_cny')}
    days = [dict(day=day,morning='散步',afternoon='休息',evening='自由活动') for day in (1,2)]
    turn = dict(session=sid,stage=stage,answers=[message],trip=trip,days=days)
    row = dict(case=case,run=run,provider='airouter',archived=True,turns=[turn],seconds=21 if timeout else 3,
               calls=[dict(seconds=1,phase='intent',model='stub',received=True,tokens=15)])
    session = dict(stage=stage,messages=[dict(role='user',content=case['messages'][0]),
        dict(role='assistant',content=message)],trip_request=trip,events=[],snapshots=[dict(itinerary=days)],
        budget_state=dict(intent=dict(facts=dict(start='2027-03-13'))))
    root = folder / f"{case['id']}-{run}"
    root.mkdir(parents=True)
    (root/'plans.json').write_text(json.dumps({sid:session}))
    (root/'result.json').write_text(json.dumps(row))


def test_compare_never_replaces_timeouts_with_better_retries(tmp_path):
    """首轮错误和配对回退都必须可见。某次补测成功不能改变正式分母。"""
    before, after = tmp_path/'before', tmp_path/'after'
    case = report.CASES[0]
    for n in (1,2,3):
        fixture(before, case, n, n==1)
        fixture(after, case, n, n==2)
    fixture(after/'recover-1', case, 2)
    result = compare.compare(before,after,[case])
    assert (after/'pairs-vs-before.csv').is_file() and not (after/'pairs.csv').exists()
    assert result['paired_itinerary']=={'改善':1,'回退':1,'均通过':1}
    assert result['current']['all']['n']==3 and result['current']['all']['valid']==2
    assert result['current']['all']['all_three']==0 and result['current']['all']['p95']==21


def test_comparison_rejects_mutated_input(tmp_path):
    case = report.CASES[0]
    fixture(tmp_path,case,1)
    with pytest.raises(AssertionError):
        report.score({**case,'messages':['擅自修改后的需求']},1,tmp_path)


def test_previous_completion_does_not_count_as_new_delivery(tmp_path):
    """改排回复可能保留旧行程及完成状态。只有新发快照和完成事件才算本轮交付。"""
    case = {**report.CASES[0], 'messages':[report.CASES[0]['messages'][0], '改到下午游西湖']}
    fixture(tmp_path, case, 1)
    folder = tmp_path / f"{case['id']}-1"
    result_file, archive = folder/'result.json', folder/'plans.json'
    result = json.loads(result_file.read_text())
    sessions = json.loads(archive.read_text())
    session = next(iter(sessions.values()))
    user = dict(role='user', content=case['messages'][1])
    session['messages'].extend([user, dict(role='assistant', content='看西湖')])
    result['turns'].append({**result['turns'][0], 'answers':['看西湖', '看西湖']})
    result_file.write_text(json.dumps(result))
    delivery = [dict(event='agent.snapshot',data={}), dict(event='agent.completed',data={})]
    session['events'] = [*delivery,dict(event='agent.message',data=user)]
    for expected in (0,1):
        archive.write_text(json.dumps(sessions))
        row,_ = compare.audit_task(tmp_path,case,1)
        stats = compare.summarize_task_group([row])
        assert stats['delivered']==1 and stats['fresh_delivered']==expected
        session['events'].extend(delivery)
