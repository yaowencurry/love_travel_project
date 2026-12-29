"""固定供应商的 MCP Streamable HTTP 客户端。按端点选择只读工具，区分业务错误与空结果。"""

import asyncio
import json
from contextvars import ContextVar
from collections import OrderedDict
from time import monotonic
from typing import Any

import httpx
from pydantic import BaseModel, Field, ValidationError

from .models import Kind, Results, Search

URL = "https://ext-agent-api.trip.com/mcp"
TRIVAGO = "https://mcp.trivago.com/mcp"
BREK = "https://mcp.brek.com/mcp"
# 端点、品类、是否查详情决定工具名。用户文本和供应商声明都不能指定下单工具。
HOTEL_TOOLS = {
    (TRIVAGO, False): "trivago-accommodation-radius-search",
    (BREK, False): "search_accommodations",
    (BREK, True): "get_accommodation_offers",
}
TOOLS: dict[Kind, str] = {
    "hotel": "search_hotels",
    "train": "search_trains",
    "flight": "search_flights",
}
VERSION = "2025-11-25"
# 每次查询独立传递截止时刻，排队和跨来源降级消耗同一时限。详情不能拖垮已返回的列表。
search_deadline: ContextVar[float | None] = ContextVar("search_deadline", default=None)


class SearchError(Exception):
    """对外只传中文分类，禁止返回上游原文、请求标识和凭据。"""


class QuoteUnavailable(SearchError):
    """请求条件有效，但供应方没有完成查价。与参数校验失败、明确零结果分开处理。"""


class ToolNotListed(QuoteUnavailable):
    """供应商本轮没有开放工具。不能将其描述为查过但没有房源。"""


class ToolContent(BaseModel):
    # MCP 在工具未开放时仅返回文本错误，不带 structuredContent。
    type: str
    text: str = ""


class Business(BaseModel):
    businessStatus: str = ""


class Structured(BaseModel):
    meta: Business
    data: dict[str, Any] | None = None
    code: str | int = ""
    message: str = ""


class RpcResult(BaseModel):
    structuredContent: Structured | None = None
    isError: bool = False
    content: list[ToolContent] = Field(default_factory=list)

    def check_availability(self, kind: Kind) -> None:
        """仅识别供应方明确返回的不可用状态，不把普通无结果解释为服务故障。"""
        if self.isError and any(
            item.type == "text" and item.text.strip().casefold() == "tool is unavailable"
            for item in self.content
        ):
            label = {"hotel": "酒店", "flight": "航班", "train": "列车"}[kind]
            raise QuoteUnavailable(f"Trip.com 暂时无法提供{label}报价，请稍后重试。")


def decode(response: httpx.Response, request_id: int) -> dict[str, Any]:
    """识别 JSON 与 SSE 两种标准传输，只接收对应请求的结果事件。"""
    if response.status_code == 429:
        raise SearchError("查询频繁，请稍后重试。")
    response.raise_for_status()
    if len(response.content) > 4_000_000:
        raise SearchError("报价内容过大，请缩小范围后再查。")
    if "text/event-stream" in response.headers.get("content-type", ""):
        events = response.text.replace("\r\n", "\n").split("\n\n")
        records = [
            "\n".join(
                x[5:].strip() for x in chunk.splitlines() if x.startswith("data:")
            )
            for chunk in events
        ]
    else:
        records = [response.text]
    for raw in records:
        if not raw:
            continue
        obj = json.loads(raw)
        if (
            isinstance(obj, dict)
            and obj.get("id") == request_id
            and isinstance(obj.get("result"), dict)
        ):
            return obj["result"]
    raise SearchError("暂时无法确认报价，请稍后重试。")


async def tools_call(url: str, kind: Kind, arguments: dict[str, Any], *, details: bool = False) -> dict[str, Any]:
    """建立短会话，协议协商后再查询。全程不转发浏览器 Cookie 或模型密钥。"""
    if url in (TRIVAGO, BREK):
        if kind != "hotel" or (url, details) not in HOTEL_TOOLS:
            raise ToolNotListed("该来源不支持此类查询。")
        tool = HOTEL_TOOLS[url, details]
    else:
        tool = "get_offer_details" if details and kind == "hotel" else TOOLS[kind]
    headers = {"Accept": "application/json, text/event-stream"}
    async with httpx.AsyncClient(
        timeout=12, trust_env=False, follow_redirects=False, headers=headers
    ) as client:
        init = await client.post(
            url,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "travel-journal", "version": "1.0"},
                },
            },
        )
        protocol = decode(init, 1).get("protocolVersion")
        if protocol not in {VERSION, "2025-06-18", "2025-03-26"}:
            raise SearchError("报价服务版本暂不兼容。")
        client.headers["MCP-Protocol-Version"] = protocol
        if session := init.headers.get("mcp-session-id"):
            client.headers["Mcp-Session-Id"] = session
        ack = await client.post(
            url, json={"jsonrpc": "2.0", "method": "notifications/initialized"}
        )
        ack.raise_for_status()
        # 只对本次会话明确列出的品类发送参数，缺失时不把查询条件发给该端点。
        listing = await client.post(
            url, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}
        )
        tools = decode(listing, 2).get("tools") or []
        if not any(isinstance(t, dict) and t.get("name") == tool for t in tools):
            raise ToolNotListed("该来源暂未开放此类查询。")
        res = await client.post(
            url,
            json={
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": tool, "arguments": arguments},
            },
        )
        return decode(res, 3)


