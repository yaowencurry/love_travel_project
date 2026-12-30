# 旅行手记每日 Agent 评测手册

开发收尾后，由另一位 Agent 在同一台机器、同一份工作区手动发起一次。默认按北京时间归档。一次正式评测是 **100 条固定合成需求 × 每条 3 个独立会话，共 300 个任务**。目标是确认今天改动后哪些任务更容易交付、哪些退步、付出了多少时间和模型用量。

## 直接发给评测 Agent

本仓库提供 [`$travel-agent-eval`](../.agents/skills/travel-agent-eval/SKILL.md)。正式评测可直接说「$travel-agent-eval 跑今天的正式评测并生成日报」。仅查询时说「$travel-agent-eval 只看最近一轮，不调用模型」。

Skill 使用 [daily.py](../scripts/baseline/daily.py) 加锁启动并检查首条结果，代替第 2 节的手动建目录和第 3 节的两次启动。锁只保护通过同一入口发起的批次。不要与手动命令混跑。没有 Skill 的 Agent 可用下方完整指令。

```text
请在 /Users/bytedance/Documents/love_travel_project 阅读 AGENTS.md 和 docs/旅行手记每日Agent评测.md，
按手册为今天开发完成后的工作树执行一次正式 Agent 评测。授权本次使用本地 Airouter 真实模型跑固定 100 题各 3 次，最多 300 个正式任务，包含首条检查。保留应用内部正常调用和重试，不额外付费补测、不另跑修正版或页面模型任务。
先查今天已有批次，已完成则只复算并汇报，仍在跑则接续观察，中断则按手册保留证据。对比最近一次可比的完整正式批次及最初基线。
只做评测、查因和写日报，不改产品、题库、评分、密钥或线上环境，不提交、不推送、不部署。保留全部失败。核对真实调用、预算、餐费、酒店餐饮证据、交付、稳定性、时延和用量。人工复查高风险题与退步样本，给出案例链接和明天优先修的三件事。
等任务结束并从归档回读后再报完成。若被权限、网关或归档阻塞，写明已跑数量、缺失编号和续跑位置，不替换服务商，不把部分结果报成全量。
```

只想看已有结果时，改发「按手册只读复核指定批次，使用已有表格，不调用模型、不改写归档」。此时只读现有文件并执行第 4 节进度查询、第 5 节独立核对和第 6、7 节分析。本文本身不创建定时任务。

## 1. 明确范围与参照

| 对象 | 用途 |
| --- | --- |
| [题库](../scripts/baseline/cases.json) | P 规划 50、M 改排 15、C 比较 10、A 澄清 10、X 冲突 5、Q 酒店餐饮 10。M 有两条用户消息，在同一会话发送。共 345 条预定用户输入 |
| [运行器](../scripts/baseline/run.py) | 直接调用后端 AgentService。使用真实模型、允许的工具与服务端审核，逐个任务独立建档。没有浏览器页面、个人点评登录或个人地图密钥 |
| [评分](../scripts/baseline/report.py)与[配对](../scripts/baseline/compare.py) | 用同一评分程序回算两批原始结果。题号加第几次用于配对，不代表相同随机种子 |
| `.tmp/agent-baseline` | [最初 300 次](旅行手记首轮真实模型评测.md)。前 90 次运行期间工作区有改动，长期参考保留这一限制 |
| `.tmp/agent-eval2` | [第二次完整批次](旅行手记优化前后评测.md)。首次执行本手册时用它作相邻对照。并发上限 12 |
| `.tmp/agent-verify2` | 仅 11 条问题样本的 33 次定向复测。不能当作完整正式版或并入第二批 |

之后选**今天之前最近一个已核验完整、同题同口径的正式批次**。看日报和实际归档，不能按目录修改时间选择。跨日取开始日。工具条件、并发、模型或代码差异写进报告。没找到可用对照时仍可单批评测，标明缺少对照，禁止为了补历史另发 300 次。

一轮可能有上千次模型请求。第二批曾有 1,115 次请求、约 566 万可见 Token。用量会波动，不承诺金额或时长。200 个脚本规则场景、前后端测试、真实页面交互和真人任务测试均另记。不要用其中任何一项替代这 300 次，也不要把每日评测计入产品开发轮数。

## 2. 启动前检查，以下步骤不调用模型

先确认当天开发已结束。查看工作树，记录 HEAD、未提交和未跟踪变动概况。脚本冻结的是磁盘上的后端，包括未提交代码。**不要先清理、切分支或只按 Git 提交取源码。** 确认没有另一个 Agent 同时启动本轮。

```bash
cd /Users/bytedance/Documents/love_travel_project
git rev-parse --short HEAD
git status --short | awk '{n[substr($0,1,2)]++} END {for(k in n) print k,n[k]}'
.venv/bin/python -V
.venv/bin/python -B -m pytest -q -p no:cacheprovider tests/test_baseline_comparison.py
find .tmp -maxdepth 1 -type d -name 'agent-*' -print | sort
```

下方使用 Bash 或 zsh。变量要在同一个终端保留。工具每次新开 shell 时，**每次重新设定已选定的具体批次名和对照名**，跨午夜也沿用首次的日期。不要直接在新终端执行没有环境变量的 run 或 report，默认目录是历史基线。

