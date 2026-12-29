"""个人中心的只读资料账号。授权限当前浏览器，临时扫码图仅在内存保存，过期不重放。"""
from __future__ import annotations

import asyncio
import base64
import os
import shutil
import signal
import sys
from collections import deque
from pathlib import Path
from time import monotonic
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from .browser_identity import TOOLS, directory, enabled

Channel = Literal["xhs", "dianping"]
router = APIRouter(prefix="/api/source-accounts")


class Binding(BaseModel):
    state: Literal["off", "starting", "scan", "connected", "expired", "failed", "disabled",
                   "retrying", "timeout", "restricted", "verification"]
    image: str | None = None


class Accounts(BaseModel):
    xhs: Binding
    dianping: Binding


def private_env(home: Path) -> dict[str, str]:
    """只允许必要的系统变量，不继承模型密钥、共享 Cookie 或本机浏览器配置。"""
    return {"HOME": str(home), "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8",
            "XDG_CACHE_HOME": str(home/"cache"), "XDG_CONFIG_HOME": str(home/"config"),
            "DP_MODULE_ROOT": str(TOOLS/"srcpkg"),
            "DP_PROFILE_DIR": str(home/"profile"), "DP_HEADLESS": "true",
            "LD_LIBRARY_PATH": str(TOOLS/"libs/usr/lib/x86_64-linux-gnu"),
            "DP_BROWSER_EXECUTABLE_PATH": str(TOOLS/"chrome/chrome-headless-shell")}


def connected(home: Path | None) -> bool:
    return bool(home and (home/"connected").is_file())


# 同一浏览器只允许一份同平台资料被读写。查询期间解绑先让当前操作释放文件句柄。
locks = [asyncio.Lock() for _ in range(64)]
jobs: dict[Path, asyncio.Task] = {}
states: dict[Path, Binding] = {}
starts: deque[float] = deque()


def lock(home: Path) -> asyncio.Lock:
    return locks[hash(home) % len(locks)]


def expire(home: Path) -> None:
    (home/"connected").unlink(missing_ok=True)


def status(channel: Channel) -> Binding:
    home = directory(channel)
    if not enabled() or not home or (channel == "dianping" and not (TOOLS/"bin/node").is_file()):
        return Binding(state="disabled")
    if home in states:
        return states[home]
    return Binding(state="connected" if connected(home) else "off")


async def _run(home: Path, channel: Channel) -> None:
    """每次都用新目录登录。子进程退出并完整保存资料后才允许查询，异常信息禁止出现在响应。"""
    process = None
    result = "failed"
    try:
        async with asyncio.timeout(155), lock(home):
            if home.exists():
                await asyncio.to_thread(shutil.rmtree, home)
            home.mkdir(mode=0o700, parents=True)
            command = ([sys.executable, "-B", "-m", "travel_agent.xhs_login"] if channel == "xhs" else
                       [str(TOOLS/"bin/node"), str(Path.cwd()/"scripts/dianping-login.mjs")])
            # 生产 uvloop 不支持传递 umask 参数。目录独占权限 0700，子进程继承服务的 UMask=0077。
            process = await asyncio.create_subprocess_exec(
                *command, env=private_env(home), start_new_session=True,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, limit=180000)
            # 取码与等待扫码使用独立时限。超时或平台限制可见，错误正文、登录地址均不返回。
            result = "timeout"
            async with asyncio.timeout(39):
                data = (await process.stdout.readline()).strip()
                if data == b"retrying":
                    states[home] = Binding(state="retrying")
                    data = (await process.stdout.readline()).strip()
            if data in (b"restricted", b"verification", b"timeout"):
                result = data.decode("ascii")
                return
            result = "failed"
            if not base64.b64decode(data, validate=True).startswith(b"\x89PNG\r\n\x1a\n"):
                return
            states[home] = Binding(state="scan", image=data.decode("ascii"))
            result = "expired"
            if (await process.stdout.readline()).strip() == b"connected" and await process.wait() == 0:
                (home/"connected").touch(mode=0o600)
                result = "connected"
    except (OSError, ValueError, TimeoutError):
        pass
    finally:
        if process and process.returncode is None:
            # 已返回终态的工具需要一点时间关闭浏览器。优先正常回收，取消或卡住才清理进程组。
            try:
                await asyncio.wait_for(process.wait(), timeout=1.2)
            except TimeoutError:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                await process.wait()
        if result != "connected" and home.exists():
            await asyncio.to_thread(shutil.rmtree, home, True)
        jobs.pop(home, None)
        states.pop(home, None)
        if result != "connected":
            # 不积累未扫码的图片或用户表，失败状态只短时保留。
            marker = states[home] = Binding(state=result)
            def forget():
                if states.get(home) is marker:
                    states.pop(home, None)
            asyncio.get_running_loop().call_later(90, forget)


@router.get("")
async def read(response: Response) -> Accounts:
    response.headers["Cache-Control"] = "private, no-store"
    return Accounts(xhs=status("xhs"), dianping=status("dianping"))


def checked(request: Request, channel: Channel) -> Path:
    # 自定义头要求同源页面主动发起，普通跨站表单无法开始或解除绑定。
    home = directory(channel)
    if not enabled() or not home or request.headers.get("x-travel-source") != "settings":
        raise HTTPException(403, "请从个人中心操作。")
    return home


@router.post("/{channel}")
async def start(request: Request, channel: Channel) -> Binding:
    home = checked(request, channel)
    current = status(channel)
    if home in jobs or current.state in ("disabled", "connected"):
        return current
    now = monotonic()
    while starts and now - starts[0] >= 60:
        starts.popleft()
    # 服务器内存有限，全站最多同时启动两个登录任务。重复点击复用当前任务。
    if len(jobs) >= 2 or len(starts) >= 10:
        raise HTTPException(429, "扫码人数较多，请稍后再试。")
    starts.append(now)
    states[home] = Binding(state="starting")
    jobs[home] = asyncio.create_task(_run(home, channel))
    return states[home]


@router.delete("/{channel}")
async def disconnect(request: Request, channel: Channel, cancel_only: bool = False) -> Binding:
    home = checked(request, channel)
    # 扫码完成和“取消”可能同时发生。取消等待不得变成解除已经完成的绑定。
    if cancel_only and connected(home):
        return Binding(state="connected")
    task = jobs.get(home)
    if task:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        jobs.pop(home, None)
    async with lock(home):
        if cancel_only and connected(home):
            return Binding(state="connected")
        states.pop(home, None)
        expire(home)
        if home.exists():
            await asyncio.to_thread(shutil.rmtree, home)
    return Binding(state="off")