async def call(kind: Kind, arguments: dict[str, Any]) -> Structured:
    """Trip.com 的业务状态与备用服务不同，分别校验。"""
    rpc = RpcResult.model_validate(await tools_call(URL, kind, arguments))
    rpc.check_availability(kind)
    data = rpc.structuredContent
    if data and (
        "RATE_LIMIT" in str(data.code) or "too many" in data.message.lower()
    ):
        raise SearchError("查询频繁，请稍后重试。")
    if (
        rpc.isError
        or not data
        or data.meta.businessStatus != "SUCCESS"
        or data.data is None
    ):
        raise SearchError("Trip.com 未能提供报价，请核对地点和日期后重试。")
    return data



class Provider:
    """相同条件的短期缓存只存公开候选，无姓名或行程。失败不入缓存。"""

    def __init__(self):
        self.lock = asyncio.Lock()
        # 同类请求依次核对缓存；火车与飞机可重叠等待，各自仍受全局发起间隔限制。
        self.channels={kind:asyncio.Lock() for kind in TOOLS}
        self.cache: OrderedDict[str, tuple[float, Results]] = OrderedDict()
        self.last = 0.0

    async def search(self, q: Search, refresh: bool = False, *, trip_only: bool = False) -> Results:
        from .adapters import arguments, normalize

        args = arguments(q)
        key = ("trip:" if trip_only else "auto:") + q.model_dump_json()
        deadline = asyncio.get_running_loop().time() + 25
        token = search_deadline.set(deadline)
        try:
            async with asyncio.timeout_at(deadline), self.channels[q.kind]:
                cached = self.cache.get(key)
                if cached and not refresh and monotonic() - cached[0] < 180:
                    return cached[1].model_copy(deep=True, update={"cached": True})
                async with self.lock:
                    await asyncio.sleep(max(0, self.last + 1 - monotonic()))
                    self.last = monotonic()
                # 为备用来源保留时间。正常空和工具不可用分别处理，用户指定平台时不切换。
                try:
                    async with asyncio.timeout(7):
                        raw = await call(q.kind, args)
                        result = normalize(q, raw)
                except (SearchError, httpx.HTTPError, TimeoutError, ValueError) as failure:
                    if trip_only:
                        if isinstance(failure, ToolNotListed):
                            raise ToolNotListed("Trip.com 本次未开放该查询工具，未取得报价。可取消平台限制后再查。") from None
                        raise SearchError("Trip.com 暂无可核实报价。可去掉平台限制后重新查价。") from None
                    result = await alternate(q)
                    note = "Trip.com 未开放该工具。" if isinstance(failure, ToolNotListed) else "Trip.com 本次查询未成功。"
                    result = result.model_copy(update={"notices": [note, *result.notices][:12]})
                else:
                    # 只在酒店查询得到正常空结果且允许其他来源时补查，仍受同一个总时限约束。
                    if q.kind == "hotel" and not trip_only and not result.offers:
                        try:
                            backup = await alternate(q)
                        except SearchError:
                            result.notices = ["Trip.com 未返回酒店，其他渠道未能核实。", *result.notices][:12]
                        else:
                            result = backup.model_copy(update={
                                "notices": ["Trip.com 未返回酒店，已补查其他渠道。", *backup.notices][:12]})
                if result.offers:
                    self.cache[key] = (monotonic(), result)
                    self.cache.move_to_end(key)
                    if len(self.cache) > 64:
                        self.cache.popitem(last=False)
                return result.model_copy(deep=True)
        except (httpx.TimeoutException, TimeoutError) as exc:
            raise QuoteUnavailable("查询超时，请稍后重试。") from exc
        except (
            httpx.HTTPError,
            ValidationError,
            ValueError,
            TypeError,
            KeyError,
            ArithmeticError,
        ) as exc:
            raise SearchError("无法核实报价，暂不计入预算。") from exc
        finally:
            search_deadline.reset(token)


async def alternate(q: Search) -> Results:
    """只向对应渠道发送必要字段。不传入用户文本、档案、第三方 Cookie 或密钥。"""
    from .railway import tickets
    from .routeanyday import search

    try:
        return await (tickets(q) if q.kind == "train" else search(q))
    except (httpx.HTTPError, ValueError, TypeError, KeyError, ArithmeticError, IndexError) as exc:
        label = {"flight": "航班", "train": "列车", "hotel": "酒店"}[q.kind]
        raise QuoteUnavailable(f"暂时无法核实{label}报价，请稍后重试。") from exc


provider = Provider()
