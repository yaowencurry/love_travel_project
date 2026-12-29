"""旅行资料的工具选择层。只看到本轮请求和已授权的工具名，不读取服务器的共享行程。"""
from __future__ import annotations

import asyncio
import json
import re
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


class UserTool(StrEnum):
    LOCATION = "get_current_location"
    PROFILE = "get_user_profile"
    PREFERENCES = "get_travel_preferences"
    COMPANIONS = "get_travel_companions"
    HISTORY = "search_travel_history"
    REMEMBER = "update_user_memory"


# 工具定义由服务端维护。模型只能选工具，不允许它生成真实用户资料或指定存储位置。
PURPOSE = {
    UserTool.LOCATION: "本次起点、所在城市和时区。明确起点优先。",
    UserTool.PROFILE: "规划往返、计算交通时需要常住城市或惯用起点。",
    UserTool.PREFERENCES: "行程规划、选择玩法、餐饮、交通、酒店、消费档次与特殊需求。",
    UserTool.COMPANIONS: "家庭、孩子、同行者相关的行程和票种。不要用于独自出行。",
    UserTool.HISTORY: "用户要求参考旧行程、避免重复或寻找上次旅行时才查询。",
    UserTool.REMEMBER: "用户明确请记住长期旅行喜好时，提取用户原话为待确认候选。",
}


class ToolRequest(BaseModel):
    message: str = Field(min_length=1, max_length=24000)
    available: list[UserTool] = Field(max_length=len(UserTool))


class ToolPlan(BaseModel):
    tools: list[UserTool] = Field(default_factory=list, max_length=len(UserTool))
    keyword: str = Field(default="", max_length=24)
    include_spending: bool = False
    remember_evidence: str = Field(default="", max_length=160)


Fact = Annotated[str, Field(min_length=1, max_length=180)]


class UserContext(BaseModel):
    """从授权工具返回的少量数据，随本轮任务释放，不作为会话或事件字段保存。"""
    model_config = ConfigDict(extra="forbid")
    get_current_location: list[Fact] = Field(default_factory=list, max_length=2)
    get_user_profile: list[Fact] = Field(default_factory=list, max_length=2)
    get_travel_preferences: list[Fact] = Field(default_factory=list, max_length=12)
    get_travel_companions: list[Fact] = Field(default_factory=list, max_length=8)
    search_travel_history: list[Fact] = Field(default_factory=list, max_length=5)


def constrain(request: ToolRequest, plan: ToolPlan) -> ToolPlan:
    """即使模型要求越权或重复读取也只执行本轮允许的子集，检索词须来自用户原话。"""
    tools = list(dict.fromkeys(t for t in plan.tools if t in request.available))
    # 仅校验模型选择的引文是否在用户消息内，不能把推荐内容当作用户授权。
    if UserTool.REMEMBER in tools and not (plan.remember_evidence.strip() and plan.remember_evidence in request.message):
        tools.remove(UserTool.REMEMBER)
    keyword = plan.keyword if UserTool.HISTORY in tools and plan.keyword in request.message else ""
    result = ToolPlan(tools=tools, keyword=keyword)
    if plan.include_spending and UserTool.PREFERENCES in tools:
        result.include_spending = True
    return result


async def choose_tools(request: ToolRequest) -> ToolPlan:
    """一次选择可并行需要的资料，避免每个字段都额外消耗一次模型调用。"""
    from travel_agent.llm import OpenAIChatClient
    if not request.available:
        return ToolPlan(tools=[], keyword="")
    client = OpenAIChatClient()
    config = client.resolved_config
    instructions = (
        '你是旅行规划助手，只选择必要的工具，返回 JSON {"tools":["工具英文名"],"keyword":"历史目的地原词或空串"}。'
        "规划完整旅行时同时考虑出发地、偏好和同行人；用户已说明的事实无需补查。"
        "用户明确请求保存时才可选择 update_user_memory 并填 remember_evidence 为授权原话。"
        "独行不查同行人。有本次预算时不读消费偏好，确需消费档次且此次未给预算才填 include_spending=true。"
        "若不相关、要求不用记忆或只是打招呼则返回空数组。工具名只能取自下列定义。"
        "不要回答问题或生成用户资料。可用工具：" +
        json.dumps({tool: PURPOSE[tool] for tool in request.available}, ensure_ascii=False)
    )
    try:
        # 与主规划共用模型和个人密钥隔离；上游故障时禁止换用平台密钥。
        result = await asyncio.wait_for(client._complete({
            "model": config.model, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": instructions}, {"role": "user", "content": request.message}],
            **({"extra_body": {"thinking": {"type": "disabled"}}} if config.provider == "deepseek" else {}),
        }), timeout=15)
        return constrain(request, ToolPlan.model_validate_json(result or "{}"))
    finally:
        await client.client.close()