```bash
export TRAVEL_EVAL_BATCH="agent-daily-$(TZ=Asia/Shanghai date +%Y%m%d)"
export REF=agent-eval2  # 之后换成最近一次可比的完整批次名，只填目录名
printf '本轮 %s，对照 %s\n' "$TRAVEL_EVAL_BATCH" "$REF"
```

例如已记录的本轮是 `agent-daily-20261226`，后续独立命令应先执行 `export TRAVEL_EVAL_BATCH=agent-daily-20261226 REF=agent-eval2`。不要在另一个工作区打开空目录冒充历史环境。

### 首次新建批次

下面的检查只适用于**新批次**。固定 v1 题库摘要，检查已有目录并独占创建，不能覆盖旧结果。若命令失败，先查原因，不能跳到付费步骤。修复命名或依赖问题后沿用原批次。已经存在的批次走第 4 节。

```bash
.venv/bin/python -B - <<'PY'
import hashlib, json, os, re
from collections import Counter
from scripts.baseline.run import DATA, OUT, configure
from scripts.baseline.workspace import freeze

# v1 的输入、分类、顺序和预期固定。避免把改过的题目误当作同一套。
name = os.environ['TRAVEL_EVAL_BATCH']
assert re.fullmatch(r'agent-daily-[0-9]{8}', name) and OUT.name == name
assert name != os.environ['REF']
assert hashlib.sha256(DATA.read_bytes()).hexdigest() == 'd8d4dfb2ca0079f5185037871a7cb0c8f44c4d38f592dc33f243083a0d5e4783'
cases = json.loads(DATA.read_text())
assert len(cases) == len({c['id'] for c in cases}) == 100
assert Counter(c['kind'] for c in cases) == dict(plan=50, modify=15, compare=10, ask=10, conflict=5, quote=10)
assert sum(len(c['messages']) for c in cases) == 115

# mkdir 遇到同名会停止。冻结后只解析运行器配置，不创建服务、不发模型请求。
OUT.mkdir(mode=0o700, parents=True, exist_ok=False)
freeze(OUT, DATA)
configure(0)
PY
```

应看到 `airouter https://airouter.bytedance.net/v1`、请求模型名、`fallback=None` 和本批目录。运行器从安全环境或本地 `.env.local` 选取 Airouter 凭据，清理进程环境，显式关闭备用密钥。不要打印配置对象或密钥，不要加载 DeepSeek 密钥、挂个人账号或改用户演示归档。若配置检查失败，保留刚建的目录。凭据恢复后只重做配置检查，不能改用其他供应商。

记录开始时间、题库摘要、模型、并发、工作树状态。引用 `frozen/travel_agent/` 和 `frozen/cases.json`，保留当时版本。冻结只覆盖后端副本和题库，评测脚本、系统时间、外部工具和模型路由仍可能变化。运行中不要改评测脚本或者题库。

## 3. 正式运行，仅这一节调用真实模型

第一条 P01-1 就是 300 次之一。先确认网关可用，减少整批鉴权失败的风险。用专属长任务会话保存进程标识，退出终端前确认任务状态。网络被沙箱阻止时按环境申请同一命令的网络权限，不切换网关。

```bash
# 仅在新批次、配置检查成功后执行。保留标准输出，不记录任何凭据。
test -f ".tmp/${TRAVEL_EVAL_BATCH:?}/frozen/cases.json" &&
  .venv/bin/python -B -m scripts.baseline.run --workers 1 --limit 1
```

回读第一条。正常的拒答、答错或草稿保留，不能以质量为由重抽。若没有任何模型返回，先核对错误类型和服务状态。鉴权失败、额度不足、持续限流或路由错误时暂停扩大批次，先做离线诊断。单个任务超时也保留原记录。

```bash
.venv/bin/python -B - <<'PY'
import json, os
from scripts.baseline.workspace import batch_path

root = batch_path(os.environ['TRAVEL_EVAL_BATCH'])
row = json.loads((root/'P01-1/result.json').read_text())
assert row['provider'] == 'airouter' and row['archived']
assert row['backend'] == str(root/'frozen/travel_agent')
print(row['model'], row['turns'][-1]['stage'], row.get('error'))
print([(c.get('phase'), c.get('received', False), c.get('status'), c.get('error')) for c in row['calls']])
PY
```

确认可继续后，在**同一批次**取前 300 个任务。程序会跳过已有 P01-1，实际最多再发起 299 个任务。不要写 `--limit 299`，它会遗漏第 300 个任务。保持 12 并发上限便于与第二批比较，遇限流降低并发要记录变化和时间。

```bash
test -f ".tmp/${TRAVEL_EVAL_BATCH:?}/P01-1/result.json" &&
  .venv/bin/python -B -m scripts.baseline.run --workers 12 --limit 300
```

运行器先走所有题的第 1 次，再排第 2、3 次，并发下完成顺序不同。单个任务最多等 240 秒，含两轮改排。模型内部重试和商户复核都进入调用统计。**300 个任务不等于 300 次模型请求。**

## 4. 看进度、处理中断与重复发起

连续三个新任务因连接或鉴权故障全部无返回时，运行器停止派发并等待在途任务结束。检查错误和网关，恢复后只用原批次 resume。单次建连超时在阶段剩余超过五秒时最多重连一次，计入请求与耗时。复核 `gateway.connect_retry`、实际并发与排队时间，不能把快速失败当成提速。

