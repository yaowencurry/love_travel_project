from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import ValidationError

from travel_agent.agent_models import AgentStage, ModelDecision
from travel_agent.model_access import personal_key
from .run_metrics import count, remaining
from travel_agent.budget_intent import BudgetReading, TurnReading, INSTRUCTION
from travel_agent.turn_intent import INSTRUCTIONS
from travel_agent.prompts import STAGE_PROMPTS, SYSTEM_PROMPT
from travel_agent import recommendation_policy as recommendations
from travel_agent.reasoning_stream import read_decision_stream


class MissingLLMConfigError(RuntimeError):
    pass


def _use_deepseek() -> bool:
    """旧环境默认使用原网关。显式选错提供商时直接报错，避免把行程发给其他服务。"""
    provider = os.getenv("TRAVEL_AGENT_PROVIDER", "airouter").strip().lower()
    if provider not in {"airouter", "deepseek"}:
        raise MissingLLMConfigError("TRAVEL_AGENT_PROVIDER 仅支持 airouter 或 deepseek。")
    return provider == "deepseek"


@dataclass(frozen=True)
class LLMConfig:
    # 禁止配置对象的调试输出包含密钥。不同服务各自读取凭据，不共享网关地址。
    api_key: str = field(repr=False)
    base_url: str = "https://airouter.bytedance.net/v1"
    model: str = "gpt-5.5"
    provider: Literal["airouter", "deepseek"] = "airouter"
    # 仅在显式打开时启用规划流，保持旧网关和其他非规划调用原来的协议。
    thinking: bool = False

    @classmethod
    def deepseek(cls, key: str) -> "LLMConfig":
        """个人请求只复用服务端的模型选项，地址固定为官方接口，不读取平台凭据。"""
        return cls(
            api_key=key,
            base_url="https://api.deepseek.com",
            model=os.getenv("DEEPSEEK_MODEL", "").strip() or "deepseek-flash",
            provider="deepseek",
            thinking=os.getenv("DEEPSEEK_THINKING", "").strip().lower() in {"1", "true", "on"},
        )

    @classmethod
    def from_env(cls) -> "LLMConfig":
        if _use_deepseek():
            key = os.getenv("DEEPSEEK_API_KEY", "").strip()
            if not key:
                raise MissingLLMConfigError("缺少 DEEPSEEK_API_KEY，无法调用模型。")
            return cls.deepseek(key)
        api_key = os.getenv("AIROUTER_API_KEY", "").strip()
        if not api_key:
            raise MissingLLMConfigError("缺少 AIROUTER_API_KEY，无法调用模型。")
        return cls(
            api_key=api_key,
            base_url=os.getenv("AIROUTER_BASE_URL", cls.base_url).strip() or cls.base_url,
            model=os.getenv("TRAVEL_AGENT_MODEL", cls.model).strip() or cls.model,
        )

    @classmethod
    def fallback_from_env(cls) -> "LLMConfig | None":
        # 个人版不复用开发环境的备用密钥、地址或模型，超时仍由应用原有策略处理。
        if _use_deepseek():
            return None
        api_key = os.getenv("TRAVEL_AGENT_FALLBACK_API_KEY", os.getenv("AIROUTER_API_KEY", "")).strip()
        if not api_key:
            return None
        model = os.getenv("TRAVEL_AGENT_FALLBACK_MODEL", os.getenv("TRAVEL_AGENT_MODEL", cls.model)).strip() or cls.model
        return cls(
            api_key=api_key,
            base_url=os.getenv("TRAVEL_AGENT_FALLBACK_BASE_URL", os.getenv("AIROUTER_BASE_URL", cls.base_url)).strip() or cls.base_url,
            model=model,
        )


def planning_schema() -> dict[str, Any]:
    """仅请求模型负责的输出。服务端自己计算的天气、预算和候选不需模型再生成或自证。"""
    schema = ModelDecision.model_json_schema()
    for key in ("domain_knowledge", "candidate_plans", "plan_evaluation", "weather_context",
                "holiday_context", "temporal_context", "destination_context"):
        schema["properties"].pop(key, None)
    # 删除不可达的嵌套定义，保留日程、引用、查询和所有问题类型引用的完整约束。
    definitions = schema.pop("$defs", {})
    required = {}

    def visit(value: object) -> None:
        if isinstance(value, dict):
            # 去掉自动生成的展示标题。properties 中也可能有名为 title 的真实字段，
            # 只能删除字符串元数据，不能改变日程标题、必填项或枚举约束。
            if isinstance(value.get("title"), str):
                value.pop("title")
            if "$ref" in value:
                key = value["$ref"].rsplit("/", 1)[-1]
                if key not in required:
                    required[key] = definitions[key]
                    visit(required[key])
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(schema)
    return {**schema, "$defs": required}


