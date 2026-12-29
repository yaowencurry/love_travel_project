# AGENTS.md

本文件适用于旅行手记（Travel Agent）项目。默认用简短中文沟通，代码写清中文注释，修改行为时同步更新相关注释和测试。用户当次明确指定的范围、轮数和操作边界优先。

## 收到“跑一轮 Agent 评测”时

优先使用仓库 Skill [travel-agent-eval](.agents/skills/travel-agent-eval/SKILL.md)。完整正式评测默认 100 题各 3 次，保留首次失败，对比上次完整批次和首轮基线，输出日报。只查进度、看已有报告或讨论方案时不要启动真实模型。普通开发和页面验收不自动触发每日评测。

## 功能开发后同步维护评测

每次新增功能、调整行为或修复缺陷，开发 Agent 都要在本次验收前检查并更新受影响的评测内容，不留给次日评测 Agent 临时补题。单次开发和连续迭代都适用。

1. **新增场景就补用例。** 新能力覆盖正常任务和关键边界。修复缺陷时，把能复现问题的输入和操作顺序转成回归用例。涉及多轮改排、工具不可用或证据不足时，写清应保留的条件、允许的拒答和禁止出现的结果。纯页面交互补页面验收场景。
2. **行为变化就修订预期。** 逐条核对相关用例的输入、预期结果、评分条件和人工复核要点。记录用例编号、改动原因和新旧预期。不得仅因模型答错就放宽标准或删除失败样本。
3. **保留历史可比性。** [固定百题](scripts/baseline/cases.json)是 v1 对照集。新增或修订的题目先放入独立扩展集，并提供可执行的验证入口。需要纳入正式评测时，保留旧版本，另建新版题库和基线，同步更新题库校验、运行器、评分与配对逻辑、统计分母和相关测试。跨版本只对比输入与评分口径一致的题目，新增、改题和退役项单列。
4. **同步验证和交接。** 评测范围、命令、指标或人工检查项有变化时，同步更新[每日评测手册](docs/旅行手记每日Agent评测.md)、[脚本说明](scripts/baseline/README.md)和受影响的 [评测 Skill](.agents/skills/travel-agent-eval/SKILL.md)。运行相关离线测试，在开发记录或交付摘要中写明新增或修改的用例编号、验证结果和待实测项。若已有用例足够，注明覆盖依据。维护用例不自动发起付费评测。

## 收到“继续开发 N 轮”时

1. 先读本文件、相关子目录的规范、`docs/旅行手记持续迭代.md` 最新记录及用户指定的交接文档。用 `git status --short` 核对已有改动。只查相关文件，保留未提交和未跟踪内容，不清理、不重置、不批量还原。
2. 以迭代文档和 `.tmp/持续迭代/<轮号>/` 证据共同支持的最后连续验收轮为 M。先核实断号、未验收项和并行修改，接着完成尚未通过的那一轮。默认从 M+1 开始，连续完成到 M+N。用户指定起止轮号时按指定范围执行，保留旧记录。
3. **开发轮和验证轮分开计数。** “继续开发 N 轮”要求 N 个独立、可使用、已验收的产品改进。“验证 N 轮”要求 N 个不同的实际页面场景，单独编号，不增加开发轮号。“开发完验证 N 轮”先完成指定功能，再跑 N 个场景。项目内部 Agent 循环次数与这两种计数无关。
4. 例如，最后连续开发记录为第 520 轮时，“继续开发 100 轮”即第 521–620 轮。另做的 100 轮对话验证不占开发轮号。每次从最新记录重新计算，不写死起点。
5. 连续执行，不设每小时定时，不逐轮等用户确认，全部完成后统一汇报。可恢复故障自行排查、修复和重试。确有权限、数据或用户决策依赖时，继续推进不受影响的工作，保留阻塞现场，不能跳号报完成。
6. 默认只做本地开发与验收。未经用户明确授权，不提交、不推送、不部署、不修改线上配置或数据。部署规范本身不构成部署授权。

## 收到“部署到服务器”时

1. 先读根目录 [AGENT.md](./AGENT.md) 的独立部署流程。用户明确要求部署后，直接按流程执行到公网验收，不用逐步等确认。单独部署不增加开发轮号，不隐含提交、推送、变更域名或开放新端口的授权。
2. 默认发布当前工作树，包括运行必需的未跟踪源码。独立构建并测试，核对服务器、当前版本和持久化目录。线上只使用 DeepSeek 官方接口，禁止上传本地环境文件、密钥和行程。
3. 新版本先在服务器只读验证，再锁内备份归档，原子切换版本并重启。核对 Nginx 路由、公网桌面与窄屏交互、归档完整性。发布异常按手册恢复旧程序及配置，保留用户新增数据。
4. 交付公网地址、新旧版本、验证结果、备份和回滚位置、未验证项。单独部署 Agent 不依赖历史聊天或上次临时脚本。

## 模型与密钥隔离

