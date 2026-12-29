"""真实模型基线。隔离每个任务的服务和归档，不改应用，不把评测期望发给模型。"""
import argparse
import asyncio
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import sys
import time
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.baseline.workspace import batch_path, freeze
from scripts.baseline.pressure import Admission

OUT = batch_path()
DATA = Path(__file__).with_name('cases.json')


def configure(recovery: int):
    """先切到空工作目录，再加载应用。只从本地配置选取网关密钥，不注入个人账号和地图密钥。"""
    OUT.mkdir(exist_ok=True, parents=True)
    # 有独立源码副本时整批使用同一份后端，避免其他开发中的修改进入延迟加载模块。
    # 第二次补测专用于区分“20 秒截止”与“无响应”。只改临时副本，不修改基线或仓库的超时。
    backend = OUT / 'frozen'
    if recovery >= 2 and OUT.name == 'agent-baseline':
        import shutil
        diagnostic = OUT / 'long-wait'
        if not diagnostic.exists():
            shutil.copytree(backend, diagnostic)
            target = diagnostic / 'travel_agent/budget_intent.py'
            source = target.read_text()
            assert source.count('wait_for(read(context), timeout=20)') == 1
            target.write_text(source.replace('wait_for(read(context), timeout=20)', 'wait_for(read(context), timeout=100)'))
        backend = diagnostic
    if (backend / 'travel_agent/agent.py').is_file():
        sys.path.insert(0, str(backend))
    os.chdir(OUT)
    env = dotenv_values(ROOT / '.env.local', interpolate=False)
    key = os.getenv('AIROUTER_API_KEY') or env.get('AIROUTER_API_KEY')
    if not key:
        raise RuntimeError('未配置 Airouter')
    # 保留运行 Python 所需的路径。禁止子进程读取个人浏览器配置。
    base = os.getenv('AIROUTER_BASE_URL') or env.get('AIROUTER_BASE_URL') or 'https://airouter.bytedance.net/v1'
    if base.rstrip('/') != 'https://airouter.bytedance.net/v1':
        raise RuntimeError('网关地址与预期不同')
    os.environ.clear()
    os.environ.update(PATH='/usr/bin:/bin:/usr/sbin:/sbin', HOME=str(OUT), TRAVEL_AGENT_PROVIDER='airouter',
                      AIROUTER_API_KEY=key, AIROUTER_BASE_URL=base, TRAVEL_AGENT_FALLBACK_API_KEY='')
    from travel_agent.llm import LLMConfig
    cfg = LLMConfig.from_env()
    if cfg.provider != 'airouter' or cfg.base_url != base or LLMConfig.fallback_from_env() is not None:
        raise RuntimeError('网关隔离检查失败')
    logging.disable(logging.CRITICAL)
    print(cfg.provider, cfg.base_url, cfg.model, 'fallback=None', Path.cwd(), flush=True)
    return cfg


def watch(primary, records):
    """只记录 SDK 返回的统计量，不存请求头、原始模型输出或隐藏推理。保留应用自己的重试。"""
    endpoint = primary.client.chat.completions
    original = endpoint.create

    async def counted(**kwargs):
        start = time.monotonic()
        # 不保存提示词和模型私有内容。根据本地请求协议区分意图、规划与新增商户复核的开销。
        # 首版冻结代码没有商户复核模块，仍能读取并补测早期任务。
        policy = sys.modules.get('travel_agent.recommendation_policy')
        fmt = kwargs.get('response_format', {}).get('type')
        review = bool(policy and kwargs['messages'][0]['content'] == policy.INSTRUCTION)
        # 记录实际调用的起点，跨轮任务不能用会话开始时间代替后续调用时间。
        record = {'format': fmt, 'phase': 'review' if review else 'plan' if fmt == 'json_schema' else 'intent',
                  'started': datetime.now(timezone.utc).isoformat()}
        # 旧批次缺少时限观测时留空，不能把每次审核误算成重新获得 120 秒。
        timings = sys.modules.get("travel_agent.run_metrics")
        if timings:
            record["step_remaining"] = timings.remaining()
            metrics = timings.current.get()
            if metrics:
                record["task_remaining"] = round(max(0, 240 - (start - metrics.start)), 3)
        records.append(record)
        try:
            response = await original(**kwargs)
            usage = response.usage
            record.update(received=True, model=response.model, finish=response.choices[0].finish_reason,
                          tokens=usage.total_tokens if usage else None,
                          input=usage.prompt_tokens if usage else None,
                          output=usage.completion_tokens if usage else None)
            return response
        except BaseException as exc:
            # 协议不兼容对同一批次的所有题都生效。只留固定分类，不把上游响应正文写入评测。
            if getattr(exc, "status_code", None) == 400 and "invalid schema" in str(exc).lower():
                record["schema_rejected"] = True
            record.update(error=type(exc).__name__, status=getattr(exc, 'status_code', None),
                          cause=type(exc.__cause__).__name__)
            raise
        finally:
            record['seconds'] = round(time.monotonic() - start, 3)
    endpoint.create = counted


