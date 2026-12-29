"""离线重算原始结果。每次计一个任务，即使有多次模型请求或多条用户消息。"""
from collections import Counter, defaultdict
import csv
import json
import math
from pathlib import Path
import statistics as stats

if __package__:
    from .workspace import batch_path
else:
    from workspace import batch_path

ROOT = batch_path()
CASES = json.loads(Path(__file__).with_name('cases.json').read_text())
# 由需求人工标注出发日期。改期任务使用最终日期，不从模型返回值反推答案。
DATES = {
    'P': '0313 0409 0306 0416 0412 0515 0317 0509 0605 0417 0327 0611 0116 0522 0308 0423 0321 0418 0612 0518 0310 0316 0319 0327 0408 0313 0414 0307 0512 0326 0410 0319 0618 0407 0606 0514 0123 0413 0318 0508 0320 0409 0512 0521 0709 0513 0416 0313 0311 0422'.split(),
    'M': '0320 0410 0508 0320 0417 0306 0416 0515 0312 0410 0320 0408 0314 0409 0509'.split(),
}


def match(focus, text):
    """只判关键主题出现，不把提到某地等同于已核实或一定执行。"""
    return all(any(word in text for word in group.split('/')) for group in focus.split('&'))


def plan_checks(case, turn, session):
    """对照最终服务端行程与语义状态；景区名作为目的地时，另看解析出的所属城市。"""
    facts = (((session.get('budget_state') or {}).get('intent') or {}).get('facts') or {})
    trip = turn['trip'] or {}
    start = DATES[case['id'][0]][int(case['id'][1:])-1]
    checks = {key:trip.get(key)==case[key] for key in ('origin','travelers','days','budget_cny')}
    checks['city'] = case['destination'] in (trip.get('destination'),facts.get('city'))
    checks['date'] = facts.get('start') == f'2027-{start[:2]}-{start[2:]}'
    checks['schedule'] = ([d['day'] for d in turn['days']]==list(range(1,case['days']+1))
        and all(d[k].strip() for d in turn['days'] for k in ('morning','afternoon','evening')))
    # 规划复核可能只发待确认卡，没有助手正文。保留原始状态和分母，
    # 只核对实际存在的正文与日程，不把卡片或用户原文当作答复。
    text = (turn['answers'][-1] if turn['answers'] else '') + json.dumps(turn['days'], ensure_ascii=False)
    checks['focus'] = match(case['focus'], text)
    return checks


def score(case, run, batch=ROOT):
    """独立读取归档，技术失败优先，不能用上一轮已有行程掩盖改排失败。"""
    folder = batch / f"{case['id']}-{run}"
    row = json.loads((folder/'result.json').read_text())
    assert row['case']==case and row['run']==run and row['provider']=='airouter'
    turn = row['turns'][-1]
    session = json.loads((folder/'plans.json').read_text())[turn['session']]
    assert row['archived'] and session['stage']==turn['stage']
    assert [m['content'] for m in session['messages'] if m['role']=='assistant']==turn['answers']
    assert [m['content'] for m in session['messages'] if m['role']=='user']==case['messages'][:len(row['turns'])]
    received = [c for c in row['calls'] if c.get('received')]
    response = turn['answers'][-1] if turn['answers'] else ''
    status = 'ok'
    checks = {}
    if row.get('error') or turn['stage']=='error' or len(row['turns'])!=len(case['messages']):
        status = ('timeout' if '超时' in response or row.get('error')=='TimeoutError' else 'stalled' if '停止重复提问' in response else 'error')
    elif case['kind'] in ('plan','modify'):
        checks = plan_checks(case,turn,session)
    elif case['kind']=='quote':
        # 点评在隔离基线没有连接。禁网的两题是拒答题，只做逐条人工核对，不与查价类混算。
        status='offline_review' if case['id'] in ('Q06','Q10') else 'lookup'
        if status=='offline_review':
            # 禁网场景不要求有报价。这是人工核查队列，不用关键词判定模型是否凭记忆推荐。
            checks['manual_review']=False
        elif case['id'] in ('Q07','Q08','Q09'):
            checks['shops']=any(e['data'].get('dianping',{}).get('shops') for e in session['events'])
        else:
            checks['offers']=any(q['offers'] for q in turn.get('quotes',[]))
    else:
        card = session.get('pending_decision') or {}
        questions = ' '.join(item['title'] for item in card.get('decision_items',[]))
        checks['focus']=match(case['focus'],response+questions)
        if case['kind']=='ask':
            checks['question']=bool(questions or '？' in response or '?' in response)
    # 只看最后一次可交付的快照；天数检查不会把历史草案当成本轮改排完成。
    snapshot=(session['snapshots'] or [{}])[-1]
    stays=[day['overnight'] for day in snapshot.get('itinerary',[]) if day.get('overnight')]
    return dict(id=case['id'],repeat=run,kind=case['kind'],status=status,stage=turn['stage'],
        batch=batch.name,first_seconds=row['calls'][0]['seconds'] if row['calls'] else None,
        meals=len(snapshot.get('meal_recommendations',[])),stays=len(stays),
        linked_stays=sum(bool(s.get('hotel_quote_id')) for s in stays),
        dining_source=any(e['data'].get('dianping',{}).get('shops') for e in session['events']),
        cohort='frozen' if row.get('backend') else 'early',sid=turn['session'],
        turns=len(row['turns']),calls=len(row['calls']),received=len(received),
        tokens=sum(c['tokens'] or 0 for c in received),seconds=row['seconds'],
        failed=','.join(k for k,v in checks.items() if not v),request=' ｜ '.join(case['messages']),
        rubric=case['rubric'],answer=response,
        path=str(folder/'result.json'))


