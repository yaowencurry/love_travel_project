#!/usr/bin/env bash
# 独立安装到已忽略的运行目录。登录资料始终放在仓库外，不使用个人浏览器配置。
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
repo="$root/.tmp/dianping/dp-mcp"
revision=7886cc2996ad207e69b5277d83b6d28a422140e7
export DP_PROFILE_DIR="$HOME/.dianping-mcp/travel-agent-profile"
case "${1:-}" in
  install)
    # 固定经验证的 MCP 协议和页面解析版本。已有目录不清理、不覆盖本地更改。
    if [[ ! -d "$repo/.git" ]]; then
      git clone --no-checkout https://github.com/qianwj/dp-mcp.git "$repo"
      git -C "$repo" checkout --detach "$revision"
    fi
    cd "$repo"
    [[ "$(git rev-parse HEAD)" == "$revision" ]] || { echo 'dp-mcp 版本不匹配，请检查现有目录'; exit 1; }
    # 已安装的旧补丁与详情字段补丁分步处理。两者有重叠上下文，先判断最新状态。
    if ! git apply --reverse --check "$root/scripts/dianping-details.patch" 2>/dev/null; then
      if ! git apply --reverse --check "$root/scripts/dianping.patch" 2>/dev/null; then
        git apply "$root/scripts/dianping.patch"
      fi
      git apply "$root/scripts/dianping-details.patch"
    fi
    npm ci --ignore-scripts --no-audit --no-fund
    npm run build
    npm test
    ;;
  login)
    # 登录成功后在终端按 Ctrl+C 释放专用浏览器，后端才能再次打开该目录。
    exec node "$repo/dist/login.js"
    ;;
  *) echo '用法：bash scripts/dianping.sh install 或 login'; exit 2 ;;
esac