class OpenAIChatClient:
    def __init__(self, config: LLMConfig | None = None) -> None:
        # 时段建议、笔记提取和偏好识别每次都会单独创建客户端，统一绑定当次密钥。
        key = personal_key.get()
        self.config = LLMConfig.deepseek(key.get_secret_value()) if key is not None else config
        self._client: Any | None = None

    @property
    def client(self) -> Any:
        if self._client is None:
            try:
                from openai import AsyncOpenAI
                import httpx
            except ImportError as exc:  # pragma: no cover - depends on environment packaging
                raise RuntimeError("缺少 openai 依赖，请先安装项目依赖。") from exc
            config = self.config or LLMConfig.from_env()
            self._client = AsyncOpenAI(
                api_key=config.api_key,
                base_url=config.base_url,
                # 由应用统一决定是否修复、重试和切换。避免 SDK 在同一时限内隐式重发慢请求。
                max_retries=0,
                http_client=httpx.AsyncClient(trust_env=False),
            )
        return self._client

    @property
    def resolved_config(self) -> LLMConfig:
        return self.config or LLMConfig.from_env()

    async def read_budget(self, context: str) -> BudgetReading:
        """行程意图与预算在同一次请求完成，先于工具与规划，沿用该请求的模型、凭据和脱敏错误处理。"""
        config = self.resolved_config
        content = await self._complete({
            "model": config.model, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": INSTRUCTION + INSTRUCTIONS}, {"role": "user", "content": context}],
            **({"extra_body": {"thinking": {"type": "disabled"}}} if config.provider == "deepseek" else {}),
        })
        return TurnReading.model_validate_json(content or "{}")

    def build_chat_request(self, *, stage: AgentStage, payload: dict) -> dict[str, Any]:
        config = self.resolved_config
        schema = planning_schema() if config.provider == "airouter" else ModelDecision.model_json_schema()
        content = {
            "stage": stage,
            # 只调整结构化输出阶段说明，保留统一的安全提示和其他提供方的协议。
            "stage_instruction": STAGE_PROMPTS.get(stage, "") + (
                "\n按最小完整 JSON 输出，省略无关的可选字段、空数组和默认值。"
                "正文简述建议和取舍，不逐字重复 itinerary。逐日保留早中晚、用户指定事项和必要风险。"
                "修改时按最新事实一次返回完整新版，不再请用户确认已经确定的条件。"
                "不需追问时显式写 decision_required=false。"
                if config.provider == "airouter" else ""
            ),
            "payload": payload,
        }
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(content, ensure_ascii=False, separators=(",", ":"))},
        ]
        if config.provider == "deepseek":
            # DeepSeek 的 JSON 模式只保证对象格式。将同一份 Pydantic 结构放入系统提示，
            # 字段和阶段仍在本地校验，修正重试也沿用该结构与同一思考配置。
            messages[0]["content"] += (
                "\n只返回一个符合下列 JSON Schema 的 JSON 对象，不输出 Markdown。"
                "只填本阶段所需字段，无内容的可选字段可省略。\n"
                + json.dumps(schema, ensure_ascii=False, separators=(",", ":"))
            )
            return {
                "model": config.model,
                "messages": messages,
                "response_format": {"type": "json_object"},
                "extra_body": {"thinking": {"type": "enabled" if config.thinking else "disabled"}},
                **({"stream": True, "reasoning_effort": "low"} if config.thinking else {}),
            }
        return {
            "model": config.model,
            "messages": messages,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "travel_agent_decision",
                    "schema": schema,
                    "strict": False,
                },
            },
        }

    async def _complete(self, request: dict[str, Any]) -> str | None:
        """上游错误会进入对话和行程归档，只向页面传递安全提示，不转发原始响应。"""
        try:
            # 指定网关型号的结构化读取与复核减少额外推理开销，保留所有独立审核和原截止时间。
            config = self.resolved_config
            if config.provider == "airouter" and config.model == "gpt-5.5":
                request = {**request, "reasoning_effort": "low"}
            try:
                completion = await self.client.chat.completions.create(**request)
            except Exception as error:
                # 仅恢复尚未建立连接的请求。读响应超时、限流、鉴权异常或用户取消
                # 都不能重发，避免重复计算。仍由同一个阶段截止时间和外层取消控制。
                if config.provider != "airouter" or not _can_reconnect(error):
                    raise
                count("gateway.connect_retry")
                completion = await self.client.chat.completions.create(**request)
            if request.get("stream"):
                return await read_decision_stream(completion)
        except Exception as exc:
            if self.resolved_config.provider != "deepseek":
                raise
            status = getattr(exc, "status_code", None)
            hint = {
                401: ("个人 DeepSeek 密钥无效，请在密钥设置中更换后重试。"
                      if personal_key.get() else "DeepSeek 密钥无效，请检查服务器配置。"),
                402: "DeepSeek 账户余额不足，请充值后重试。",
                429: "DeepSeek 请求过于频繁，请稍后重试。",
            }.get(status, "DeepSeek 暂时无法完成请求，请稍后重试。")
            raise RuntimeError(hint) from None
        return completion.choices[0].message.content

    async def decide(self, *, stage: AgentStage, payload: dict) -> ModelDecision:
        # 用户说“住哪”但只要求比较两地交通时，第一轮就约束回答范围。
        # 保留原始上下文供其他阶段使用，避免在审核拒绝后才纠偏，额外消耗两次模型调用。
        intent = payload.get("turn_intent") or {}
        if intent.get("required_visits") or intent.get("removed_places"):
            # 与改排复核使用同一份需求，第一次生成即说明核对范围，避免反复输出相同旧稿。
            payload = {**payload, "interaction_policy": payload.get("interaction_policy", "") + (
                "在指定日的对应早中晚活动中落实 required_visits，保留用户原称呼，可括注全称。"
                "交通要求写清实际去程和返程，类别要求给出具体活动。仅写进标题、摘要或否定句无效。"
                "删除 removed_places 对应的活动。冲突时说明原因，不为通过检查虚构安排。"
            )}
        compare = intent.get("mode") == "advice" and bool(intent.get("access_comparison"))
        if compare:
            payload = {**payload, "interaction_policy": payload.get("interaction_policy", "") + (
                "仅比较用户给出的出发地点，围绕换乘、行李、时间逐一说明。结论只说从哪里出发更方便，"
                "不建议住哪，不查酒店，不给未核实的班次。只回答咨询，不生成行程。"
            )}
        decision = await self._plan(stage=stage, payload=payload)
        # 咨询、查价和改排都可能产生可见文本。用同一客户端、同一个超时与取消范围独立复核，
        # 不能仅靠模型自报要查价跳过，也不允许复核模型改写事实。
        sources = recommendations.Sources.from_context(payload)
        result = await self._review_recommendations(decision, payload, sources)
        # 证据不足时，仅对仍有独立可答内容的请求尝试一次。不能让找店失败吞掉交通比较。
        # 不向模型回传被拒绝的内容。重排仍需独立复核，沿用本次取消信号和模型超时。
        if ((compare or (decision.itinerary and not decision.advice_only)) and not decision.deal_query
                and not recommendations.accepted(decision, sources, result)):
            count("merchant.route_retry")
            route = {**payload, "available_tools": [], "dianping": None, "trip_prices": None,
                     "quotes": {}, "previous_prices": None}
            route["interaction_policy"] = payload.get("interaction_policy", "") + (
                "删除住宿建议，只保留交通分析，不再调用工具。" if compare else
                "本轮仅重新生成完整逐日游览安排，保留预算、日期、偏好及用户指定的活动。"
                "只预留就餐和休息时间，不推荐菜品、商家或住宿区域。吃住交由用户自行安排。"
                "meal_recommendations、suggestions 留空，overnight 为 null，不再次调用工具。"
            )
            decision = await self._plan(stage=stage, payload=route)
            decision.deal_query = decision.requested_tool = None
            if compare:
                decision.advice_only = True
                decision.itinerary = []
                decision.suggestions = []
            sources = recommendations.Sources()
            result = await self._review_recommendations(decision, route, sources)
        return recommendations.reviewed(decision, sources, result)

    async def _review_recommendations(self, decision: ModelDecision, payload: dict,
                                      sources: recommendations.Sources) -> str | None:
        """先清掉无合法来源的推荐字段，再只读审核正文，复核请求不能自行生成工具结果。"""
        recommendations.bind_recommendations(decision, sources)
        config = self.resolved_config
        return await self._complete({
            "model": config.model, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": recommendations.INSTRUCTION},
                         {"role": "user", "content": recommendations.review_content(decision, payload, sources)}],
            **({"extra_body": {"thinking": {"type": "disabled"}}} if config.provider == "deepseek" else {}),
        })

    async def _plan(self, *, stage: AgentStage, payload: dict) -> ModelDecision:
        """结构修复只处理规划结果，不能将复核失败解释成需要重新生成一份推荐。"""
        request = self.build_chat_request(stage=stage, payload=payload)
        content = await self._complete(request)
        if not content:
            raise RuntimeError("模型返回为空。")
        try:
            return ModelDecision.model_validate_json(content)
        except ValidationError as exc:
            count("plan.schema_retry")
            retry_request = self._build_validation_retry_request(
                original_request=request,
                invalid_content=content,
                validation_error=str(exc),
            )
            retry_content = await self._complete(retry_request)
            if not retry_content:
                raise RuntimeError("模型修正后返回为空。") from exc
            return ModelDecision.model_validate_json(retry_content)

    def _build_validation_retry_request(
        self,
        *,
        original_request: dict[str, Any],
        invalid_content: str,
        validation_error: str,
    ) -> dict[str, Any]:
        retry_request = dict(original_request)
        retry_request["messages"] = [
            *original_request["messages"],
            {"role": "assistant", "content": invalid_content},
            {
                "role": "user",
                "content": (
                    "上一次输出不符合 JSON schema，请只返回修正后的 JSON。"
                    f"校验错误：{validation_error}"
                ),
            },
        ]
        return retry_request