def summary(rows):
    """将技术状态、可机器检查的条件、速度、耗用分开汇总，不给不可计价的请求估算单价。"""
    valid=[r for r in rows if r['status'] in ('ok','offline_review','lookup')]
    durations=sorted(r['seconds'] for r in rows)
    passes=Counter(r['id'] for r in valid if not r['failed'])
    return dict(n=len(rows),valid=len(valid),stages=dict(Counter(r['stage'] for r in rows)),
        statuses=dict(Counter(r['status'] for r in rows)),matched=sum(passes.values()),
        missing=dict(Counter(k for r in valid for k in r['failed'].split(',') if k)),
        all_three=sum(n==3 for n in passes.values()),no_reply=sum(not r['received'] for r in rows),
        turns=sum(r['turns'] for r in rows),calls=sum(r['calls'] for r in rows),
        received=sum(r['received'] for r in rows),tokens=sum(r['tokens'] for r in rows),
        mean=round(stats.mean(durations),2),p50=round(stats.median(durations),2),p95=durations[math.ceil(.95*len(rows))-1])


def write_rows(filename, rows):
    """保留原始答案、人工判读标准和源文件位置，便于沿用同一题检查不同尝试。"""
    with (ROOT/filename).open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def recoveries(rows):
    """只补齐未收到有效返回的编号。汇总同时列出原始数据和补测，不用新结果覆盖首轮。"""
    cases={case['id']:case for case in CASES}
    combined={(r['id'],r['repeat']):r for r in rows}
    extra=[]
    batches={}
    for folder in sorted(ROOT.glob('recover-*')):
        batch=[]
        for item in sorted(folder.glob('???-?/result.json')):
            key,run=item.parent.name.split('-')
            previous=combined[key,int(run)]
            assert not previous['received']
            row=score(cases[key],int(run),folder)
            combined[key,int(run)]=row
            batch.append(row)
        if batch:
            batches[folder.name]=summary(batch) | {'first_over_20s':sum(r['first_seconds']>20 for r in batch)}
            extra.extend(batch)
    if extra:
        assert len({r['sid'] for r in rows+extra})==len(rows)+len(extra)
        write_rows('supplement.csv',extra)
        batches['first_available']=summary(list(combined.values()))
        (ROOT/'supplement.json').write_text(json.dumps(batches,ensure_ascii=False,indent=2))


def main():
    assert len(CASES)==len({c['id'] for c in CASES})==len({c['messages'][0] for c in CASES})==100
    rows=[score(case,i) for case in CASES for i in range(1,4)]
    assert len({r['sid'] for r in rows})==300
    write_rows('detail.csv',rows)
    recoveries(rows)
    groups=defaultdict(list)
    for r in rows:
        groups[r['kind']].append(r)
        groups[r['cohort']].append(r)
        groups['all'].append(r)
        if r['kind'] in ('plan','modify'):
            groups['itinerary'].append(r)
    output={k:summary(v) for k,v in groups.items()}
    (ROOT/'metrics.json').write_text(json.dumps(output,ensure_ascii=False,indent=2))
    for k,v in output.items():
        print(k, v['n'],v['valid'],v['matched'],v['all_three'],v['missing'],v['statuses'])


if __name__=='__main__':
    main()
