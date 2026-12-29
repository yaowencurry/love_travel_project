"""直连项目原有的 Exa 搜索服务。仅在无本地连接器的在线应用中启用。"""
import asyncio
import json
import httpx
from pydantic import BaseModel


class TextBlock(BaseModel):
    type: str
    text: str = ""


class SearchResult(BaseModel):
    content: list[TextBlock]
    isError: bool = False


class Response(BaseModel):
    id: int
    result: SearchResult


async def search_exa(query: str, limit: int, *, transport: httpx.AsyncBaseTransport | None = None) -> str:
    """兼容 SSE 和普通 JSON。遇到错误、缺失结果或超大响应时不把内部内容交给用户。"""
    headers = {"Accept": "application/json, text/event-stream"}
    body = {"jsonrpc":"2.0", "id":1, "method":"tools/call", "params":{
        "name":"web_search_exa", "arguments":{"query":query, "numResults":min(8,limit)}}}
    async with asyncio.timeout(9), httpx.AsyncClient(timeout=8, trust_env=False, transport=transport) as client:
        async with client.stream("POST", "https://mcp.exa.ai/mcp", headers=headers, json=body) as reply:
            reply.raise_for_status()
            buffer = bytearray()
            async for chunk in reply.aiter_bytes():
                buffer.extend(chunk)
                if len(buffer) > 1_000_000:
                    raise ValueError("检索结果过长")
            payload = buffer.decode()
            if "text/event-stream" in reply.headers.get("content-type",""):
                payload = next((line[5:].strip() for line in payload.splitlines() if line.startswith("data:")), "")
            envelope = Response.model_validate_json(payload)
            if envelope.id != 1 or envelope.result.isError:
                raise ValueError("检索服务未返回资料")
            return json.dumps(envelope.result.model_dump(), ensure_ascii=False)
