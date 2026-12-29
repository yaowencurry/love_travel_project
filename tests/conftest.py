from __future__ import annotations

import os

# 普通单测不访问真实比价服务。新来源用例按需启用并替换传输层。
os.environ["TRAVEL_TRIVAGO_ENABLED"] = "0"
os.environ["TRAVEL_BREK_ENABLED"] = "0"

for key in (
    # 本地登录服务只能由显式集成测试访问。
    "TRAVEL_DIANPING_ENABLED",
    "XHS_HTTP_ENDPOINT",
    "XHS_MCP_ENDPOINT",
    "XHS_COOKIES",
    "MEDIA_CRAWLER_XHS_COOKIES",
    "MEDIA_CRAWLER_XHS_COMMAND",
    "MEDIA_CRAWLER_XHS_ROOT",
):
    os.environ.setdefault(key, "")
