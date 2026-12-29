from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
import random
from pathlib import Path
import shlex
import tempfile
from typing import Any, Protocol

from pydantic import BaseModel, Field

from travel_agent.agent_models import PhotoSpotRecommendation, XhsNoteExample
from travel_agent.models import TripRequest


from travel_agent.xhs_cli import XhsCliResearchProvider, XhsResearchUnavailableError, cover_url


class XhsResearchProvider(Protocol):
    async def search_photo_examples(
        self,
        *,
        request: TripRequest,
        traveler_profile: str,
        max_spots: int = 4,
    ) -> list[PhotoSpotRecommendation]:
        ...


from travel_agent.xhs_http import XhsHttpResearchProvider


def default_xhs_research_provider() -> XhsResearchProvider | XhsHttpResearchProvider:
    # 生产禁止退回有共享凭据的 HTTP 或旧版服务。
    from .browser_identity import enabled
    if enabled():
        return XhsCliResearchProvider()
    # HTTP 服务与旧 JSON-RPC 后端使用独立配置，保留既有部署的默认行为。
    if endpoint := os.getenv("XHS_HTTP_ENDPOINT", "").strip():
        return XhsHttpResearchProvider(endpoint)
    if os.getenv("XHS_MCP_ENDPOINT", "").strip():
        return XhsMcpResearchProvider()
    return XhsCliResearchProvider()


class XhsMcpResearchProvider:
    def __init__(
        self,
        endpoint: str | None = None,
        timeout_seconds: float | None = None,
        max_results: int | None = None,
    ) -> None:
        self.endpoint = endpoint if endpoint is not None else os.getenv("XHS_MCP_ENDPOINT", "").strip()
        self.timeout_seconds = timeout_seconds or float(os.getenv("XHS_MCP_TIMEOUT_SECONDS", "15"))
        self.max_results = max_results or int(os.getenv("XHS_MCP_MAX_RESULTS", "3"))

    async def search_photo_examples(
        self,
        *,
        request: TripRequest,
        traveler_profile: str,
        max_spots: int = 4,
    ) -> list[PhotoSpotRecommendation]:
        if not self.endpoint:
            raise XhsResearchUnavailableError("缺少 XHS_MCP_ENDPOINT，无法调用小红书 MCP。")
        # 检索词只描述目的地，结果仅引用确实返回的笔记，不拼接预设机位和拍摄时间。
        query = f"{request.destination} {self._profile_keyword(traveler_profile)} 打卡 拍照"
        raw = await self._call_mcp("search", {"keyword": query, "limit": self.max_results})
        return _photo_references(self._parse_note_examples(raw), min(max_spots, self.max_results))

    async def _call_mcp(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        try:
            import httpx
        except ImportError as exc:  # pragma: no cover - project dependency supplies httpx in dev
            raise XhsResearchUnavailableError("缺少 httpx，无法调用小红书 MCP。") from exc
        payload = {
            "jsonrpc": "2.0",
            "id": f"xhs_{int(datetime.now(timezone.utc).timestamp() * 1000)}",
            "method": method,
            "params": params,
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds, trust_env=False) as client:
                response = await client.post(self.endpoint, json=payload)
                response.raise_for_status()
                data = response.json()
        except (httpx.HTTPError, TimeoutError, asyncio.TimeoutError) as exc:
            raise XhsResearchUnavailableError(f"小红书 MCP 调用失败：{exc}") from exc
        if isinstance(data, dict) and data.get("error"):
            raise XhsResearchUnavailableError(f"小红书 MCP 返回错误：{data['error']}")
        result = data.get("result", data) if isinstance(data, dict) else data
        if not isinstance(result, dict):
            return {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}]}
        return result

    def _parse_note_examples(self, raw: dict[str, Any]) -> list[XhsNoteExample]:
        payload = self._extract_json_payload(raw)
        notes = self._extract_notes(payload)
        examples: list[XhsNoteExample] = []
        for note in notes[: self.max_results]:
            if not isinstance(note, dict):
                continue
            title = str(note.get("title") or note.get("display_title") or note.get("desc") or "小红书打卡参考")
            author = note.get("author") or note.get("user") or note.get("user_info") or {}
            author_name = author.get("nickname") if isinstance(author, dict) else author
            note_id = str(note.get("id") or note.get("note_id") or note.get("noteId") or "")
            url = str(note.get("url") or note.get("share_url") or note.get("link") or "")
            if not url and note_id:
                url = f"https://www.xiaohongshu.com/explore/{note_id}"
            cover_url = self._cover_url(note)
            if not url:
                continue
            examples.append(
                XhsNoteExample(
                    title=title,
                    author=str(author_name) if author_name else None,
                    url=url,
                    cover_url=cover_url,
                    note_id=note_id or None,
                    source="xiaohongshu",
                )
            )
        return examples

    def _extract_json_payload(self, raw: dict[str, Any]) -> Any:
        if "content" not in raw:
            return raw
        texts = [
            item.get("text", "")
            for item in raw.get("content", [])
            if isinstance(item, dict) and item.get("type") == "text"
        ]
        for text in texts:
            try:
                return json.loads(str(text))
            except json.JSONDecodeError:
                continue
        return {"notes": []}

    @staticmethod
    def _extract_notes(payload: Any) -> list[Any]:
        if isinstance(payload, list):
            return payload
        if not isinstance(payload, dict):
            return []
        for key in ("notes", "items", "data", "result", "list"):
            value = payload.get(key)
            if isinstance(value, list):
                return value
            if isinstance(value, dict):
                nested = XhsMcpResearchProvider._extract_notes(value)
                if nested:
                    return nested
        return []

    _cover_url = staticmethod(cover_url)

    @staticmethod
    def _profile_keyword(traveler_profile: str) -> str:
        return {
            "family_with_kids": "亲子",
            "couple": "情侣",
            "friends": "朋友",
            "elderly": "长辈",
            "solo": "独行",
        }.get(traveler_profile, "旅行")