| 使用场景 | 服务端配置 | 执行要求 |
| --- | --- | --- |
| 本地开发、调试、真实模型联调和验收 | `TRAVEL_AGENT_PROVIDER=airouter`，只注入 `AIROUTER_API_KEY` | 使用 Airouter 网关，核对 `AIROUTER_BASE_URL`。禁止使用独立 DeepSeek 密钥或额度，禁止失败后转用 DeepSeek。 |
| 用户明确授权的线上部署 | `TRAVEL_AGENT_PROVIDER=deepseek`，只注入 `DEEPSEEK_API_KEY` | 使用 DeepSeek 官方接口。线上不复用本地 Airouter 密钥、网关或备用配置。 |

- 在服务进程中显式指定提供方，检查实际加载结果，不靠环境默认值。按 `travel_agent/llm.py` 的配置逻辑，本地验收显式设 `TRAVEL_AGENT_FALLBACK_API_KEY=""`，仅删除该变量会默认复用主密钥。核对 `LLMConfig.from_env().provider`、目标服务和 `LLMConfig.fallback_from_env() is None`，不要打印整个配置。
- 凭据只从相应环境的安全配置注入后端。禁止将密钥值写入仓库、前端、命令行参数、日志、截图或报告。缺密钥或服务不可用时不切换另一环境，继续离线测试，将真实联调标为待验证。
- 模型相关改动需用合成需求从页面实际发起对话、选择或追问，并回读服务端结果。分开记录真实调用和模拟结果。只报告能核实的网关和配置，不据此推断网关内部路由或账单。

## 本地验收环境

- 默认使用独立后台无头浏览器和独立浏览器上下文。不要接管用户的 Chrome、已有标签页、用户配置或系统剪贴板，不弹前台窗口。
- 用临时目录、独立端口、独立归档和合成行程启动服务。核实服务工作目录、实际归档路径、页面版本和前端 `/api` 代理去向。仅更换前端端口或收到 HTTP 200 不能证明隔离。
- 不用用户演示页（原入口为 `127.0.0.1:8050`）做写入测试，不修改原项目 `.tmp/travel_agent_plans.json`，不覆盖在用的演示构建。只管理本次启动的进程。

## 每一轮开发都按以下顺序执行

优先选择好玩且实用的旅行功能、基础能力补缺、Agent 自主规划与执行。围绕实际旅行任务找问题，兼顾需求澄清、路线、交通住宿、预算、行程调整、同行玩法和旅行回忆。每轮同时处理相关 UI 交互问题。

1. **调研竞品。** 查相关成熟产品的公开资料，优先官方来源。Agent 交互重点参考 Codex。记录产品、链接、查阅日期、具体能力和适用场景，查历史记录避免重复。
2. **复现真实缺口。** 从真实页面入口操作，记录谁在什么场景受阻、实际表现、预期结果和改前截图。核对代码和已有能力，不能只凭竞品有某功能就决定照搬。
3. **确定方案。** 写清本轮用户价值、范围、验收条件和受影响的旧流程。核对官方技术资料和现有实现，优先复用组件、接口与数据模型。
4. **开发并打磨 UI。** 交付一个可独立使用的改进，补相关测试。逐项检查操作反馈、过渡动画、等待和模型输出状态，修复本轮路径上发现的交互问题。
5. **实际页面测试。** 在隔离页面从入口点击、输入、切换、提交。按功能验证刷新回读、取消、失败恢复、下载内容或服务端结果。检查桌面与手机尺寸，常用 1280、390 和 320 像素。静态检查、接口调用、函数测试不能替代实际页面交互。
6. **发现问题、修复、复验。** 保存失败现场，定位根因，修复后走相同入口、输入和步骤，逐项比较实际值与预期值。没有发现问题时如实记录，不虚构缺陷或修复。
7. **回归。** 按上文「功能开发后同步维护评测」完成用例与评分检查，覆盖受影响的历史用例和相关边界。前端变更跑类型检查、相关单测及 `npm run build -- --outDir "$TEST_ROOT/web/dist"`（先设置独立临时目录 `TEST_ROOT`），在构建版重复关键操作。后端或协议变更在隔离归档中跑相关 pytest。批次结束跑全套适用测试。
8. **留证、回读、计数。** 核验记录与实测一致，追加迭代文档并回读。全部通过才计入该轮，然后立即进入下一轮。未通过继续修同一轮。调研条目、参数变体、重复运行、测试条数和截图数不能单独计为开发轮。

## UI Interaction Rules

