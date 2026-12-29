"""独立 dp-mcp 只读适配器。只保留商户公开字段，不把浏览器状态、作者或原始异常传给模型。"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Literal

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import CallToolResult
from pydantic import BaseModel, Field, ValidationError

# 搜索结果与详情只按同一点评门店链接合并，不能用相似店名跨分店补数据。
class Restaurant(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    url: str = Field(pattern=r"^https://www\.dianping\.com/shop/[A-Za-z0-9_-]{1,80}$")
    category: str | None = Field(None, max_length=60)
    region: str | None = Field(None, max_length=80)
    address: str | None = Field(None, max_length=180)
    rating: str | None = Field(None, max_length=16)
    averagePrice: str | None = Field(None, max_length=32)
    reviewCount: str | None = Field(None, max_length=32)
    openingHours: str | None = Field(None, max_length=120)
    # 只认工具明确返回的门店信息。旧版工具未提供时一律未知，不从菜名推断。
    highChair: bool | None = Field(None, strict=True)
    allergenInfo: str | None = Field(None, max_length=240)
    veganInfo: str | None = Field(None, max_length=240)
    dishes: list[str] = Field(default_factory=list, max_length=4)


class DiningQuery(BaseModel):
    city: str
    keyword: str


class DiningResult(BaseModel):
    query: DiningQuery
    state: Literal["found", "login_required", "verification_required", "unavailable", "empty", "unsupported", "disconnected"]
    shops: list[Restaurant] = Field(default_factory=list, max_length=3)

    @property
    def summary(self) -> str:
        """错误提示由本机生成，不能使用第三方返回的登录地址和调试日志。"""
        return {
            "found": f"{self.query.city} · 大众点评 {len(self.shops)} 家候选餐厅",
            "login_required": "大众点评登录已失效，请重新连接后再查。",
            "disconnected": "当前未接入大众点评，无法核实门店资料。",
            "verification_required": "大众点评需要完成安全验证后再查。",
            "unavailable": "暂时无法读取大众点评，稍后可重试。",
            "empty": "未读取到可核实的餐厅。",
            "unsupported": f"当前点评工具暂不支持{self.query.city}。",
        }[self.state]


def parse_search(query: DiningQuery, response: CallToolResult) -> DiningResult:
    """逐家校验。丢弃异常链接和重复门店，单条坏数据不影响其余候选。"""
    body = response.structuredContent or {}
    result = DiningResult(query=query, state="unavailable")
    if response.isError:
        if body.get("state") in ("login_required", "verification_required"):
            result.state = body["state"]
        return result
    if not isinstance(body.get("city"), dict) or body["city"].get("name") != query.city:
        return result
    if body.get("keyword") != query.keyword or not isinstance(body.get("results"), list):
        return result
    seen = set()
    for item in body["results"]:
        try:
            shop = Restaurant.model_validate(item)
        except ValidationError:
            continue
        if shop.url not in seen:
            result.shops.append(shop)
            seen.add(shop.url)
        if len(result.shops) == 3:
            break
    result.state = "found" if seen else "empty"
    return result


async def enrich(client: ClientSession, shop: Restaurant) -> Restaurant:
    """按门店链接和全名核对详情。点评星形图标不能代替真实数字评分。"""
    response = await client.call_tool("get_place_details", {"shop": shop.url, "reviewLimit": 0})
    if response.isError:
        return shop
    detail = Restaurant.model_validate(response.structuredContent)
    if detail.url != shop.url or detail.name != shop.name:
        return shop
    fields = detail.model_dump(exclude_none=True, exclude_defaults=True, exclude={"name", "url", "category"})
    return shop.model_copy(update=fields)


async def enrich_candidates(client: ClientSession, result: DiningResult) -> None:
    """共享页面只能逐家读取。给每家独立时限，详情不可读时保留已校验的列表字段。"""
    for index, shop in enumerate(result.shops):
        try:
            async with asyncio.timeout(5):
                result.shops[index] = await enrich(client, shop)
        except Exception:
            # 不能因首家失败就放弃其他候选。取消信号由外层处理，所有查询仍受 26 秒总时限约束。
            continue


class Dianping:
    """单个专用浏览器目录同时只允许一个查询，取消或超时后由 MCP 上下文关闭进程。"""

    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self.server = StdioServerParameters(
            command="node", args=[str(Path.cwd() / ".tmp/dianping/dp-mcp/dist/index.js")],
            env={"DP_PROFILE_DIR": str(Path.home() / ".dianping-mcp/travel-agent-profile"),
                 "DP_HEADLESS": "true", "DP_NAVIGATION_TIMEOUT_MS": "8000"},
        )

    async def search(self, query: DiningQuery) -> DiningResult:
        from .browser_identity import directory, enabled, TOOLS
        from .source_accounts import connected, expire, lock, private_env
        if not enabled():
            return await self._search(query, self.server)
        home = directory("dianping")
        if not home or not connected(home):
            return DiningResult(query=query, state="login_required")
        async with lock(home):
            if not connected(home):
                return DiningResult(query=query, state="login_required")
            # 进程参数只属于本轮查询，禁止覆盖共享 provider 的环境变量和浏览器路径。
            server = StdioServerParameters(command=str(TOOLS/"bin/node"),
                args=[str(TOOLS/"srcpkg/dist/index.js")],
                env={**private_env(home), "DP_NAVIGATION_TIMEOUT_MS":"10000"})
            result = await self._search(query, server)
            if result.state in ("login_required", "verification_required"):
                expire(home)
            return result

    async def _search(self, query: DiningQuery, server: StdioServerParameters) -> DiningResult:
        # 排队、浏览器启动、搜索与详情共用时限。详情失败不能丢失已经拿到的列表。
        result = DiningResult(query=query, state="unavailable")
        try:
            with open(os.devnull, "w") as stderr:
                async with asyncio.timeout(26), self.lock:
                    async with stdio_client(server, errlog=stderr) as streams, ClientSession(*streams) as client:
                        await client.initialize()
                        response = await client.call_tool("search_places", {**query.model_dump(), "limit": 3})
                        result = parse_search(query, response)
                        await enrich_candidates(client, result)
        except Exception:
            # MCP 子进程退出、异常组和字段变化均为可恢复故障。CancelledError 保持向上传递。
            pass
        return result
