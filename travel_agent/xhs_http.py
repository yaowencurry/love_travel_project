"""读取已登录的本地小红书 HTTP 服务。搜索仅发现笔记，详情才提供证据。"""

import asyncio
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from travel_agent.agent_models import XhsNoteExample
from travel_agent.models import TripRequest
from travel_agent.note_queries import NoteTarget, latest_link, resolve_note_url, search_terms
from travel_agent.xhs_cli import NoteResearchResult


class XhsHttpResearchProvider:
    def __init__(self, endpoint: str, max_results: int = 3):
        self.endpoint = endpoint.rstrip("/")
        self.max_results = max_results

    async def research(self, request: TripRequest | NoteTarget, messages: list[str]) -> NoteResearchResult:
        result = NoteResearchResult()
        # 会话由本地服务管理。不要将小红书 cookie 复制到旅行助手。
        async with httpx.AsyncClient(base_url=self.endpoint, timeout=60, trust_env=False) as client:
            try:
                status = await self._status(client, messages)
                if not self._data(status)["is_logged_in"]:
                    return NoteResearchResult(outcome="not_authenticated", reason="not_authenticated")
                link = latest_link(messages)
                if link:
                    parsed = urlsplit(await resolve_note_url(link, 12))
                    candidates = [
                        {
                            "id": parsed.path.split("/")[-1],
                            "xsecToken": parse_qs(parsed.query).get("xsec_token", [""])[0],
                        }
                    ]
                else:
                    result.searched = True
                    response = await client.get(
                        "/api/v1/feeds/search", params={"keyword": search_terms(request, messages)}
                    )
                    candidates = self._data(response)["feeds"]
                # 排除联想词等非笔记卡片；个别详情失效时继续读取后续候选。
                candidates = [
                    item
                    for item in candidates
                    if isinstance(item, dict) and item.get("id") and item.get("modelType", "note") == "note"
                ]
                candidates = list(
                    {item["id"]: item for item in candidates if isinstance(item["id"], str)}.values()
                )
                result.candidates = len(candidates)
                from .briefing import normalize
                from .briefing.resilience import read_count

                target = read_count(normalize(messages), self.max_results)
                # 至多补两条，失效详情不占可读名额；始终受整个渠道超时约束。
                for item in candidates[: target + 2]:
                    if len(result.notes) >= target:
                        break
                    try:
                        note_id = item["id"]
                        token = item.get("xsecToken", "")
                        reply = await client.post(
                            "/api/v1/feeds/detail", json={"feed_id": note_id, "xsec_token": token}
                        )
                        note = self._data(reply)["data"]["note"]
                        body = note["desc"].strip()
                        if note["noteId"] != note_id or not body:
                            raise ValueError("详情不匹配")
                        query = urlencode({"xsec_token": token, "xsec_source": "pc_search"})
                        result.notes.append(
                            XhsNoteExample(
                                note_id=note_id,
                                title=note["title"],
                                url=f"https://www.xiaohongshu.com/explore/{note_id}?{query}",
                                excerpt=body[:1200],
                            )
                        )
                    except (httpx.HTTPError, KeyError, TypeError, ValueError, AttributeError):
                        result.reason = "unreadable_detail"
            except (httpx.HTTPError, KeyError, TypeError, ValueError, AttributeError):
                return result.model_copy(update={"outcome": "failed", "reason": "service_unavailable"})
        if result.reason:
            result.outcome = "partial" if result.notes else "failed"
        elif result.notes:
            result.outcome = "found"
        return result

    @staticmethod
    async def _status(client: httpx.AsyncClient, messages: list[str]) -> httpx.Response:
        """仅幂等登录探测的临时传输错误可以补一次。认证错误、限流和详情请求不重放。"""
        from .briefing import normalize
        from .briefing.resilience import no_retry

        try:
            return await client.get("/api/v1/login/status")
        except (httpx.ConnectError, httpx.ReadTimeout):
            if no_retry(normalize(messages)):
                raise
            await asyncio.sleep(0.2)
            return await client.get("/api/v1/login/status")

    @staticmethod
    def _data(response: httpx.Response) -> dict:
        """同时检查 HTTP 状态与服务状态，避免将接口异常记成零条结果。"""
        response.raise_for_status()
        envelope = response.json()
        if envelope.get("success") is not True:
            raise ValueError("小红书服务未返回成功")
        return envelope["data"]