- **单一任务流。** 参考 Codex，首页保留一个主要输入框，示例只回填草稿。对话只有一条主线、一个当前状态、一个主要操作。侧栏放历史行程，工具按需展开。用户应在 3 秒内看懂下一步。
- **模型先说话。** 在正文展示真实模型回复，先说明建议或改动、理由和关键取舍，再自然引出问题。用户消息右对齐。历史回答、预览、复制和下载使用可读文字，隐藏内部协议、字段名和日志。不得用一排卡片代替模型回复。
- **一次只问一题。** 底部选择区与输入框共用一个位置。显示清楚的问句、简短说明、编号选项和真实推荐标记。多题提供进度、上一题、下一题、跳题、收起和暂存恢复。明确区分单选和多选。只有一个主提交操作，点击选项不自动提交。
- **允许随时直接回复。** 用户可跳出题组追问或修改要求，返回时保留本轮选择。问题到达时不丢弃正在输入的文字，不擅自合入回答。支持数字键、方向键、Enter、Shift+Enter、Esc 和中文输入法，防止长按或重复点击导致多次发送。
- **等待与输出。** 发起操作立即反馈，用简短状态、轻量等待动画、耗时和可展开步骤说明当前工作。只展示真实事件和允许公开的进度摘要，不伪造百分比、思考内容或执行结果。支持暂停、断流提示、重连与失败重试。用户回看历史时不强制滚动，提供不遮挡正文的返回最新消息操作。
- **细节与交付。** 模型提到多个方案时，在对应回复附近提供可用的对比入口，允许带入或移除偏好。缺报价显示待核实。行程草稿、预算、报价、风险、工具轨迹和模拟订单收进抽屉或弹窗。完成后只展示一个清晰的行程入口，允许继续追问或修改。
- **视觉与动效。** 安静白底、细边框、紧凑间距、约 8px 圆角和轻阴影。少量使用祖母绿 `#10B981` 标识主操作和当前状态。避免大面积绿色、过大胶囊和装饰图标。选中、翻题、展开、等待、回复出现和完成状态有克制的过渡，尊重 `prefers-reduced-motion`。检查键盘焦点、触控区域、长文换行、窄屏溢出和底部操作可达性。

## Agent Decision Semantics

- 用户的选择和文字都是自然语言决策输入。题内自定义文字优先于已选建议。直接回复只发送用户本次文字及当前决策 ID，不附加未提交的选项。前端不靠动作枚举判断用户在确认、修改或咨询。
- 日期、预算、人数、目的地、住宿、交通、节奏和偏好变化必须传给模型，并在后续计划或需澄清的问题中体现。沿用明确答案，避免重复追问。用户想先比较时不要强迫其确定具体日期。尊重用户的检索、资料和预订限制。
- Agent 应主动拆解任务、选择允许的工具、检查日期与预算冲突、修正方案，遇到必要决策再交给用户。不得代用户确认订单、支付或预订，模拟结果明确标注。
- 草稿、消息、事件和快照按会话及问题隔离。防止重复推送、断线重放、乱序响应、跨会话数据和旧问题覆盖新结果。失败保留输入，成功后只清除已发送的内容。

## Verification Expectations

- 开发轮沿用 `.tmp/持续迭代/<轮号>/`，保存竞品与技术来源、改前 `before`、改后 `after`、回归 `regression` 的截图及 JSON。记录入口、步骤、`expected`、`actual`、`errors`、模拟范围和相关日志。保留失败现场，复验另存，不覆盖历史证据。
- 每轮向 `docs/旅行手记持续迭代.md` 追加轮号、缺口、方案、实现、实测、修复、回归和证据链接。独立验证批次使用单独目录和编号，每个场景记录操作、断言、实际结果及截图。失败修复后重跑，不重复计数。
- 批次结束核对编号连续、证据完整和链接可打开。简短中文汇报已验收范围、体验入口、关键修复、测试结果与截图位置。区分模型联调、模拟响应、浏览器尺寸模拟和真实设备，列出未验证项及提交、推送、部署状态。

## Architecture And Maintainability Rules

- Keep orchestration thin. Service classes should coordinate dependencies, not contain domain rules, UI protocol rules, tool-specific payload shaping, and persistence mutations in one method.
- Prefer explicit layers: API boundary, application orchestration, domain policy, tool/provider adapters, and presentation/UI state. Do not skip layers for quick feature additions.
- Do not add new Agent capability by appending more branches to `AgentService._payload_for_stage`; create or extend a focused provider, policy, or builder and cover it with tests.
- Keep model-facing payloads and SSE event data typed. Avoid `dict`, `list[dict]`, `Record<string, unknown>`, or unchecked casts for core contracts.
- Frontend page files should compose hooks and components. Do not put API calls, SSE reducers, selectors, large render components, and protocol string builders in one file.
- Extract pure functions for derived UI state, message formatting, option filtering, quote selection, and trace text. Unit-test those functions instead of relying only on snapshot/text checks.
- When adding decision-card behavior, define the message protocol in one helper and keep backend parsing in one policy. Do not duplicate protocol strings or regexes across layers.
- Prefer declarative registries for repeated decision item specs, stage metadata, tool event metadata, and UI tab definitions.
- Any file approaching 400 lines or function approaching 80 lines should trigger extraction unless there is a strong local reason.
- Do not solve product bugs with one-off string matching if the concept is durable. Introduce a named type, parser, policy, or provider.
- Tests must protect architecture-critical behavior: payload composition, decision policy, SSE event reducer, and UI single-action constraints.