def _sign_xhshow_headers_post(*, uri: str, cookies: str, payload: dict[str, Any]) -> dict[str, str]:
    try:
        from xhshow import Xhshow
    except ImportError as exc:  # pragma: no cover - depends on environment packaging
        raise XhsResearchUnavailableError("缺少 xhshow 依赖，无法直连小红书搜索。") from exc

    client = Xhshow()
    headers = client.sign_headers_post(uri=uri, cookies=cookies, payload=payload)
    return {
        "X-S": str(headers.get("x-s", "")),
        "X-T": str(headers.get("x-t", "")),
        "x-S-Common": str(headers.get("x-s-common", "")),
        "X-B3-Traceid": str(headers.get("x-b3-traceid", "")),
    }


def _xhshow_public_user_agent() -> str:
    try:
        from xhshow.config import CryptoConfig

        return str(CryptoConfig().PUBLIC_USERAGENT)
    except Exception:
        return "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36 Edg/142.0.0.0"


class XhshowXhsSearchProvider:
    def __init__(
        self,
        *,
        cookies: str | None = None,
        timeout_seconds: float | None = None,
        max_results: int | None = None,
    ) -> None:
        self.cookies = cookies if cookies is not None else (
            os.getenv("XHS_COOKIES", "").strip() or os.getenv("MEDIA_CRAWLER_XHS_COOKIES", "").strip()
        )
        self.timeout_seconds = timeout_seconds or float(os.getenv("XHS_SEARCH_TIMEOUT_SECONDS", "8"))
        self.max_results = max_results or int(os.getenv("XHS_SEARCH_MAX_RESULTS", os.getenv("XHS_MCP_MAX_RESULTS", "3")))
        self.host = os.getenv("XHS_SEARCH_BASE_URL", "https://edith.xiaohongshu.com").rstrip("/")

    async def search_photo_examples(
        self,
        *,
        request: TripRequest,
        traveler_profile: str,
        max_spots: int = 4,
    ) -> list[PhotoSpotRecommendation]:
        if not self.cookies:
            raise XhsResearchUnavailableError("缺少 XHS_COOKIES，无法直连小红书搜索。")
        query = f"{request.destination} {XhsMcpResearchProvider._profile_keyword(traveler_profile)} 打卡 拍照"
        payload = {
            "keyword": query,
            "page": 1,
            "page_size": min(self.max_results, 20),
            "search_id": self._search_id(query),
            "sort": "popularity_descending",
            "note_type": 0,
            "ext_flags": [],
            "image_formats": ["jpg", "webp", "avif"],
        }
        notes = await self._search_notes(payload)
        examples = self._parse_note_examples(notes)
        if not examples:
            return []
        return _photo_references(examples, min(max_spots, self.max_results))

    async def _search_notes(self, payload: dict[str, Any]) -> list[Any]:
        try:
            import httpx
        except ImportError as exc:  # pragma: no cover - project dependency supplies httpx in dev
            raise XhsResearchUnavailableError("缺少 httpx，无法直连小红书搜索。") from exc

        uri = "/api/sns/web/v1/search/notes"
        signed_headers = _sign_xhshow_headers_post(uri=uri, cookies=self.cookies, payload=payload)
        signed_headers = {
            "X-S": signed_headers.get("X-S") or signed_headers.get("x-s", ""),
            "X-T": signed_headers.get("X-T") or signed_headers.get("x-t", ""),
            "x-S-Common": signed_headers.get("x-S-Common") or signed_headers.get("x-s-common", ""),
            "X-B3-Traceid": signed_headers.get("X-B3-Traceid") or signed_headers.get("x-b3-traceid", ""),
        }
        headers = {
            "User-Agent": _xhshow_public_user_agent(),
            "Content-Type": "application/json",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Cache-Control": "no-cache",
            "Origin": "https://www.xiaohongshu.com",
            "Pragma": "no-cache",
            "Priority": "u=1, i",
            "Referer": "https://www.xiaohongshu.com/",
            "Sec-Ch-Ua": '"Chromium";v="142", "Microsoft Edge";v="142", "Not_A Brand";v="99"',
            "Sec-Ch-Ua-Mobile": "?0",
            "Sec-Ch-Ua-Platform": '"Windows"',
            "Sec-Fetch-Dest": "empty",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "same-site",
            "Cookie": self.cookies,
            **signed_headers,
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds, trust_env=False) as client:
                response = await client.post(
                    f"{self.host}{uri}",
                    data=json.dumps(payload, separators=(",", ":"), ensure_ascii=False),
                    headers=headers,
                )
                response.raise_for_status()
                data = response.json()
        except Exception as exc:
            raise XhsResearchUnavailableError(f"小红书 xhshow 搜索失败：{exc}") from exc

        if not isinstance(data, dict) or not data.get("success"):
            raise XhsResearchUnavailableError(f"小红书 xhshow 搜索返回异常：{data}")
        payload_data = data.get("data") or {}
        items = payload_data.get("items") if isinstance(payload_data, dict) else []
        return items if isinstance(items, list) else []

    def _parse_note_examples(self, notes: list[Any]) -> list[XhsNoteExample]:
        examples: list[XhsNoteExample] = []
        for item in notes:
            if not isinstance(item, dict) or item.get("model_type") in {"rec_query", "hot_query"}:
                continue
            note = item.get("note_card") if isinstance(item.get("note_card"), dict) else item
            note_id = str(item.get("id") or note.get("note_id") or note.get("id") or "")
            url = str(note.get("url") or note.get("share_url") or note.get("link") or "")
            if not url and note_id:
                url = f"https://www.xiaohongshu.com/explore/{note_id}"
                xsec_token = item.get("xsec_token")
                xsec_source = item.get("xsec_source")
                if xsec_token and xsec_source:
                    url = f"{url}?xsec_token={xsec_token}&xsec_source={xsec_source}"
            if not url:
                continue
            author = note.get("user") or note.get("author") or {}
            author_name = author.get("nickname") if isinstance(author, dict) else author
            title = str(note.get("display_title") or note.get("title") or note.get("desc") or "小红书打卡参考")
            examples.append(
                XhsNoteExample(
                    title=title,
                    author=str(author_name) if author_name else None,
                    url=url,
                    cover_url=XhsMcpResearchProvider._cover_url(note),
                    note_id=note_id or None,
                    source="xiaohongshu",
                )
            )
            if len(examples) >= self.max_results:
                break
        return examples

    @staticmethod
    def _search_id(query: str | None = None) -> str:
        del query
        number = (int(datetime.now(timezone.utc).timestamp() * 1000) << 64) + int(random.uniform(0, 2147483646))
        alphabet = "0123456789abcdefghijklmnopqrstuvwxyz"
        if number == 0:
            return "0"
        result = ""
        while number:
            number, remainder = divmod(number, 36)
            result = alphabet[remainder] + result
        return result


