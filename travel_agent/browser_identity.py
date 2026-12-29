"""浏览器拥有不可读的随机票据，服务器只用其摘要隔离行程与两个第三方登录目录。"""
from __future__ import annotations

import hashlib
import os
import re
import secrets
from contextvars import ContextVar
from pathlib import Path

from fastapi import HTTPException, Request, Response

COOKIE = "__Host-travel-device"
# None 仅用于后台出发前复查和离线模式。空字符串是没有身份的公网请求，不能读私有行程。
device: ContextVar[str | None] = ContextVar("travel_device", default=None)
TOOLS = Path("/opt/love-travel/sources-v1")


def enabled() -> bool:
    """本地开发仍使用原有独立工具。线上永不读取开发机或系统用户的共享登录态。"""
    return os.getenv("TRAVEL_AGENT_PROVIDER", "").strip().lower() == "deepseek"


def directory(channel: str) -> Path | None:
    owner = device.get()
    if not owner or channel not in {"xhs", "dianping"}:
        return None
    return Path(".tmp/source-accounts").resolve() / owner / channel


async def browser_scope(request: Request, response: Response):
    """所有读档、SSE、暂停、编辑和重试入口在访问内存会话之前执行同一检查。"""
    if not enabled() or not request.url.path.startswith("/api/"):
        yield
        return
    from .api import agent_service
    raw = request.cookies.get(COOKIE, "")
    if not re.fullmatch("[0-9a-f]{64}", raw):
        raw = ""
    path = request.url.path.rstrip("/")
    creating = request.method == "POST" and (path == "/api/agent/sessions" or path.endswith("/copy"))
    accounts = path.startswith("/api/source-accounts")
    if accounts or creating:
        if request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
            raise HTTPException(403, "请在当前网站操作。")
        if not raw:
            if accounts and request.method != "GET":
                raise HTTPException(409, "请刷新个人中心并允许浏览器 Cookie。")
            raw = secrets.token_hex(32)
            response.set_cookie(COOKIE, raw, max_age=180*86400, secure=True, httponly=True,
                                samesite="strict", path="/")
    owner = hashlib.sha256(raw.encode()).hexdigest() if raw else ""
    sid = request.path_params.get("sid") or request.path_params.get("session_id")
    if sid:
        stored = agent_service.plan_store.owner(sid)
        if stored and owner != stored:
            raise HTTPException(404, "行程不存在。")
        # 旧共享行程可以继续查看或复制。禁止将任何人的个人查询结果写进共享记录。
        if not stored and not creating:
            owner = ""
    token = device.set(owner)
    try:
        yield
    finally:
        device.reset(token)