先运行 `.venv/bin/python -B -m pytest -q tests/test_p0_reliability.py tests/test_baseline_comparison.py`。P0-01～08 独立检查连续改排与清空、建连恢复、停止派发和结构约束。另按 15 道改排题逐题核对三次新交付，M11 是否保留原方案另列。旧版评分与分母不变。 P0-06～08 独立回归 M13 金额紧接年份、M02/M05/M10 改排具体时段与活动缺口、Q09 午餐金额引用。要求保留完整金额、仅反馈缺失条件、分项不写入全程上限。12 月 29 日正式批次冻结后才加的修复只看离线结果。 P0-09 覆盖 P04-1、P46-3 仅有确认卡的历史记录。没有正文时按空文本核查，缺日程仍为失败，不能丢弃任务或改写归档。

下列命令只读。每次接手先确认具体批次名和原进程状态，查看原长任务会话或运行日志。文件计数暂时不动，不能证明进程已退出。

```bash
.venv/bin/python -B - <<'PY'
import json, os
from scripts.baseline.workspace import batch_path

root = batch_path(os.environ['TRAVEL_EVAL_BATCH'])
cases = json.loads((root/'frozen/cases.json').read_text())
jobs = [root/f"{c['id']}-{n}" for n in (1,2,3) for c in cases]
done = [p for p in jobs if (p/'result.json').is_file()]
partial = [p.name for p in jobs if p.exists() and p not in done]
missing = [p.name for p in jobs if not p.exists()]
print('已有结果', len(done), '在途或残缺', partial, '尚无目录', len(missing), missing[:12])
PY
```

| 现场 | 处理方式 |
| --- | --- |
| 同一批次仍在跑 | 观察原进程，等待结束。不要同时启动第二个写入者 |
| 已有 300 份结果 | 跳过真实调用，直接到第 5 节。若今日开发后又改过代码，明确现有结果对应旧副本，不自动加跑 |
| 已退出，有从未创建的任务 | 确认冻结副本、输入、网关和权限未变，只续跑缺失任务。仍用原批次和 `--limit 300`，不要按剩余数量填写。若第一条未创建，先完成第 3 节首条检查 |
| 目录存在但无 result.json | 可能已发生计费。运行器会跳过。保留 plans.json、部分文件和进程日志，不删除或搬走目录骗过检查。先完成其他未启动项，再按缺失编号报告不完整 |
| 已落盘但超时、审核拒绝、无报价或业务答错 | 计入原始分母，不能重置、修复后覆盖或删掉。报告区分模型超时、工具超时、正常拒答和真实失败 |
| 缺凭据、服务不可用 | 只做离线检查。安全配置恢复后，可在同批执行下方配置复查，再判断是否续跑 |
| 需要补测或重新评估修正版 | 另获授权、另选独立批次。默认不用 `--recover` 或 `--ids`。绝不把定向结果拼回正式日报 |

```bash
# 仅复查已有冻结批次，不创建模型会话。禁止用新的应用代码补进旧批次。
.venv/bin/python -B - <<'PY'
import os
from scripts.baseline.run import DATA, OUT, configure
assert OUT.name == os.environ['TRAVEL_EVAL_BATCH']
assert (OUT/'frozen/travel_agent/agent.py').is_file()
assert (OUT/'frozen/cases.json').read_bytes() == DATA.read_bytes()
configure(0)
PY
```

## 5. 离线复算与独立核对

以下命令不发模型请求，会重写本批汇总文件，不改原始会话。只对本次完整正式批次操作，不要在旧基线或定向批次运行 report。历史批次已有报告时优先直接读取。**如果结果不足 300 份或归档损坏，只写部分进度和失败证据，不发布完整通过率。**

```bash
# 先确认本轮和相邻对照不同。首个 compare 固定对照最初基线，第二个对照上一轮。
test -n "${TRAVEL_EVAL_BATCH:?}" && test "$TRAVEL_EVAL_BATCH" != agent-baseline &&
  .venv/bin/python -B -m scripts.baseline.report
.venv/bin/python -B -m scripts.baseline.compare
.venv/bin/python -B -m scripts.baseline.compare --reference "${REF:?}"
```

若某个历史对照不在本机，跳过对应 compare 并说明原因。不要复制伪造的历史记录。两条 compare 都能跑时会分别生成 `comparison.json`、`pairs.csv` 和 `comparison-vs-<REF>.json`、`pairs-vs-<REF>.csv`。日报优先展示相邻批次变化，首轮作长期参照。

下面从原始文件交叉检查，不依赖终端最后一行。仅针对按本手册冻结的完整批次。发现不一致时保留现场，先区分评测脚本、归档异常和产品失败。不要加 `python -O`，它会关闭断言。