class MediaCrawlerXhsResearchProvider:
    def __init__(
        self,
        command: str | list[str] | None = None,
        root_path: str | Path | None = None,
        output_path: str | Path | None = None,
        timeout_seconds: float | None = None,
        max_results: int | None = None,
    ) -> None:
        env_root = os.getenv("MEDIA_CRAWLER_XHS_ROOT", "").strip()
        self.root_path = Path(root_path or env_root).expanduser() if (root_path or env_root) else None
        configured_command = command if command is not None else os.getenv("MEDIA_CRAWLER_XHS_COMMAND", "").strip()
        if isinstance(configured_command, str):
            self.command = shlex.split(configured_command) if configured_command else []
        else:
            self.command = configured_command
        if not self.command and self.root_path:
            self.command = self._default_command_template()
        env_output = os.getenv("MEDIA_CRAWLER_XHS_OUTPUT_PATH", "").strip()
        self.output_path = Path(output_path or env_output) if (output_path or env_output) else None
        self.timeout_seconds = timeout_seconds or float(os.getenv("MEDIA_CRAWLER_XHS_TIMEOUT_SECONDS", "120"))
        self.max_results = max_results or int(os.getenv("MEDIA_CRAWLER_XHS_MAX_RESULTS", "3"))

    async def search_photo_examples(
        self,
        *,
        request: TripRequest,
        traveler_profile: str,
        max_spots: int = 4,
    ) -> list[PhotoSpotRecommendation]:
        if not self.command:
            return []
        output_path = self.output_path or Path(tempfile.gettempdir()) / "travel_agent_media_crawler_xhs"
        keyword = f"{request.destination} {self._profile_keyword(traveler_profile)} 打卡 拍照"
        command = self._render_command(keyword=keyword, output_path=output_path)
        try:
            process = await asyncio.create_subprocess_exec(
                *command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(self.root_path) if self.root_path else None,
            )
            await asyncio.wait_for(process.communicate(), timeout=self.timeout_seconds)
        except (OSError, TimeoutError, asyncio.TimeoutError):
            return []
        if process.returncode != 0 or not output_path.exists():
            return []
        examples = self._parse_output_examples(output_path)
        if not examples:
            return []
        return _photo_references(examples, min(max_spots, self.max_results))

    def _parse_jsonl_output(self, output_path: Path) -> list[XhsNoteExample]:
        examples: list[XhsNoteExample] = []
        if not output_path.exists():
            return examples
        for line in output_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                note = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(note, dict):
                continue
            example = self._note_to_example(note)
            if example:
                examples.append(example)
            if len(examples) >= self.max_results:
                break
        return examples

    def _parse_output_examples(self, output_path: Path) -> list[XhsNoteExample]:
        if output_path.is_file():
            return self._parse_jsonl_output(output_path)
        candidates = sorted(
            output_path.glob("xhs/jsonl/search_contents_*.jsonl"),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        if not candidates:
            candidates = sorted(
                output_path.glob("**/search_contents_*.jsonl"),
                key=lambda path: path.stat().st_mtime,
                reverse=True,
            )
        if not candidates:
            return []
        return self._parse_jsonl_output(candidates[0])

    def _render_command(self, *, keyword: str, output_path: Path) -> list[str]:
        replacements = {
            "{keyword}": keyword,
            "{output_path}": str(output_path),
            "{limit}": str(self.max_results),
        }
        rendered: list[str] = []
        for part in self.command:
            value = part
            for token, replacement in replacements.items():
                value = value.replace(token, replacement)
            rendered.append(value)
        return rendered

    def _default_command_template(self) -> list[str]:
        cookies = os.getenv("MEDIA_CRAWLER_XHS_COOKIES", "").strip()
        login_type = "cookie" if cookies else os.getenv("MEDIA_CRAWLER_XHS_LOGIN_TYPE", "qrcode")
        command = [
            "uv",
            "run",
            "main.py",
            "--platform",
            "xhs",
            "--lt",
            login_type,
            "--type",
            "search",
            "--keywords",
            "{keyword}",
            "--save_data_option",
            "jsonl",
            "--save_data_path",
            "{output_path}",
            "--crawler_max_notes_count",
            "{limit}",
            "--get_comment",
            "false",
        ]
        if cookies:
            command.extend(["--cookies", cookies, "--headless", "true"])
        return command

    def _note_to_example(self, note: dict[str, Any]) -> XhsNoteExample | None:
        note_id = str(note.get("note_id") or note.get("id") or note.get("noteId") or "")
        url = str(note.get("note_url") or note.get("url") or note.get("share_url") or note.get("link") or "")
        if not url and note_id:
            url = f"https://www.xiaohongshu.com/explore/{note_id}"
        if not url:
            return None
        title = str(note.get("title") or note.get("display_title") or note.get("desc") or "小红书打卡参考")
        author = note.get("nickname") or note.get("user_nickname") or note.get("author") or note.get("user")
        if isinstance(author, dict):
            author = author.get("nickname")
        return XhsNoteExample(
            title=title,
            author=str(author) if author else None,
            url=url,
            cover_url=XhsMcpResearchProvider._cover_url(note),
            note_id=note_id or None,
            source="xiaohongshu",
        )

    @staticmethod
    def _profile_keyword(traveler_profile: str) -> str:
        return XhsMcpResearchProvider._profile_keyword(traveler_profile)


def _photo_references(examples: list[XhsNoteExample], limit: int) -> list[PhotoSpotRecommendation]:
    """搜索摘要只能证明笔记存在。具体机位、光线、姿势和路线需基于正文另行判断。"""
    return [PhotoSpotRecommendation(spot_name=note.title, best_time="", pose_idea="",
                                    route_hint="具体机位请核对原笔记。", xhs_examples=[note])
            for note in examples[:limit]]