def capture(session):
    """提取对话可见信息与服务端结构化结果，分开保留过程草案和最终回答。"""
    messages = [m for m in session.messages if m.role == 'assistant']
    latest = session.snapshots[-1] if session.snapshots else None
    card = session.pending_decision
    return dict(stage=session.stage, session=session.id,
                answers=[m.content for m in messages],
                # 保留供应商原始查询条件和返回价格，供后续逐项对账。
                quotes=[m.results.model_dump(mode='json') for m in messages if m.results],
                checks=[[c.key for c in m.checks] for m in messages],
                card=card.title if card else None,
                trip=session.trip_request.model_dump(mode='json') if session.trip_request else None,
                days=[d.model_dump(mode='json') for d in latest.itinerary] if latest else [],
                events=[e.event for e in session.events if 'thinking' not in e.event],
                result=bool(session.result))


async def run_case(case, run, cfg, batch=OUT, *, concurrency=1, queue_seconds=0):
    """每个编号和重复序号唯一。落盘后再次执行会跳过，意外中断保留目录供排查。"""
    from travel_agent.agent import AgentService
    from travel_agent.plan_store import JsonPlanStore
    from travel_agent.llm import OpenAIChatClient, FallbackModelClient
    from travel_agent.research import AgentReachResearchProvider
    from travel_agent.weather import weather_tool
    folder = batch / f"{case['id']}-{run}"
    path = folder / 'result.json'
    if path.exists():
        saved = json.loads(path.read_text())
        if saved['case'] != case:
            raise ValueError('已有记录与本次需求不符，请使用新目录')
        return saved
    folder.mkdir()
    store = JsonPlanStore(folder / 'plans.json')
    primary = OpenAIChatClient(cfg)
    client = FallbackModelClient(primary=primary)
    assert not client.has_fallback and store.path.parent == folder
    svc = AgentService(model_client=client, plan_store=store,
                       research_provider=AgentReachResearchProvider(allow_direct=True))
    svc.context_builder.weather_provider = weather_tool
    row = dict(id=case['id'], run=run, case=case, provider=cfg.provider, model=cfg.model,
               backend=str(Path(sys.modules['travel_agent.agent'].__file__).parent),
               started=datetime.now(timezone.utc).isoformat(), concurrency=concurrency, calls=[], turns=[])
    watch(primary, row['calls'])
    from dataclasses import asdict
    # 仅在支持观测的新后端启用，沿用历史补测入口时不向旧源码注入模块。
    timings = sys.modules.get("travel_agent.run_metrics")
    measurements = timings.Measurements() if timings else None
    token = timings.current.set(measurements) if timings else None
    row["queue_seconds"] = round(queue_seconds, 3)
    start = time.monotonic()
    session = None
    try:
        async with asyncio.timeout(240):
            for message in case['messages']:
                if session is None:
                    session = await svc.create_session(message)
                else:
                    card = session.pending_decision
                    session = await svc.add_message(session.id, message=message, decision_id=card.id if card else None)
                await svc.wait_for_idle()
                session = svc.get_session(session.id)
                row['turns'].append(capture(session))
                if session.stage == 'error' or session.messages[-1].role != 'assistant':
                    break
            saved = store.get(session.id).session
            row['archived'] = saved.id == session.id and saved.messages == session.messages
    except Exception as exc:
        row['error'] = type(exc).__name__
        # 若达到单次评测的总时限，回读已经真实写入的状态。不能把上轮回复当作改排成功。
        if session:
            saved = store.get(session.id).session
            if sum(m.role == 'user' for m in saved.messages) > len(row['turns']):
                row['turns'].append(capture(saved))
            row['archived'] = saved.id == session.id
    finally:
        row['seconds'] = round(time.monotonic() - start, 3)
        if session is not None and svc.tasks:
            for task in list(svc.tasks.get(session.id, ())):
                task.cancel()
            await svc.wait_for_idle()
        if measurements:
            row["measurements"] = asdict(measurements)
            row["measurements"].pop("start")
            timings.current.reset(token)
        await primary.client.close()
        temp = path.with_suffix('.partial')
        temp.write_text(json.dumps(row, ensure_ascii=False, indent=2))
        temp.replace(path)
        last = (row['turns'] or [{}])[-1]
        print(folder.name, row['seconds'], row.get('error'), last.get('stage'), len(last.get('days', [])),
              [c.get('status') or c.get('error') or c.get('tokens') for c in row['calls']], flush=True)
    return row


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--workers', type=int, default=1)
    parser.add_argument('--limit', type=int, default=1)
    parser.add_argument('--recover', type=int, default=0, help='仅补测此前未收到任何模型响应的请求，另存目录')
    parser.add_argument('--ids', nargs='+', help='定向复验已知需求，需另用新批次，不能覆盖原始对照')
    parser.add_argument('--extension', action='store_true', help='只跑独立扩展题，禁止混入每日百题')
    args = parser.parse_args()
    if args.workers < 1 or args.limit < 1:
        parser.error("并发数与任务数必须为正")
    if args.extension != OUT.name.startswith("agent-extra-"):
        parser.error("扩展集必须使用 --extension 和 agent-extra- 开头的独立目录")
    data = DATA.with_name('extension.json') if args.extension else DATA
    if OUT.name != 'agent-baseline':
        freeze(OUT, data, workers=args.workers)
    cfg = configure(args.recover)
    frozen_data = OUT / "frozen" / "cases.json"
    cases = json.loads((frozen_data if frozen_data.is_file() else data).read_text())
    if args.ids:
        chosen = set(args.ids)
        cases = [case for case in cases if case['id'] in chosen]
        if len(cases) != len(chosen):
            raise ValueError('存在未知需求编号')
    batch = OUT / f'recover-{args.recover}' if args.recover else OUT
    batch.mkdir(exist_ok=True)
    gate = Admission(args.workers)
    async def one(case, run):
        queued = time.monotonic()
        async with gate.slot() as limit:
            if limit is None:
                return
            waited = time.monotonic() - queued
            key = f"{case['id']}-{run}"
            if args.recover:
                # 原批次有任意有效返回就不补，不能用补测迭代筛选出更漂亮的答案。
                for previous in [OUT, *(OUT / f'recover-{i}' for i in range(1,args.recover))]:
                    prior = json.loads((previous/key/'result.json').read_text())
                    if any(call.get('received') for call in prior['calls']):
                        return
            if (batch / key).exists() and not (batch / key / 'result.json').exists():
                print(case['id'], run, '已有运行目录，保留现场', flush=True)
                return
            # 续跑跳过的旧结果不参与当前窗口的延迟估计。
            existing = (batch / key / 'result.json').exists()
            row = await run_case(case, run, cfg, batch, concurrency=limit, queue_seconds=waited)
            if not existing:
                gate.observe(row['calls'])
    jobs = [(case, run) for run in range(1, 4) for case in cases]
    await asyncio.gather(*(one(*job) for job in jobs[:args.limit]))
    if gate.stopped:
        reason = "网关拒绝输出结构" if gate.schema_rejected else "连续三个任务未能连接或通过鉴权"
        raise SystemExit(f"{reason}，已停止新增请求。保留在途结果，恢复后只续跑未启动项。")


if __name__ == '__main__':
    asyncio.run(main())