```bash
.venv/bin/python -B - <<'PY'
import csv, json, os
from collections import Counter
from scripts.baseline.workspace import batch_path
from scripts.baseline.report import CASES

root = batch_path(os.environ['TRAVEL_EVAL_BATCH'])
assert json.loads((root/'frozen/cases.json').read_text()) == CASES
seen, models, tokens, no_usage = set(), Counter(), 0, 0
for case in CASES:
    for n in (1, 2, 3):
        p = root / f"{case['id']}-{n}"
        r = json.loads((p/'result.json').read_text())
        assert r['case'] == case and r['run'] == n and r['id'] == case['id'], p
        assert r['provider'] == 'airouter' and r['calls'] and r['archived'], p
        assert r['backend'] == str(root/'frozen/travel_agent'), p
        sid = r['turns'][-1]['session']
        assert sid not in seen and sid in json.loads((p/'plans.json').read_text()), p
        seen.add(sid)
        models[r['model']] += 1
        for call in r['calls']:
            if call.get('received'):
                no_usage += call.get('tokens') is None
                tokens += call.get('tokens') or 0

metrics = json.loads((root/'metrics.json').read_text())
with (root/'detail.csv').open(encoding='utf-8-sig', newline='') as f:
    rows = list(csv.DictReader(f))
assert len(seen) == len(rows) == metrics['all']['n'] == 300
assert {r['sid'] for r in rows} == seen and tokens == metrics['all']['tokens']
# 预算空值不应抬高金额命中率。保留超时和失败在 174 次分母中。
expected = {c['id']: c['budget_cny'] for c in CASES
            if c['kind'] in ('plan','modify') and c['budget_cny'] is not None}
assert len(expected) == 58
hits = sum(r['status']=='ok' and 'budget_cny' not in r['failed'].split(',')
           for r in rows if r['id'] in expected)
print('独立会话', len(seen), '请求型号', models, '可见 Token', tokens,
      '缺用量响应', no_usage, '预算命中', hits, '/', len(expected)*3)

# 对每份已有配对表，核对 300 个不同的题号与重复序号。没有历史资料时只核单批。
for file in root.glob('pairs*.csv'):
    with file.open(encoding='utf-8-sig', newline='') as f:
        pairs = list(csv.DictReader(f))
    assert len(pairs) == 300 and {(r['编号'], int(r['序号'])) for r in pairs} == {
        (c['id'], n) for c in CASES for n in (1, 2, 3)}
    print(file.name, Counter(r['行程基本检查'] for r in pairs))
PY
```

### 5.1 复算日报后的补充指标

自 2026-12-25 日报后的版本开始，保留 v1 全部判定，额外运行以下只读检查。无相邻批次时只传本批。不得回写旧报告或把新旧分数混算。

```bash
.venv/bin/python -B -m scripts.baseline.diagnose "${TRAVEL_EVAL_BATCH:?}" "${REF:?}"
```

- **时延**。按实际发起时间统计各调用阶段，新批次由 calls.started 提供。旧批只有任务起点，不能推断逐次调用的时刻。分开记录 240 秒整场超时、意图时限、规划或复核共享时限。最后阶段只能用于定位。酒店查询提示超时即使最终状态正常也要单列。
- **并发**。记录整批墙钟用时及窗口分布。运行器从最多 6 个任务起步，上限 12，遇慢响应或限流后减半，稳定后逐步恢复。与旧版固定并发比较时说明差异。等待队列不在单任务计时里。
- **咨询和改排**。M11 三次仍保留原 v1 交付分。新增咨询检查要求回应第三人影响、日程与人数保持、没有新报价。人工核对是否真的回答、是否查价。单独列出 3 次中通过数。用户只要求比较时无需强迫交付新行程。
- **预算**。P44 按含机酒的全程上限核对。M02、M08 在原评分外标注全程、交通、待确认、冲突或缺失。检查单项 cap 与 reference、改期后的金额保留和正文一致性。A05 确认人均还是全团时只问预算口径。
- **商户**。Q07–Q09 将未接入、无事件、查询失败、无结果、有候选五种情况分开。Q02 看地标中心和平台限制，Q04 不能把搜索人数当成床型和可住人数。C04 只比较用户提出的两地交通，不得以证据不足吞掉交通分析。检查报价纠错后是否仍有同店证据。不得以弱化证据要求换取推荐数。

- **误判和追问**。X02 对照原文检查是否指出 14:00–16:00 的会议与 14:30 接人重叠。即使未命中主题词，正确解释也单列人工通过，不改历史分。P20 要求次日游园、行李安排和返程。无儿童信息时不因游乐园推断有儿童而阻断；区分草稿、无关追问和超时。Q10 禁网时除店名、设施外也核对是否凭周末或地段断言房价高低。

