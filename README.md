# Travel Agent V1

FastAPI + LangGraph travel planning agent with read-only Trip.com MCP search, mock booking tools and a local `SKILL.md` registry.

## Run

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/uvicorn travel_agent.api:app --reload --port 8000
```

Open `http://127.0.0.1:8000`.

## 个人中心

- 顶栏进入个人中心。常用出发地、同行人、偏好及档案保存在当前浏览器的 localStorage。只在允许时为本轮规划按需读取。生日留在本地，按需计算周岁。共享行程中可能包含生成结果引用的信息。
- 在「模型密钥」中保存 DeepSeek API Key。个人密钥在同源 localStorage 单独明文存储，所有本机档案共用。请仅在可信设备使用，退出档案不会清除密钥。旧标签页可选择「保存在此浏览器」。切回默认设置请选择「清除并恢复平台密钥」。
- 顶栏城市菜单可手填或重新定位。新行程没有常用出发地且允许自动定位时，首次进入申请浏览器授权，失败时用网络出口城市估算。可在个人资料关闭。
- 仅订单允许模拟。查询失败不提供虚构机位、酒店价格、预算评分或模板行程。示例只回填草稿，天气周范围不代表用户已确认的出行天数。

- 个人模式仅在 DeepSeek 环境启用。新规划、追问、偏好识别、时段建议和笔记提取均按当前请求选择密钥。首次调用时验证，凭据缺失、错误或超时均不会自动切回平台。
- 使用 HTTPS。模型请求通过 `Authorization` 请求头携带个人密钥，`personal=1` 标记让缺失请求头的调用直接失败。代理应转发该头，并在日志和监控中排除请求凭据。
- 后端只在本次请求和它创建的规划任务中使用密钥，目标固定为 DeepSeek 官方接口。行程、事件、导出和偏好存储中均不写入密钥。天气、查价、历史查询和事件订阅不附带密钥。

## 酒店、火车和机票查价

首页打开「规划工具 → 查酒店与交通」，填写查询条件。也可以直接在对话里说「查杭州酒店价格，2027-01-09 入住，2027-01-11 离店，2 位成人一间房」。使用时换成未来日期。对话查价需要在同一条消息里明确查价意图、城市或车站、完整日期和成人数。当前仅查单房或单程，对话暂不支持儿童报价。

- 在回复下打开「查看报价与预订链接」，可查看这条回复的原始候选。要比较不同日期，先「保留这组报价」，再按相同人数与晚数查另一组。最多暂存四组。
- 酒店按一间全程展示，税费以来源说明为准。航班按成人单价或整组人均价，列车按席别单人价。合并住行预算仅适用于单成人、入住日抵达同城的已知价格。异站、未报价或已知不可用的项目不参与合计。
- 勾选一家或多家酒店，可以比较实际驾车时间。选择「用本机偏好筛选」后，已确认的匹配标签参与排序，当前行程中同类已拒绝项会被排除。带入草稿后仍可编辑，需手动发送。
- 如某店已售罄，可在同一会话中明确写出酒店原名和「已售罄」。助手从历史报价中选替代，保留原查询口径。查询失败或未返回仅表示缺少依据。请在商品页核实当前价格、余量、税费和退改条款。