def _can_reconnect(error: Exception) -> bool:
    """只在有剩余阶段预算时重连一次。不为无时限的独立调用增加等待。"""
    import httpx
    from openai import APITimeoutError

    left = remaining()
    return (isinstance(error, APITimeoutError) and isinstance(error.__cause__, httpx.ConnectTimeout)
            and left is not None and left > 5)


class FallbackModelClient:
    def __init__(
        self,
        *,
        primary: OpenAIChatClient | None = None,
        fallback: OpenAIChatClient | None = None,
    ) -> None:
        self.primary = primary or OpenAIChatClient()
        fallback_config = LLMConfig.fallback_from_env()
        self.fallback = fallback or (OpenAIChatClient(config=fallback_config) if fallback_config else None)

    async def read_budget(self, context: str) -> BudgetReading:
        """个人密钥与共享客户端分离，理解失败不能换平台密钥或擅自采用旧金额。"""
        if personal_key.get() is None:
            return await self.primary.read_budget(context)
        private = OpenAIChatClient()
        try:
            return await private.read_budget(context)
        finally:
            if private._client is not None:
                await private._client.close()

    @property
    def has_fallback(self) -> bool:
        return personal_key.get() is None and self.fallback is not None

    async def decide(self, *, stage: AgentStage, payload: dict) -> ModelDecision:
        # 共享客户端可能已经持有平台连接。每次个人调用单独创建并关闭，
        # 结构修正沿用同一凭据，鉴权失败、超时和取消均不能切到平台。
        if personal_key.get() is not None:
            private = OpenAIChatClient()
            try:
                return await private.decide(stage=stage, payload=payload)
            finally:
                if private._client is not None:
                    await private._client.close()
        try:
            return await self.primary.decide(stage=stage, payload=payload)
        except MissingLLMConfigError:
            if self.fallback is None:
                raise
            return await self.fallback.decide(stage=stage, payload=payload)

    async def decide_fallback(self, *, stage: AgentStage, payload: dict) -> ModelDecision:
        if personal_key.get() is not None or self.fallback is None:
            raise RuntimeError("未配置备用模型。")
        return await self.fallback.decide(stage=stage, payload=payload)
