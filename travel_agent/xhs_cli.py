"""小红书只读适配器。搜索卡片用于发现，只有详情正文能作为攻略依据。"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import re
import shlex
import sys
from typing import Any, Literal
import httpx
from pydantic import BaseModel, Field

from travel_agent.agent_models import PhotoSpotRecommendation, XhsNoteExample
from travel_agent.models import TripRequest
from travel_agent.note_queries import NoteTarget, latest_link, resolve_note_url, search_terms


class XhsResearchUnavailableError(RuntimeError):
    """外部资料不可用时允许行程继续生成。"""


class NoteResearchResult(BaseModel):
    """分开记录实际命令与产物；登录检查失败时搜索次数应为零。"""
    outcome: Literal["found", "empty", "not_authenticated", "failed", "partial"] = "empty"
    searched: bool = False
    candidates: int = 0
    notes: list[XhsNoteExample] = Field(default_factory=list)
    reason: str = ""


def cover_url(note: dict[str, Any]) -> str | None:
    for key in ("cover_url", "cover", "image", "image_url"):
        value = note.get(key)
        if isinstance(value, str) and value:
            return value
        if isinstance(value, dict):
            url = value.get("url") or value.get("url_default") or value.get("link")
            if url:
                return str(url)
    images = note.get("images") or note.get("image_list")
    if isinstance(images, list) and images:
        first = images[0]
        if isinstance(first, str):
            return first
        if isinstance(first, dict):
            url = first.get("url") or first.get("link")
            if url:
                return str(url)
    return None

class XhsCliResearchProvider:
    def __init__(
        self,
        *,
        command: str | list[str] | None = None,
        timeout_seconds: float | None = None,
        max_results: int | None = None,
    ) -> None:
        configured_command = command if command is not None else os.getenv("XHS_CLI_COMMAND", "").strip()
        if isinstance(configured_command, str):
            self.command = shlex.split(configured_command) if configured_command else self._default_command()
        else:
            self.command = configured_command
        self.timeout_seconds = timeout_seconds or float(os.getenv("XHS_CLI_TIMEOUT_SECONDS", "12"))
        self.max_results = max_results or int(os.getenv("XHS_CLI_MAX_RESULTS", os.getenv("XHS_MCP_MAX_RESULTS", "3")))

    async def research(self, request: TripRequest | NoteTarget, messages: list[str]) -> NoteResearchResult:
        """显式笔记链接走阅读；其余情况按目的地和用户最近表达的出游偏好检索。"""
        from .browser_identity import directory, enabled
        from .source_accounts import connected, expire, lock
        if not enabled():
            return await self._research(request, messages)
        home = directory("xhs")
        if not home or not connected(home):
            return NoteResearchResult(outcome="not_authenticated", reason="not_authenticated")
        async with lock(home):
            if not connected(home):
                return NoteResearchResult(outcome="not_authenticated", reason="not_authenticated")
            result = await self._research(request, messages)
            if result.outcome == "not_authenticated":
                expire(home)
            return result

    async def _research(self, request: TripRequest | NoteTarget, messages: list[str]) -> NoteResearchResult:
        # 登录校验、关键词检索和正文读取始终复用同一份请求身份。
        result = NoteResearchResult()
        try:
            status = await self._run_json([*self.command, "status", "--json"])
            if status.get("authenticated") is not True:
                raise XhsResearchUnavailableError("not_authenticated")
            link = latest_link(messages)
            if link:
                try:
                    url = await resolve_note_url(link, self.timeout_seconds)
                except (httpx.HTTPError, ValueError):
                    return NoteResearchResult(outcome="failed", reason="unreadable_share_link")
                candidates = [XhsNoteExample(title="用户提供的小红书笔记", url=url)]
            else:
                query = search_terms(request, messages)
                result.searched = True
                data = await self._run_json([*self.command, "search", query, "--sort", "popular",
                                             "--type", "all", "--page", "1", "--json"])
                if not isinstance(data.get("items"), list):
                    raise XhsResearchUnavailableError("unexpected_schema")
                candidates = self._parse_note_examples(data["items"])
            result.candidates = len(candidates)
            from .briefing import normalize
            from .briefing.resilience import read_count
            target = read_count(normalize(messages),self.max_results)
            for candidate in candidates[:target+2]:
                if len(result.notes) >= target:
                    break
                # 一个详情失效不影响其他笔记；只有正文可读时才向模型提供引用。
                try:
                    detail = await self._run_json([*self.command, "read", candidate.url, "--json"])
                    entries = detail.get("items")
                    entry = entries[0] if isinstance(entries, list) and entries else detail
                    card = entry.get("note_card", entry) if isinstance(entry, dict) else {}
                    body = card.get("desc") if isinstance(card, dict) else None
                    # 搜索结果与详情都带标识时强制比对，避免错位引用。
                    actual = (card.get("note_id") or card.get("noteId") or card.get("id")) if isinstance(card,dict) else None
                    if candidate.note_id and actual and candidate.note_id != str(actual):
                        result.reason = "mismatched_detail"
                        continue
                    if isinstance(body, str) and body.strip():
                        result.notes.append(candidate.model_copy(update={
                            "title": card.get("title") or candidate.title,
                            "excerpt": body.strip()[:600],
                        }))
                    else:
                        result.reason = "no_readable_text"
                except XhsResearchUnavailableError as error:
                    result.reason = str(error)
            if result.reason:
                result.outcome = "partial" if result.notes else "failed"
            elif result.notes:
                result.outcome = "found"
        except XhsResearchUnavailableError as error:
            result.reason = str(error)
            result.outcome = "not_authenticated" if result.reason == "not_authenticated" else "failed"
        return result

    async def search_photo_examples(self, *, request: TripRequest, traveler_profile: str,
                                    max_spots: int = 4) -> list[PhotoSpotRecommendation]:
        """兼容旧调用接口，用原文标题标识线索，不再关联到预置机位。"""
        result = await self.research(request, [])
        return self.as_spots(result)[:max_spots]

    @staticmethod
    def as_spots(result: NoteResearchResult) -> list[PhotoSpotRecommendation]:
        """保留旧模型输入结构；未从原文提取的时间和姿势留空。"""
        return [PhotoSpotRecommendation(spot_name=note.title, best_time="", pose_idea="",
                                        route_hint=note.excerpt or "", xhs_examples=[note])
                for note in result.notes]

    async def _run_json(self, command: list[str]) -> dict[str, Any]:
        """CLI 的非零退出也可能携带结构化错误；只传播错误码，不把凭据写进事件。"""
        try:
            process = await asyncio.create_subprocess_exec(*command, stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.PIPE, env=self._subprocess_env())
        except OSError as error:
            raise XhsResearchUnavailableError("cli_unavailable") from error
        try:
            stdout, _ = await asyncio.wait_for(process.communicate(), self.timeout_seconds)
        except (TimeoutError, asyncio.CancelledError) as error:
            if process.returncode is None:
                process.kill()
            await process.communicate()
            if isinstance(error, asyncio.CancelledError):
                raise
            raise XhsResearchUnavailableError("timeout") from error
        try:
            reply = json.loads(stdout)
        except (ValueError, UnicodeError) as error:
            raise XhsResearchUnavailableError("invalid_json") from error
        if not isinstance(reply, dict):
            raise XhsResearchUnavailableError("unexpected_schema")
        if process.returncode or not reply.get("ok"):
            error = reply.get("error")
            code = error.get("code") if isinstance(error, dict) else None
            raise XhsResearchUnavailableError(code if isinstance(code, str) and re.fullmatch("[a-z_]{1,48}", code) else "cli_error")
        if not isinstance(reply.get("data"), dict):
            raise XhsResearchUnavailableError("unexpected_schema")
        return reply["data"]

    def _subprocess_env(self) -> dict[str, str]:
        from .browser_identity import directory, enabled
        from .source_accounts import private_env
        if enabled():
            home = directory("xhs")
            if not home:
                raise XhsResearchUnavailableError("not_authenticated")
            return private_env(home)
        env = os.environ.copy()
        env.pop("NO_PROXY", None)
        env.pop("no_proxy", None)
        return env

    @staticmethod
    def _default_command() -> list[str]:
        candidates = [
            Path(sys.executable).resolve().parent / "xhs",
            Path.cwd() / ".venv" / "bin" / "xhs",
        ]
        for local_xhs in candidates:
            if local_xhs.exists():
                return [str(local_xhs)]
        return ["xhs"]

    def _parse_note_examples(self, notes: list[Any]) -> list[XhsNoteExample]:
        examples: list[XhsNoteExample] = []
        for item in notes:
            if not isinstance(item, dict) or item.get("model_type") in {"rec_query", "hot_query"}:
                continue
            example = self._note_to_example(item)
            # 一篇笔记在搜索结果中可能因追踪参数而重复出现。按稳定标识选第一个。
            if example and not any((prev.note_id or prev.url)==(example.note_id or example.url) for prev in examples):
                examples.append(example)
            if len(examples) >= self.max_results+2:
                break
        return examples

    def _note_to_example(self, item: dict[str, Any]) -> XhsNoteExample | None:
        note = item.get("note_card") if isinstance(item.get("note_card"), dict) else item
        note_id = str(item.get("id") or note.get("note_id") or note.get("id") or "")
        url = str(note.get("url") or note.get("share_url") or note.get("link") or "")
        if not url and note_id:
            xsec_token = item.get("xsec_token") or note.get("xsec_token")
            url = f"https://www.xiaohongshu.com/search_result/{note_id}"
            if xsec_token:
                url = f"{url}?xsec_token={xsec_token}&xsec_source=pc_search"
        if not url:
            return None
        author = note.get("user") or note.get("author") or {}
        author_name = author.get("nickname") if isinstance(author, dict) else author
        title = str(note.get("display_title") or note.get("title") or note.get("desc") or "").strip()
        if not title:
            return None
        return XhsNoteExample(
            title=title,
            author=str(author_name) if author_name else None,
            url=url,
            cover_url=cover_url(note),
            note_id=note_id or None,
            source="xiaohongshu",
        )