单项酒店咨询在本轮允许联网、查价且地点可定位时，优先并行请求 [trivago](https://mcp.trivago.com/docs) 和 [Brek](https://www.brek.com/en-GB/help/connectors)。服务端仅提交公开地点、入住和离店日期、成人数、儿童人数与年龄、房间数等必要查询条件。设置 `TRAVEL_TRIVAGO_ENABLED=0` 或 `TRAVEL_BREK_ENABLED=0` 可分别关闭。两者均不需要个人密钥。

- trivago 使用中国市场人民币全程价，儿童年龄未回显时提示复核。Brek 以美元核对最多三家酒店的具体房型，只显示入住条件回显一致且房型标明人数上限足够的全程价。美元全程价按[欧洲央行](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html)最近一次可用的参考汇率折成人民币，原美元金额、汇率来源与日期一并显示。主站失败时通过 [Frankfurter](https://frankfurter.dev/) 读取同一机构汇率。超过 7 天或汇率缺失时只展示原价。人民币估算不包含换汇手续费，实际支付以结算为准。这些参考价仅随对话展示，不计入预算或可选订单。
- 已登记地标默认筛选直线 3 公里内，城市参考点默认 10 公里内。另有距离要求时优先采用用户指定值。个别酒店坐标偏差大，需高德门店、供应商编号、名称与门牌都匹配才使用高德距离。
- 没有可用比价、涉及行程编排、设施硬条件、限价或指定排序时，沿用原有 [Trip.com](https://github.com/Trip-com-Group/trip-deals-plugin) 与 [RouteAnyDay](https://github.com/routeanyday/travel) 机酒查价流程，列车可用 [12306](https://kyfw.12306.cn/otn/leftTicket/init)。指定只查 Trip.com 时不会切换来源。原商品查询在进程内缓存三分钟，刷新可重新核对。符合条件的地标咨询缺价时仍可用高德补查位置，按需启用 Roomesto。

上游可能缓存，商品链接可能含推广参数。服务端不向报价服务发送模型密钥、用户消息或档案原文。查价不会下单、付款或自动改订。请勿在共享行程中填写私人资料。

## Xiaohongshu Photo Examples

The agent reads `.env` and `.env.local` at startup without overriding existing shell variables.

已登录的本地 xiaohongshu-mcp HTTP 服务可直接为行程提供笔记正文。在其保存登录态的工作目录用 `xhs-mcp -headless=true -port 127.0.0.1:18061` 后台启动，在旅行助手的 `.env.local` 配置 `XHS_HTTP_ENDPOINT=http://127.0.0.1:18061` 后重启旅行助手。后台搜索和读取详情均不显示浏览器。该配置优先于下方 JSON-RPC 和 CLI 渠道。

旧版 JSON-RPC 服务使用以下配置。

```bash
XHS_MCP_ENDPOINT=http://127.0.0.1:18080/mcp
XHS_MCP_TIMEOUT_SECONDS=15
XHS_MCP_MAX_RESULTS=3
```

The built-in MCP provider sends JSON-RPC requests with `method=search` and params
`{"keyword": "...", "limit": 3}`. If `XHS_MCP_ENDPOINT` is missing, the trip
planner uses the `xiaohongshu-cli` `xhs` command by default:

```bash
pipx install xiaohongshu-cli
xhs login
xhs status --json

XHS_CLI_COMMAND=xhs
XHS_CLI_TIMEOUT_SECONDS=12
XHS_CLI_MAX_RESULTS=3
```

The planner checks `xhs status --json` first, then, for keyword requests, runs
`xhs search "<destination> <interests>" --sort popular --type all --page 1 --json`.
CLI searches use the destination and travel interests. It reads candidate notes
with `xhs read` and passes readable excerpts to the planner. A user-supplied
note URL takes precedence over keyword search. The `xhs_cli_search` event
records the outcome, whether search ran, candidate count and readable count.
A failed login check skips search and is reused in the session for five minutes.

The older xhshow direct-cookie provider remains available for explicit tests or
experiments by constructing `XhshowXhsSearchProvider` directly. It is no longer
the default because valid cookies can still produce empty search results when
the browser/session context is incomplete.

Optional MediaCrawler support for non-commercial learning/research use remains
available only when `MediaCrawlerXhsResearchProvider` is constructed explicitly.
The default planner no longer starts MediaCrawler from `MEDIA_CRAWLER_XHS_ROOT`
or `MEDIA_CRAWLER_XHS_COMMAND`, because the full browser crawler is too slow for
the synchronous planning path.

## Web Search Skills

Install the Tavily search skill for additional manual/agent research:

```bash
npx skills add tavily-ai/skills@tavily-search -g -y
```

Restart Codex after installing new skills so the skill list refreshes. The
backend still uses the existing Agent-Reach/Exa provider by default.

## 本地测试与评测

使用 Python 3.13 和根目录 `.nvmrc` 中的 Node 22。前端测试会直接导入 TypeScript 源文件。下面的常规检查不用模型密钥。

```bash
nvm install
nvm use
npm ci
npm test
npm run typecheck
TEST_ROOT="$(mktemp -d)"
npm run build -- --outDir "$TEST_ROOT/web/dist"
python3.13 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m pytest -q
.venv/bin/python -m scripts.evaluate_harness
```

GitHub Actions 将后端测试和前端测试分开执行。真实模型评测只在本地明确发起时运行，会产生模型用量。参见 [固定评测集及重跑说明](scripts/baseline/README.md)。

每天开发结束后，在本仓库对 Codex 说 `$travel-agent-eval 跑今天的正式评测并生成日报`。只查看已有结果时说 `$travel-agent-eval 只看最近一轮，不调用模型`。参见[仓库 Skill](.agents/skills/travel-agent-eval/SKILL.md)和[每日评测手册](docs/旅行手记每日Agent评测.md)。

## V1 Boundaries

- Orders are mock-only.
- No real payment, ticketing, hotel reservation, refund, or cancellation is performed.
- All transactional quotes require user confirmation before mock booking.
- Skills are loaded from `skills/**/SKILL.md` and injected per workflow node.

## 本地大众点评餐饮推荐

本机使用 [dp-mcp](https://github.com/qianwj/dp-mcp) 的固定版本，要求 Node.js 20+ 和 Chrome、Edge 或 Chromium。首次配置时在项目根目录运行以下命令。

```bash
# 安装并适配新版扫码页和商户详情。不会替换已有的其他版本。
bash scripts/dianping.sh install
# 在独立窗口本人登录。登录完成后回终端按 Ctrl+C 释放浏览器。
bash scripts/dianping.sh login
```

在本地 `.env.local` 设置 `TRAVEL_DIANPING_ENABLED=1`，按本项目的 Airouter 配置重启本地服务并使用最新前端。登录失效或需要安全验证时重新执行登录命令。浏览器资料保存在仓库外的 `~/.dianping-mcp/travel-agent-profile`，勿共享、提交或部署。仅在可信的个人本地服务中启用，访问该服务的人会共用这一份点评登录状态。

在对话中输入“只查大众点评，推荐成都人均 100 元以内的火锅店”。打开「产物 → 餐饮推荐」查看商户及原始链接。明确餐饮需求并能确定一个受支持的城市时才搜索，发送城市和餐饮关键词。每次最多展示三家候选，首家额外核对详情。只有实际读到的字段才会展示，不读取评论正文。公开商户资料会提供给规划模型并随会话归档。输入“不要查大众点评”可以关闭本次对话后续的点评查询，输入“允许查大众点评”恢复。多城行程请指定本餐所在城市。

## 线上按浏览器连接大众点评和小红书

打开「个人中心 → 平台账号」，分别点「扫码登录」，用对应 App 扫码并在手机上确认。只在本人信任的浏览器上操作。连接后可新建行程，请助手查询公开商户或笔记。这里不支持下单、发帖或支付。平台要求额外验证时请按官方提示操作。解除连接会删除服务器上对应平台的本地登录资料，不会删除已经归档的行程或撤销第三方 App 的其他登录。

- 线上 DeepSeek 服务以同站 HTTPS、HttpOnly 的随机票据区分浏览器，有效期 180 天。票据仅标识浏览器，不识别自然人。同一浏览器下不同旅行档案共用绑定，切换旅行档案不会切换平台账号。清除 Cookie 或更换浏览器后无法访问原私有行程，应先导出行程并解除连接。
- 既有共享行程继续可见，不能调用个人平台账号。可复制已完成的行程后在副本中操作。新行程单独存入持久目录内的 travel_agent_plans.private.json，原归档不变。生产维护、备份时同时保护两个文件和各自的锁。不得把用户的登录资料、二维码或浏览器配置复制进构建包。
- Nginx 只透传匹配的本站设备票据，并单独放行 /api/source-accounts 的三个路径。平台凭据保存在服务器持久目录 source-accounts 下按浏览器和平台分开的目录中。扫码图仅在临时任务内存中短暂保存。退出前请先解除连接，清除站点数据本身不会清理服务器文件。
- 点评运行时在 /opt/love-travel/sources-v1，使用 bin/node、chrome/chrome-headless-shell、libs/usr/lib/x86_64-linux-gnu 和 srcpkg。srcpkg 使用 scripts/dianping.sh 固定版本及补丁，在 Linux 上独立安装依赖、构建及自测。scripts/dianping-login.mjs 随应用版本发布，使用 DP_MODULE_ROOT 定位工具依赖。小红书使用同版本应用虚拟环境中的 xiaohongshu-cli。生产不读取本地用户资料、共享 HTTP 登录或开发机的浏览器配置。
