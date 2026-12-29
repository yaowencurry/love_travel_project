"""个人密钥只在发起该轮规划的请求和它创建的异步任务中可见。"""

import os
import re
from collections.abc import AsyncIterator
from contextvars import ContextVar

from fastapi import Depends, HTTPException, Request
from pydantic import SecretStr

# 禁止将密钥放进会话对象、请求体、模型提示、SSE 或进程环境。
# SecretStr 使调试输出默认脱敏。不同请求创建的 asyncio 任务分别继承各自上下文。
personal_key: ContextVar[SecretStr | None] = ContextVar("personal_deepseek_key", default=None)


async def _bind_key(request: Request) -> AsyncIterator[None]:
    """只供会调用模型的接口使用。标记与凭据分开，代理剥离鉴权头时拒绝平台代付。"""
    headers = request.headers.getlist("authorization")
    key = None
    if "personal" in request.query_params or headers:
        # 不使用 Header 参数校验，避免框架把错误输入原样放进 422 响应。
        match = re.fullmatch(r"Bearer (sk-[A-Za-z0-9_-]{8,253})", headers[0]) if len(headers) == 1 else None
        if not match:
            raise HTTPException(400, "个人 DeepSeek 密钥缺失或格式错误，请重新设置。")
        if os.getenv("TRAVEL_AGENT_PROVIDER", "").strip().lower() != "deepseek":
            raise HTTPException(409, "此环境未启用 DeepSeek，个人密钥不会发往其他网关。")
        key = SecretStr(match[1])
    token = personal_key.set(key)
    try:
        yield
    finally:
        personal_key.reset(token)


# 显式挂载到请求入口，读档、天气、报价、事件订阅等不读取模型鉴权信息。
model_access = Depends(_bind_key)