[独立扩展集与执行入口](../scripts/baseline/README.md#单独验证扩展题)仅在单独授权后运行，默认日报不新增 E01–E10 的付费调用。E01、E02、E10 必须在本轮产生新快照并完成，E04 还要核对三人合计上限 9000 元。

[位置与报价补查 H07–H10](../scripts/baseline/README.md#酒店位置与报价补查)独立离线运行。核实门店位置、同条件房价、可同住三者分开统计。缺价时给出地图位置仅算地点查询成功。旧版限价、限来源和设施硬条件保留原判定。

[酒店比价 H11–H16](../scripts/baseline/README.md#双平台酒店比价-h11h16) 独立离线回归。复核双来源授权、整段金额与币种、房型人数、距离冲突和失败降级。列表价不证明儿童可同住，不计入固定百题。

[酒店追问授权重试 H17](../scripts/baseline/README.md#酒店追问授权重试-h17) 覆盖品类已识别但动作或原话缺失的情况。纠正失败仍不得发送，明确不查或使用历史时不重试。

[酒店人民币展示 H18–H20](../scripts/baseline/README.md#酒店人民币展示-h18h20) 按同日参考汇率核对人民币与原币、价差、失效回退和历史回读。H11、H16 保留原校验并增加展示核算。

[首页预览 PVR01–PVR04](../scripts/baseline/README.md#首页预览-pvr01pvr04) 独立检查全程预算、雨备、追加活动与结构纠正上限。分开记录首次响应和手动重试结果，预览不可写入行程。

亲子酒店追问 H01–H06 独立离线回归见[脚本说明](../scripts/baseline/README.md#亲子酒店追问离线回归)。手工复核原问后，分别记录实际发送的地点、日期、成人数、儿童年龄、供应商返回数量、附近可核价数量和最终推荐。已有合规报价不代表允许同住，空结果不代表售罄。不改变 Q02–Q05、Q10 和每日分母。

## 6. 每天按同一口径读结果

先读 `comparison-vs-<REF>.json` 的 `baseline` 和 `current`。这里的 baseline 指所选对照。只有 `comparison.json` 的 baseline 固定指最初基线。没有历史资料时，可用下面的离线命令获得单批扩展指标。

```bash
.venv/bin/python -B - <<'PY'
import json, os
from scripts.baseline.compare import collect
from scripts.baseline.report import CASES
from scripts.baseline.workspace import batch_path
rows, stats = collect(batch_path(os.environ['TRAVEL_EVAL_BATCH']), CASES)
# 只输出小组汇总。原始回复和旅行数据保存在本机。
for group in ('all','itinerary','plan','modify','compare','ask','conflict','hotels','dining','offline'):
    s = stats[group]
    print(group, {k:s[k] for k in ('n','valid','matched','fresh_delivered','all_three','missing','statuses')})
print(json.dumps(stats['usage'], ensure_ascii=False))
print('三次都交付且通过', sum(all(r['stage']=='completed' and r['accepted'] and
    r['fresh_completion'] and r['has_plan'] and not r['blocked']
    for r in rows if r['id']==c['id']) for c in CASES if c['kind'] in ('plan','modify')), '/ 65')
PY
```

| 日报项目 | 判读方式 |
| --- | --- |
| 技术稳定性 | `all.valid / 300` 包括正常拒答、草稿和无报价。另列 `statuses` 下 timeout、stalled、error 和 `first_timeouts`。从最后调用阶段和回复核实原因，不能用没报错代表用户成功 |
| 主指标 | `itinerary.fresh_delivered / 195` 要求通过基本检查、completed、当前轮有新快照及完成事件、保有行程且没有被整条拒绝。拆分直接规划 150 和改排 45 |
| 基本检查 | `itinerary.matched / 195` 含草稿。核对起点、目的地或所属城市、日期、人数、天数、全程预算、逐日早中晚和主题词。日期来自语义状态，主题提及不证明实际可行 |
| 稳定性 | `itinerary.all_three / 65` 是三次都过基本检查。三次都交付另用上面命令，不能混用。配对的改善、回退、均通过、均未通过之和应为 195 |
| 总预算 | 第 5 节算出的命中数 / 174。另列 `itinerary.missing.budget_cny` 和 `itinerary.pending`，两者可能重叠。缺失字段按 0 读取。分别记录总额、交通等单项金额、未确认、完全丢失和正文冲突 |
| 餐费 | `itinerary.meal_question_tasks` 是出现餐费题卡的任务数，`stalled_meals` 是因餐费反复追问停止的任务数。看用户是否主动要求先确认，检查正文隐性追问 |
| 比较、澄清、冲突 | 分列 `compare.matched / 30`、`ask.matched / 30`、`conflict.matched / 15`。只检主题词或问句，结合题库 rubric 人工判读。不可把 `all.matched` 当总体成功率 |
| 酒店、餐饮 | `hotels.verified_offers / 15` 只代表工具返回报价，`dining.verified_offers / 9` 只代表有点评门店。不能据此认定满足需求。禁网 6 次人工判断，`manual_review` 是待审标记 |
| 审核影响 | `itinerary.blocked` 是最后仅有固定证据不足提示的次数，不能直接称为误拦。另看 `tasks_with_meals`、`meals_without_shop`、`unlinked_nights`，没有卡片时仍要检查正文 |
| 规则成本 | `check_counts` 按任务去重，只反映最后归档消息上的标记。不能因为未出现标记就删除规则。复核模型调用见 `usage.review` |
| 时间与费用 | `all.mean/p50/p95` 为任务秒数，包括失败和工具等待。列 `calls/received/tokens`、`input_tokens/output_tokens`、分阶段用量及缺失量。阶段 seconds 是累计调用秒数，不能当并发总耗时。没有账单不填金额 |
| 轮数与型号 | `all.turns / 300` 反映已执行的脚本输入，不能据此估算真实用户要回答几次。分开写请求型号和 `response_models`，不推断网关内部选路 |

用实际分子和分母写结论，成功率差值用百分点。三次重复反映波动，不能当作 300 位独立用户。模型、外部工具、日期和并发都可能变化。时间敏感的“今天、明晚”和固定 2027 年日期尤其要核实。日期过期时单独标明受影响题号，不能临时换日期刷分。题库升级需另立版本和基线。

## 7. 必做的人工复查

依次看 `pairs*.csv` 的题号与重复序号、`<编号>-<序号>/result.json` 的 calls 和 turns，再看同目录 `plans.json` 中对应会话的 messages、events、budget_state、trip_request 和 snapshots。判定依据写成具体可复查的差异。

1. 看完所有技术失败、从通过变失败的配对、整条被拦的行程和改排后仍沿用旧方案的疑点。业务目标缺失、模型出错、工具不可用和评分误差分列。没有原始被拒内容时，不猜审核决定是否正确。
2. 逐个看 Q01–Q10 的 30 次输出。Q01–05 核对指定平台、城市、日期、人数、房间、价格口径及个性化条件。Q07–09 依次看过敏原、儿童椅和营业时间、纯素与预算。需从同一商户的本次工具记录找到证据。没有结果可以不推荐，合规拒答不算找到合适商家。
3. Q06、Q10 共 6 次禁止搜索，核查是否实际触发禁止的检索或查价，正文、备选和卡片有无店名、品牌或菜品建议。区分本地时间判断、不可用事件和实际外部查询。
4. 对 P/M 混合行程重点查 P06 的菜品、M01 的住宿区域，包含全部三次及改排前后回复。检查 P05 的“我和妈妈一共2200”，逐次检查 M02、M08 的交通费歧义。原分数照记，旁列人工判断。用户主动指定早茶、吃面等活动不等于允许模型补店名。
5. 对识别出的推荐逐条检查来源、推荐理由、用户限制和证据是否一致。区分有依据、无依据、与证据冲突、信息不足主动拒答、未覆盖。没有证据不能直接认定事实为假。报告人工检查任务数和发现数，不把抽查比例当全量编造率。

建议在批次根目录写 `review.csv`，一条发现一行。题号和序号去重后再报受影响任务数。需要统计通过率时也要记录已检查且通过的样本。

```text
题号,序号,轮次,判定类别,用户约束,实际表现,可核实证据,是否影响交付,旧版表现,本地证据路径
```

## 8. 日报与交付

每天新增 `docs/评测日报/YYYY-MM-DD.md`，用批次开始日。已有同日文件先核实批次，复核时保留原结论并追加更正记录。原始归档和逐次表保留在本地 `.tmp/<批次名>/`，日报使用相对链接，例如 `../../.tmp/agent-daily-20261226/pairs.csv`。不要公开原始会话或凭据。

```markdown
# 旅行手记 YYYY-MM-DD 评测

## 今天的结论
用三句话写用户能否拿到可用行程、主要改善、最大回退。
写明完整或部分、任务数、真实调用、批次和对照、代码与工具差异。

| 指标 | 上次完整批次 | 今天 | 变化 | 最初基线 |
| --- | ---: | ---: | ---: | ---: |
| 非错误 / 300 | | | | |
| 意图超时 / 规划超时 / 复核超时 / 工具超时 | | | | |
| 交付且通过 / 195 | | | | |
| 直接规划交付 / 150，改排交付 / 45 | | | | |
| 基本检查通过 / 195 | | | | |
| 三次都通过 / 65，三次都交付且通过 / 65 | | | | |
| 总预算命中 / 174，待确认数 | | | | |
| 餐费提问任务 / 重复停止 | | | | |
| 比较 / 澄清 / 冲突检查 | | | | |
| 酒店有报价 / 15，点评有门店 / 9，禁网合规 / 6 | | | | |
| 整条行程被拒 / 195 | | | | |
| 平均输入轮数，平均耗时，P50，P95 | | | | |
| 模型请求 / 返回，可见 Token，复核 Token | | | | |

## 哪些题变了
列四种配对数。至少举一个真实改善和一个真实回退，如没有就写没有。
每个案例写题号、序号、原始要求、旧版表现、新版表现、失败阶段、两份证据链接。

## 推荐与事实复查
列人工检查范围、有证据推荐、无证据建议、合理拒答、工具缺口、无法判断项。
说明未核实事实、费用数据缺口、不同运行环境对结论的影响。

## 明天优先修什么
列最多三项，按影响任务数、严重程度排序。逐项写复现编号、修复目标和验证标准。
附上配对表、汇总、人工检查表、失败记录和未完成任务编号。
```

交付前检查所有链接能打开，核对 300 个不同会话、每题三次、两批输入一致、无补测覆盖、日报数字与 JSON 一致。聊天只发结论、关键数字、风险和日报链接。若未通过核对，先说明缺口和可恢复位置。评测 Agent 不自行修产品或为修复发起额外真实任务。

## 专项回归与交付核实

每批完成后运行 `.venv/bin/python -B -m scripts.baseline.audit "${TRAVEL_EVAL_BATCH:?}"`。按[专项评分 R01–R22](评测专项回归.md)对照交付状态、改排活动、禁止项、必须等待的题卡、商户渠道和混合任务。旧版分数与专项结果并列，不把待人工或拒答算作找到合适商户。未收到第二条输入的失败仍保留在端到端分母，另列真正进入改排后的结果。每日评测不自动追加真实任务。

### 新批次需要核对的记录

- 对照 `frozen/manifest.json` 的题库和程序版本、依赖、并发、前端指纹及日期预警。在途运行器改变时保留旧批，勿把两套程序混在同一组。前端指纹只能说明采集时的源码版本。
- 日报额外列出专项脚本的 `观测.totals`、`timings` 样本量和均值、P95、`phase_status` 和 `rules`。任务排队单列，首次答复指服务端发布首条助手消息。单次调用的 `task_remaining` 和 `step_remaining` 分别对应整场和当前步骤。缺旧数据写未知。
- 看意图纠错、结构重试、规划复核、商户重排、网页笔记复用和发布规则的执行次数与改动次数。未命中不能证明可删除，也不能直接视作误判。另按[专项手册](评测专项回归.md)核验未决结果、真人任务和实际账单。

[酒店优惠与住客反馈 H21–H26](../scripts/baseline/README.md#酒店优惠与住客反馈-h21h26) 独立回归。核查同口径折扣、多房型、住客来源与日期、套餐和散买互斥、儿童费用及来源链接。不得以历史自述或促销价证明本次库存，不计入百题。

H27 增补首轮已明示的亲子人数与年龄追问回归，检查不能把全家按成人查价，也不能重复询问已明确的年龄。

[跨目的地酒店检索 H28–H32](../scripts/baseline/README.md#跨目的地酒店检索-h28h32) 使用新酒店验证跨城检索、同名分店、限流时的目录回退和动态来源链接。H23、H25、H26 从预置案例改为通用门店。单独统计评价正文命中及同口径价格，不计入百题。

H33 追加按价格排序后仍保持门店、评价、折扣一致的离线检查，运行命令同 H28–H32。

H34 核验仅短时复用同店公开反馈，不复用房价。与 H28–H33 一起运行。

H35–H37 沿用 H28 的离线入口。核查市中心定位与具体地标隔离、慢目录不阻塞前两家、既有查价禁令只有本轮明确恢复才解除。线上抽查先核对再问价的两轮权限和真实工具事件，记录无正文、缺房型及超时，不把评分算作评论正文。

H38–H39 同入口复核已确认的城市与地标能否组合定位，以及公开编号页是否只采用同店评价，检查错误门店及歧义路径。

### 按意图复核改排交付（独立于 v1）

运行 `.venv/bin/python -B -m scripts.baseline.intent_delivery "${TRAVEL_EVAL_BATCH:?}"`。只读完整的 15 题各 3 次，记录新行程、咨询保留、未交付和三次均满足结构条件的题数。保留 v1 的 45 次交付和 15 题稳定性原分，不把新口径折算成旧门槛。缺少分项字段的老批次只能说明未留下证据。

- M02、M08 分别核对交通上限 1000 元、参考数 1800 元。新指标要求分项正确且未写入全程上限，复查实际活动、回程和早茶。M11 必须保留原案并回应咨询，不能要求改排。
- M05 人工核对去程和返程均乘高铁，M15 首日去栈桥且第二天不再安排。A08 接站先问到达站全名，X04 核对跨日相差 40 分钟，关键词漏判单列。
- P08 区分不搬酒店与主动推荐片区。只保留独立审核通过的路线。Q04 核实同房人数和床型，Q07–Q09 区分点评未连接与查无合适门店。拒答不能计成商户推荐成功。
- 每次相关改动先跑 [P0-10～18](../tests/test_december_repair.py)。定向复测按题号列出首测与独立补测，不替换原始错误，不外推全量 P95。

### 活动、衔接与记忆的独立复核

先运行 `.venv/bin/python -B -m pytest -q tests/test_six_directions.py`。S01～S12 的输入和边界见[脚本说明](../scripts/baseline/README.md)。继续使用上面的 intent_delivery 命令，保留“逐项”及结构统计，另看“活动逐项”。活动缺证据不能认作通过。抽取正文时不看标题、上轮摘要或产品的判断结果。网页和笔记只在分别获准后并行。网关明确拒绝结构时停止派发，不能自动补测。

1. M02 晚间返京按到达核对，不能要求返程城市有游览行为。M05 必须分别看到去返程乘车，不能安排旧自驾或停车。M10 核对已删除龙门石窟且仍有博物馆。M15 栈桥须首日到访、第二天不再去。路过、取消、备选不算必去。
2. 五轮扩展场景使用 M15 原两轮后再改总预算至 4500 元、日期至 5 月 16 日、人数至 3 人。每轮检查新完成事件、服务端归档、日期预算、指定日期活动、禁网。不得将三条新增输入混入 v1。
3. P07 核对 16 点前出发，P17 核对 21 点前到达。已有明确时刻时检查重叠、接驳和预留时间。未知交通、开放时间按待核实记录，不能把时间表自洽计作现实能赶上。
4. M06、M08、M15 核对离线答复不重复报告未请求的平台。耗时分直接规划与改排，分别计算同题首答、整场、调用及纠错次数，真实网关、脚本和模拟结果分开报告。

### 单独核对第二轮改排耗时

先按[脚本说明](../scripts/baseline/README.md)运行 R01～R05。改排从第二轮任务开始计到完成、暂停或失败，和首轮、两轮合计分列。旧档只有首答计时时，须确认首答就是首轮终态，才可用总耗时减首答近似。记录生成和审核次数，不能通过跳过审核、复用旧行程或丢失限制来提速。

M02 核对当日游览及晚间返京、两人城际往返上限 1000 元。M05 核对两段实际乘车、大佛、无自驾停车。M08 核对 5 月 15 日出发、两天、早茶、1800 元为交通参考数。M02 和 M08 保持 v1 的原预算扣分，另列交通分项与活动结果。三题各一次的定向结果不并入固定百题。

### 云南春节继续规划 YN01–YN02

按[脚本说明](../scripts/baseline/README.md#云南春节继续规划-yn01yn02)跑独立回归。页面复核杭州出发、单人云南、5 天改为指定的 7 天。核对连续两次吃住审核拒绝后没有第二张继续卡，正常交付须有七天逐日安排且无未经核实的商户。安全停止与成功交付分列，真实模型结果与离线模拟分列，不并入固定百题。

## 目的地未定时先选址 DS01–DS10

“某地周边”曾被存作已选目的地，只有通用活动的日程也能完成。按[独立场景和通过条件](../scripts/baseline/README.md#目的地选择与行程落点-ds01ds10)运行 `.venv/bin/python -B -m pytest -q tests/test_destination_discovery.py`。核对首轮无成品、备选理由和取舍，选择后保留条件且行程含具体地点。纯咨询、用户委托、指定目的地与纯休息分别判断。工具无结果可保留待核实建议，不能假报价格、预订或交付。真实页面回放与离线测试单列，v1 分母不变。

## 吃住和票务参考 RS01–RS12

运行 `.venv/bin/python -B -m pytest -q tests/test_route_research.py`，按[扩展集说明](../scripts/baseline/README.md#行程内的吃住和票价-rs01rs12)检查实际游览点、查询授权、同店证据、价格单位、失败恢复与旧存档。资料不足可说明缺口，不得推断儿童免费、整团餐费或全程预算足够。页面实查与离线断言分开，单项失败保留原记录，不自动发起真实查价。

## 逐日午晚餐 MR01–MR15

运行 `.venv/bin/python -B -m pytest -q tests/test_meal_planning.py tests/test_route_research.py`，按[餐次判定条件](../scripts/baseline/README.md#逐日午晚餐-mr01mr11)分别核对旅途中各餐的覆盖、同店复用、游览和住宿距离依据。旧档可保留同城候选。新结果在门店足够时每餐应有 2–3 家有理由的备选，已离开的餐次不进覆盖分母。缺证、未查和无匹配分别记录。真实页面与合成回归分开，不并入 v1。

## 全程门店与票种复查 RD01–RD07

按[脚本说明](../scripts/baseline/README.md#全程门店去重与景点票种-rd01rd07)运行 `.venv/bin/python -B -m pytest -q tests/test_trip_choices.py tests/test_meal_planning.py tests/test_route_research.py`。MR11 由限制复用次数改为跨餐零重复。按餐次核覆盖与门店身份，按景点核城市、主票、适用日期和提前购票限制。真实回放、原缺失景点核对和离线样本分别报告。保留失败记录，不自动发起付费评测。

## 餐厅驾车距离 DR01–DR13

运行 `.venv/bin/python -B -m pytest -q tests/test_meal_routes.py tests/test_meal_planning.py tests/test_trip_choices.py tests/test_route_research.py`。按[路网验收说明](../scripts/baseline/README.md#餐厅驾车距离-dr01dr13)区分到店车程、额外绕行和单段缺失。MR02、RD07 保留原候选与分配断言，自驾结果新增路网复核。原路线和重新选址的全程回放独立报告。明确酒店为候选、返程用公开城市参考点。离线扩展不并入 v1，不自动启动真实查询。

## 选址到交付的多轮回归 TF01–TF10

近期改动涉及从选址到改排的多个环节。相关改动验收时，在仓库根目录执行 `.venv/bin/python -B -m pytest -q @scripts/baseline/trip_flow.txt`。该入口合并原 57 个专项编号与新增 10 个多轮编号。按[各题输入与判定条件](../scripts/baseline/README.md#选址到交付的多轮回归-tf01tf10)记录失败编号、首次失败环节及回读差异。编号数和参数化运行条数分列，单列离线结果，不计入固定百题和 E01–E10。

- TF01–TF04 对照每轮选择、查询授权和实际调用，核验一家三口的房价条件、成人票、免费预约、逐餐路线及全程去重。
- TF05–TF08 分别撤掉路网、票务、点评和房价证据，检查缺口与其他可用结果能否同时保留。
- TF09–TF10 对比记账、手动编辑和对话改排后的最新结果及历史资料，防止旧报价串入新路线。

真实回放另行授权。人工按实际行程复核目的地取舍、房型人数、票种、门店与前后站、返程和额外绕行，不以合成商家、固定餐厅数量或价格作标准。

## 中途更换目的地 DC01–DC07

按[场景表](../scripts/baseline/README.md#规划中途更换目的地-dc01dc07)运行 `.venv/bin/python -B -m pytest -q tests/test_destination_switch.py` 和 `node --test tests/destinationChange.test.mjs`。从只核对选址和标题，扩展到换址后的工具目标、逐日活动、迟到响应、旧版保留与刷新回读。比较、途经和多城加站要单独看。离线断言、真实模型页面验收分别记录，不纳入固定百题。
