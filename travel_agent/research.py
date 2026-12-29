from __future__ import annotations

import asyncio
import httpx
from .exa import search_exa
from datetime import datetime, timezone
import json
import os
import re
import shutil
from typing import Protocol

from pydantic import BaseModel, Field

from travel_agent.models import TripRequest


class TravelReference(BaseModel):
    title: str
    url: str
    platform: str = "agent-reach"
    query: str
    summary: str
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class GuideTarget(BaseModel):
    """首轮只有明确的行程城市和天数，不为检索虚构出发地、人数、偏好或预算。"""

    destination: str
    days: int


class TravelResearchProvider(Protocol):
    async def search(self, request: TripRequest | GuideTarget) -> list[TravelReference]:
        ...


class AgentReachUnavailableError(RuntimeError):
    pass


class AgentReachResearchProvider:
    def __init__(
        self,
        command: str | None = None,
        timeout_seconds: float | None = None,
        max_results: int | None = None,
        *, allow_direct: bool = False,
    ) -> None:
        # 显式配置过其他渠道时不擅自切换检索服务。
        self.allow_direct = allow_direct and not command and not os.getenv("AGENT_REACH_COMMAND")
        self.command = command or os.getenv("AGENT_REACH_COMMAND", "mcporter")
        self.timeout_seconds = timeout_seconds or float(os.getenv("AGENT_REACH_TIMEOUT_SECONDS", "20"))
        self.max_results = max_results or int(os.getenv("AGENT_REACH_MAX_RESULTS", "8"))

    async def search(self, request: TripRequest | GuideTarget) -> list[TravelReference]:
        query = self._query_for_request(request)
        command_path = shutil.which(self.command)
        if not command_path and self.allow_direct:
            # 只发目的地与游玩天数，避免把出发地、旅客、原始对话或个人偏好发往搜索服务。
            query = f"{request.destination[:60]} {request.days}天 旅行攻略 景点 开放时间 官方"
            try:
                raw = await search_exa(query, self.max_results)
                return [ref for ref in self._parse_references(raw, query) if ref.url.startswith(("https://", "http://"))]
            except (httpx.HTTPError, TimeoutError, ValueError) as exc:
                raise AgentReachUnavailableError("暂时无法获取联网攻略") from exc
        if not command_path:
            raise AgentReachUnavailableError(
                f"Agent-Reach 上游检索命令不可用：{self.command}。"
                "请先运行 `npm install -g mcporter && mcporter config add exa https://mcp.exa.ai/mcp --scope home`。"
            )
        try:
            process = await asyncio.create_subprocess_exec(
                command_path,
                "call",
                "exa.web_search_exa",
                "--args",
                json.dumps({"query": query, "numResults": self.max_results}, ensure_ascii=False),
                "--output",
                "json",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError as exc:
            raise AgentReachUnavailableError(f"Agent-Reach 命令不可用：{self.command}") from exc

        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=self.timeout_seconds)
        except (TimeoutError, asyncio.CancelledError) as exc:
            # 用户暂停或取消并发检索时一并回收本轮子进程。
            if process.returncode is None:
                process.kill()
            await process.communicate()
            if isinstance(exc, asyncio.CancelledError):
                raise
            raise AgentReachUnavailableError("Agent-Reach 检索超时。") from exc

        if process.returncode != 0:
            detail = stderr.decode("utf-8", errors="ignore").strip() or f"exit {process.returncode}"
            raise AgentReachUnavailableError(
                f"Agent-Reach 上游检索失败：{detail}。"
                "请确认 Exa MCP 已配置：`mcporter config list` 应包含 exa。"
            )

        return self._parse_references(stdout.decode("utf-8", errors="ignore"), query)

    def _query_for_request(self, request: TripRequest | GuideTarget) -> str:
        if isinstance(request, GuideTarget):
            return f"{request.destination} {request.days}天 旅行攻略 景点 开放时间 官方"
        interests = " ".join(request.interests) if request.interests else "旅行"
        return f"{request.destination} {request.days}天 {request.travelers}人 {interests} 行程 攻略"

    def _parse_references(self, output: str, query: str, depth: int = 0) -> list[TravelReference]:
        output = output.strip()
        if not output:
            return []
        try:
            raw = json.loads(output)
        except json.JSONDecodeError:
            # 历史会话的摘要最多保留 800 字符，可能截在正文中间。只在能读出
            # 完整标题和 URL 时恢复来源；截断内容不尝试补写或拼成完整笔记。
            if output.startswith("{"):
                header = re.search(r'"text"\s*:\s*"(Title:[^"\n]*?\\nURL: https?://[^"\s\\]+)\\n', output)
                if header:
                    try:
                        output = json.loads('"' + header.group(1) + '"')
                    except json.JSONDecodeError:
                        pass
            return self._parse_text_references(output, query)

        if isinstance(raw, dict) and "content" in raw:
            # mcporter 有时会把 MCP 的 content 再序列化一次。逐层解开并按来源去重，
            # 避免将整段 JSON 引用成一篇游记，也限制异常嵌套的解析深度。
            if depth >= 4:
                return []
            unique: dict[str, TravelReference] = {}
            for item in raw["content"]:
                if isinstance(item, dict) and item.get("type") == "text":
                    for ref in self._parse_references(str(item.get("text", "")), query, depth + 1):
                        unique.setdefault(ref.url or ref.summary, ref)
            return list(unique.values())[:self.max_results]
        if not isinstance(raw, (dict, list)):
            return []
        items = raw if isinstance(raw, list) else raw.get("results", [])
        references: list[TravelReference] = []
        for item in items[: self.max_results]:
            if not isinstance(item, dict):
                continue
            references.append(
                TravelReference(
                    title=str(item.get("title") or item.get("name") or "Agent-Reach 参考"),
                    url=str(item.get("url") or item.get("link") or ""),
                    platform=str(item.get("platform") or item.get("source") or "agent-reach"),
                    query=str(item.get("query") or query),
                    summary=str(item.get("summary") or item.get("snippet") or item.get("content") or ""),
                )
            )
        return references

    def _parse_text_references(self, output: str, query: str) -> list[TravelReference]:
        blocks = [block.strip() for block in re.split(r"\n---\n|\n(?=Title:)", output) if block.strip()]
        references: list[TravelReference] = []
        for block in blocks[: self.max_results]:
            title = self._field_from_block(block, "Title") or "Agent-Reach 参考"
            url = self._field_from_block(block, "URL") or ""
            summary = self._summary_from_block(block)
            references.append(
                TravelReference(
                    title=title,
                    url=url,
                    platform="agent-reach/exa",
                    query=query,
                    summary=summary,
                )
            )
        if references:
            return references
        return [
            TravelReference(
                title="Agent-Reach 检索摘要",
                url="",
                platform="agent-reach/exa",
                query=query,
                summary=output[:600],
            )
        ]

    def _field_from_block(self, block: str, field: str) -> str | None:
        match = re.search(rf"^{re.escape(field)}:\s*(.+)$", block, flags=re.MULTILINE)
        return match.group(1).strip() if match else None

    def _summary_from_block(self, block: str) -> str:
        lines = []
        for line in block.splitlines():
            if re.match(r"^(Title|URL|Published|Author):", line):
                continue
            line = line.strip()
            if not line or line == "Highlights:" or line == "[...]":
                continue
            lines.append(line)
        return "\n".join(lines)[:800] or block[:800]
