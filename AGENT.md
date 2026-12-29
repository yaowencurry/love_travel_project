# 旅行手记独立部署手册

适用于用户明确要求把旅行手记发布到现有服务器的任务。先读同目录的 [AGENTS.md](./AGENTS.md)，再按下列顺序执行。用户只要求写文档、检查或制定方案时，不切换线上版本。一次发布不计开发轮次，不提交、不推送 Git，不把上次授权延续到下一次任务。

## 1. 确认目标和当前版本

下表是已验证过的部署布局。每次先回读现状，不能沿用上次的版本号、归档数量、测试数量或临时目录。

| 项目 | 当前约定 |
| --- | --- |
| 项目 | 本仓库根目录，默认发布用户当前工作树，包含未提交和未跟踪的运行源码 |
| 主机 | 腾讯云 Lighthouse，Ubuntu，SSH 用户 `ubuntu`，公网入口 [https://124.222.165.219/](https://124.222.165.219/) |
| 登录 | 本机专用密钥 `~/.ssh/love_travel_lighthouse_20261218`，固定主机指纹文件为同路径加 `.hosts` |
| 服务 | systemd `love-travel.service`，用户及组 `lovetravel`，FastAPI / Uvicorn 监听 `127.0.0.1:8000`。会话和 SSE 订阅在进程内，保持单进程 |
| 程序 | `/opt/love-travel/current` 软链指向 `/opt/love-travel/releases/<版本>`，每版有自己的 `.venv` |
| 归档 | 每版的 `.tmp` 软链指向 `/var/lib/love-travel`。持久文件 `travel_agent_plans.json` 和同名加 `.lock` 的锁文件 |
| 线上配置 | `/etc/love-travel/runtime.env`，模型隔离配置 `/etc/systemd/system/love-travel.service.d/20-model-isolation.conf` |
| 反向代理 | [deploy/nginx/travel.conf](./deploy/nginx/travel.conf) 对应 `/etc/nginx/sites-available/love-travel`，由 `sites-enabled/love-travel` 启用 |
| 回滚资料 | `/var/backups/love-travel/<本次发布标识>/`，仅 root 可访问。每次创建新目录，保留旧版本 |

以下只读预检在本机 Bash 执行。若目标、主机指纹或权限不匹配，停止远端写入并查明原因。不要关闭主机校验、打印环境变量或输出用户行程。

```bash
# 指定项目专用身份，不尝试个人账户中的其他密钥。
key="$HOME/.ssh/love_travel_lighthouse_20261218"
remote=(ssh -F /dev/null -i "$key" -o BatchMode=yes -o IdentitiesOnly=yes
  -o StrictHostKeyChecking=yes -o "UserKnownHostsFile=$key.hosts"
  -o ConnectTimeout=10 ubuntu@124.222.165.219)

# 只查看与发布有关的路径、服务状态及资源，不输出凭据。
git status --short
"${remote[@]}" 'sudo -n bash -se' <<'REMOTE'
readlink -f /opt/love-travel/current
readlink -f /opt/love-travel/current/.tmp
systemctl show love-travel -p User -p Group -p WorkingDirectory -p MainPID -p EnvironmentFiles
systemctl is-active love-travel nginx
df -h /opt /var/lib
free -m
ss -tln | grep -E ':(80|443|8000) '
nginx -t
curl -fsS --max-time 5 http://127.0.0.1:8000/api/health
REMOTE
curl -fsS --max-time 10 https://124.222.165.219/api/health
```

## 2. 在本地生成可复验的发布包

核对用户指定的发布范围、[最近迭代记录](./docs/旅行手记持续迭代.md)和新增运行依赖。保留现有工作树，不执行清理、重置或仅打包 Git HEAD。下面的 Bash 示例使用已安装的项目依赖、支持现有测试的 Node 和仓库 Python 虚拟环境。上次使用 Node 24，实际以项目约束为准。

```bash
set -euo pipefail
# 编译产物、单测归档、日志均写到本次临时目录，避免覆盖正在使用的演示版。
repo="$(pwd -P)"
work="$(mktemp -d "${TMPDIR:-/tmp}/love-travel-release.XXXXXXXX")"
pkg="$work/pkg"
mkdir -p "$pkg/web" "$work/test/web"
cp pyproject.toml "$pkg/"
# 白名单包含未跟踪的 Python 模块与旅行技能。若本轮新增运行资源，审查后显式加入。
rsync -a --no-links --include='*/' --include='*.py' --exclude='*' --prune-empty-dirs travel_agent/ "$pkg/travel_agent/"
rsync -a --no-links --include='*/' --include='SKILL.md' --exclude='*' --prune-empty-dirs skills/ "$pkg/skills/"
npx --no-install tsc --noEmit
node --test tests/*.test.mjs > "$work/frontend.log" 2>&1
npm run build -- --outDir "$pkg/web/dist" > "$work/build.log" 2>&1

# 仅测试目录链接源码和静态资源。后端从发布包导入，离线单测不继承任何真实密钥。
ln -s "$pkg/skills" "$work/test/skills"
ln -s "$repo/AGENTS.md" "$work/test/AGENTS.md"
ln -s "$repo/web/src" "$work/test/web/src"
ln -s "$repo/web/index.html" "$work/test/web/index.html"
ln -s "$pkg/web/dist" "$work/test/web/dist"
(
  cd "$work/test"
  env -i HOME="$HOME" PATH="$PATH" PYTHONPATH="$pkg" PYTHONDONTWRITEBYTECODE=1 \
    TRAVEL_AGENT_PROVIDER=airouter "$repo/.venv/bin/python" -B -m pytest -q "$repo/tests" --tb=short
) > "$work/backend.log" 2>&1

# 只传应用包。Nginx 配置单独比对，需要时另传。记录摘要并在服务器解包前核对。
COPYFILE_DISABLE=1 tar -C "$pkg" -czf "$work/app.tgz" pyproject.toml travel_agent skills web
shasum -a 256 "$work/app.tgz"
printf '本次发布目录 %s\n' "$work"
```

- 逐项核验退出码和日志。检查包内无绝对路径、越级路径、外部软链、环境文件、凭据、登录态、测试归档、缓存和本机虚拟环境。禁止直接同步仓库根目录或整个 `web/`。前端只能包含可公开的静态资源。
- 如需本机真实模型联调，仅在隔离后端使用 Airouter，关闭备用通道，按 [AGENTS.md](./AGENTS.md) 的模型规则执行。不要在本机调用线上 DeepSeek 密钥。

## 3. 上传并验证候选版本

1. 以时间和包摘要生成唯一发布标识，记录 `current` 的真实旧路径。通过上面的 SSH 连接或同等严格校验的 SCP 上传到新目录。远端用 `sha256sum` 核对后解包。禁止覆盖 `current`、现有 release 或线上 `.tmp`。应用目录及文件须允许 `lovetravel` 读取、遍历，保留可执行权限。
2. 比对新旧 `pyproject.toml` 和服务器 Python。依赖一致时可在服务器复制旧版 `.venv`，否则在新目录单独安装依赖。检查虚拟环境中的绝对解释器路径，确认 `travel_agent.__file__` 来自新目录。旧版仍须能独立启动。
3. 候选目录下新建 `.tmp -> /var/lib/love-travel`。以 `lovetravel` 身份和新工作目录，通过临时 systemd 单元加载线上 `EnvironmentFile`。用 [JsonPlanStore](./travel_agent/plan_store.py) 的 `recent(limit=None)` 枚举并逐个 `get(id)`，与原归档条数一致。只输出数量和通过状态。检查首页资源、新预览和示例接口，不创建会话、不写入归档。
4. 按 [LLMConfig](./travel_agent/llm.py) 确认 `provider == "deepseek"`、目标为 `https://api.deepseek.com`、`fallback_from_env() is None`。运行进程只注入现有 `DEEPSEEK_API_KEY`，不得残留 Airouter 或备用网关配置。可在服务器内存中用现有凭据请求官方 `GET /models`，仅记录状态码和配置模型是否存在。此检查不证明真实生成成功。禁止把密钥放入命令参数、日志、截图或本地文件。
5. 对照前端调用与 Nginx 的路径白名单。保留已有 HTTPS、限速、SSE 不缓冲、内部接口限制和域名策略。特别检查 `/api/planning/preview` 与 `/api/planning/examples`，仅健康检查通过可能仍有新接口 404。只在必要时合并配置差异，保留线上独有设置。未经单独授权不切域名、不更改访问权限、不开放 8000 公网端口。

## 4. 备份、切换和失败恢复

- 为本次发布获取独占部署锁，复核 `current` 仍是预检的旧路径。确认没有进行中的规划、活跃写入或待处理的用户请求，结合服务状态、最近事件和归档更新时间判断。遇在途任务先让它完成，再核对。不能仅据 `plan_draft` 等阶段名判断运行状态。
- 在本次备份目录保存旧版本真实路径、将修改的 Nginx 和 systemd 配置，以及这些文件原先是否存在。对 `/var/lib/love-travel/travel_agent_plans.json.lock` 使用与应用一致的 `flock` 排他锁，锁内复制归档、比较原件与备份并记录摘要和数量。锁文件保持原位。备份完成即释放归档锁，避免重启时阻塞旧进程。若切换前发生新写入，重新核对并备份。
- **先准备本次回滚，再切换。** 在备份目录生成权限为 700 的 `rollback`，记录本次新旧路径及变更文件，失败自动触发。只有当前仍是本次版本或正处于本次切换过程才能回滚，不运行其他批次的脚本。若配置有改动，先备份并验证 `nginx -t`，systemd 单元有改动才执行 `systemctl daemon-reload`。
- 在 `/opt/love-travel` 下创建指向新版本的临时软链，使用同目录 `mv -Tf` 原子替换 `current`。执行 `systemctl restart love-travel`，有限重试检查回环健康、实际 PID 工作目录、模型隔离及归档可读性。Nginx 配置有变动时，通过语法检查后执行 `systemctl reload nginx`。
- 发生启动失败、旧数据无法读取、模型配置错误或确认由本次发布造成的关键公网故障，恢复旧软链和本次改过的配置，按需重载 systemd、重启应用、校验并重载 Nginx，再复查内外网。不自动覆盖线上归档。若摘要改变，先区分正常新增数据与损坏，保留两份现场；数据恢复另行确认。

## 5. 公网验收和交付

1. 通过 HTTPS 验证首页、静态资源、`/api/health`、历史列表和本轮新增接口。检查实际运行版本和本次重启后的错误日志。确认未授权的路径仍不可访问，不要只看 HTTP 200。
2. 使用独立后台无头 Chromium，在 1280 和 390 像素分别进入公网首页。输入「4人出行，每人预算1500元，降雨概率70%，超过40%改室内，雨备：省博物馆」，点「预览规划依据」，检查 6000 元、室内备选、回填与撤回。展开「查看输入示例」，搜索「按预算和时限」，选择后再次预览，确认例句可用且未自动提交。示例数量按本次注册表核对。
3. 默认只读验收，避免向线上历史写入测试行程。检查归档数量和摘要，保留脱敏证据，截图避开真实行程。小红书区分未登录、已搜索、已读正文，模型区分配置、鉴权和真实对话；未测项目明确标出。
4. 核对回滚入口和旧版本仍可用，中文简报给出公网链接、版本、测试结果、数据保护、备份与回滚位置以及未验证项。若已回滚，明确当前运行版本和失败原因。
