"""从两批归档独立重算同行指标。运行时不调用模型，拒绝不配对的样本或重复的会话。"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import statistics

from .diagnose import fresh_completion
from .report import CASES, score, summary
from .workspace import batch_path, REPO


def audit_task(batch, case, repeat):
    """和首轮使用同一评分函数，额外读取卡片题型与预算状态，不改变原有判断。"""
    row = score(case,repeat,batch)
    path = Path(row['path'])
    record = json.loads(path.read_text())
    session = json.loads(path.with_name('plans.json').read_text())[row['sid']]
    budget = session.get('budget_state') or {}
    # 重复题由真实发布的决策卡识别，餐饮规则触发的无结果回复另记；错误消息不能计为成功。
    cards = [event['data'] for event in session['events'] if event['event']=='agent.decision_required']
    items = [item for card in cards for item in card.get('decision_items',[])]
    questions = sum(item.get('topic')=='meal_budget' for item in items)
    snapshots = session['snapshots']
    latest = snapshots[-1] if snapshots else {}
    trip = session.get('trip_request') or {}
    # 和独立扩展集共享本轮交付判定，保持历史比较口径一致。
    fresh = fresh_completion(session['events'], len(case['messages']))
    row.update(accepted=row['status']=='ok' and not row['failed'],meal_questions=questions,
               fresh_completion=fresh,
               # 每项按任务去重。只统计最终可观察到的核验标记，不把执行过的所有规则算成纠错。
               checks=sorted({(c['key'],c['level']) for m in session['messages']
                              if m['role']=='assistant' for c in m.get('checks',[])}),
               pending_amount=budget.get('pending_amount'),amount=trip.get('budget_cny'),
               target=case.get('budget_cny'),card_count=len(cards),
               has_plan=bool(latest.get('itinerary')),message_count=len(record['turns'][-1]['answers']),
               # 新归档按最后一条服务端核验标记识别。旧归档保留原本的固定文案判据。
               blocked=any(c['key']=='merchant_evidence_refused' for c in session['messages'][-1].get('checks',[]))
                       or row['answer']=='没有找到证据充分、符合你要求的住宿或餐饮推荐。这部分可以自行安排。')
    return row,record['calls']


def summarize_task_group(rows):
    """阈值均以本组所有任务为分母。技术失败与缺资料单列，以免拒答被误作有效报价。"""
    ok = [r for r in rows if r['status']=='ok']
    return summary(rows) | dict(
        delivered=sum(r['stage']=='completed' and r['accepted'] for r in rows),
        # 保留 delivered 历史定义，另列通过同样检查且本轮有交付事件、没有被拒绝的任务。
        fresh_delivered=sum(r['stage']=='completed' and r['accepted'] and r['fresh_completion']
                            and not r['blocked'] and r['has_plan'] for r in rows),
        pending=sum(bool(r['pending_amount']) for r in rows),
        first_timeouts=sum(r['status']=='timeout' and '理解旅行要求超时' in r['answer'] for r in rows),
        stalled_meals=sum(r['status']=='stalled' and any(k in r['answer'] for k in ('餐','午饭')) for r in rows),
        meal_question_tasks=sum(bool(r['meal_questions']) for r in rows),
        blocked=sum(r['blocked'] for r in rows),
        check_tasks=sum(bool(r['checks']) for r in rows),
        check_counts=dict(Counter(f'{key}/{level}' for r in rows for key,level in r['checks'])),
        unlinked_nights=sum(r['stays']-r['linked_stays'] for r in ok),
        meals_without_shop=sum(r['meals'] for r in ok if not r['dining_source']),
        tasks_with_meals=sum(bool(r['meals']) for r in ok),
        verified_offers=sum(r['status']=='lookup' and not r['failed'] for r in rows),
    )


def collect(batch, cases):
    """所有编号逐条检查真实请求、归档、回复、分组和用量。补测目录永不替换正式分母。"""
    rows, calls = [], []
    groups = defaultdict(list)
    for case in cases:
        for i in (1,2,3):
            row, requests = audit_task(batch,case,i)
            rows.append(row)
            calls.extend(requests)
            groups['all'].append(row)
            groups[row['kind']].append(row)
            if row['kind'] in ('plan','modify'):
                groups['itinerary'].append(row)
            if row['kind']=='quote':
                number = int(row['id'][1:])
                group = 'offline' if number in (6,10) else 'hotels' if number<=5 else 'dining'
                groups[group].append(row)
    stats = {k:summarize_task_group(group) for k,group in groups.items()}
    by_phase = defaultdict(list)
    for call in calls:
        by_phase[call.get('phase', 'unclassified')].append(call)
    stats['usage'] = {phase:dict(attempts=len(items),
        returned=sum(bool(c.get('received')) for c in items),tokens=sum(c.get('tokens') or 0 for c in items),
        seconds=round(sum(c['seconds'] for c in items),2),
        median=round(statistics.median(c['seconds'] for c in items),2),
        over20=sum(c['seconds']>20 for c in items))
        for phase,items in by_phase.items()}
    stats['response_models'] = dict(Counter(c['model'] for c in calls if c.get('received')))
    stats['input_tokens'] = sum(c.get('input') or 0 for c in calls)
    stats['output_tokens'] = sum(c.get('output') or 0 for c in calls)
    return rows,stats


def compare(before,after,cases):
    """同时保留改善和回退编号。相同编号不表示同一模型随机种子。"""
    old,a = collect(before,cases)
    new,b = collect(after,cases)
    assert len({r['sid'] for r in old+new})==len(cases)*6
    pairs = []
    changes=Counter()
    fields=('status','stage','failed','seconds','tokens','amount','pending_amount','meal_questions',
            'blocked','fresh_completion','checks','meals','stays','answer','path')
    for first,second in zip(old,new,strict=True):
        assert (first['id'],first['repeat'])==(second['id'],second['repeat'])
        tag='其他'
        if first['kind'] in ('plan','modify'):
            tag={(True,True):'均通过',(False,True):'改善',(True,False):'回退',(False,False):'均未通过'}[
                first['accepted'],second['accepted']]
            changes[tag]+=1
        pair={'编号':first['id'],'序号':first['repeat'],'需求':first['request'],'行程基本检查':tag}
        for key in fields:
            pair['旧_'+key]=first[key]
            pair['新_'+key]=second[key]
        pairs.append(pair)
    # 定向复测需要同时和旧基线、正式新版比较。对非默认参照单独命名，互不覆盖。
    suffix = '' if before.name=='agent-baseline' else f'-vs-{before.name}'
    with (after/f'pairs{suffix}.csv').open('w',newline='',encoding='utf-8-sig') as file:
        writer = csv.DictWriter(file,fieldnames=pairs[0])
        writer.writeheader()
        writer.writerows(pairs)
    report={'reference_batch':before.name,'current_batch':after.name,
            'baseline':a,'current':b,'paired_itinerary':changes}
    (after/f'comparison{suffix}.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    return report


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--reference',default='agent-baseline',help='对照批次的目录名')
    parser.add_argument('--ids',nargs='+',help='只比指定需求，必须每条都有三次')
    args=parser.parse_args()
    cases=[c for c in CASES if not args.ids or c['id'] in args.ids]
    if not cases or args.ids and len(cases)!=len(set(args.ids)):
        parser.error('不认识的需求编号')
    batch=batch_path()
    old=batch_path(args.reference)
    if batch==old or batch==REPO/'.tmp/agent-baseline':
        parser.error('请用 TRAVEL_EVAL_BATCH 指定独立的新版目录')
    r=compare(old,batch,cases)
    print(batch.name,len(cases)*3,dict(r['paired_itinerary']))


if __name__=='__main__':
    main()
