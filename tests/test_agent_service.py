from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from travel_agent.agent import AgentService
from travel_agent.models import QuoteOption
from travel_agent.agent_models import AgentAction, AgentSnapshot, AgentStage, DecisionCard, DecisionItem, ModelDecision
from travel_agent.booking import MockBookingProvider
from travel_agent.config import load_runtime_env
from travel_agent.llm import FallbackModelClient, LLMConfig, MissingLLMConfigError, OpenAIChatClient
from travel_agent.models import TripRequest
from travel_agent.prompts import SYSTEM_PROMPT
from travel_agent.research import AgentReachResearchProvider, AgentReachUnavailableError, TravelReference
from travel_agent.xhs import (
    XhsCliResearchProvider,
    MediaCrawlerXhsResearchProvider,
    XhshowXhsSearchProvider,
    XhsMcpResearchProvider,
    XhsResearchUnavailableError,
    default_xhs_research_provider,
)


class FakeModelClient:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def decide(self, *, stage: AgentStage, payload: dict) -> ModelDecision:
        self.calls.append({"stage": stage, "payload": payload})
        return ModelDecision(
            stage=stage,
            message=f"{stage} 阶段完成",
            summary="阶段摘要",
            extracted_request={
                "origin": "上海",
                "destination": "杭州",
                "days": 2,
                "travelers": 2,
                "budget_cny": 3000,
                "interests": ["亲子", "西湖"],
            },
            itinerary=[
                {
                    "day": 1,
                    "title": "杭州第 1 天",
                    "morning": "西湖",
                    "afternoon": "亲子体验",
                    "evening": "本地餐饮",
                },
                {
                    "day": 2,
                    "title": "杭州第 2 天",
                    "morning": "博物馆",
                    "afternoon": "城市漫游",
                    "evening": "返程准备",
                },
            ],
            selected_quote_ids=["transport_train_1", "hotel_budget_1", "attraction_pass_1"],
            decision_required=stage
            in {"requirements_review", "plan_draft", "budget_tradeoff", "final_confirmation"},
            decision_title=f"{stage} 决策",
            recommended_action="建议继续",
            options=["采纳推荐", "补充建议"],
            decision_items=[
                {
                    "title": "出行日期",
                    "summary": "需要确认具体日期或日期偏好。",
                    "recommended_option": "周五出行",
                    "options": ["周五出行", "周末出行", "工作日均可"],
                    "placeholder": "例如：6 月 14 日出发",
                },
                {
                    "title": "交通方式",
                    "summary": "需要确认交通方式后才能安排节奏。",
                    "recommended_option": "高铁优先",
                    "options": ["高铁优先", "自驾", "都可以"],
                    "placeholder": "例如：自驾，停车方便优先",
                },
            ],
        )


class FailingModelClient:
    async def decide(self, *, stage: AgentStage, payload: dict) -> ModelDecision:
        raise RuntimeError("model unavailable")


class RecordingBookingProvider(MockBookingProvider):
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def create_bookings(self, *, quotes, confirmed: bool):
        self.calls.append({"quotes": list(quotes), "confirmed": confirmed})
        return super().create_bookings(quotes=quotes, confirmed=confirmed)


class LegacyOptionsModelClient:
    async def decide(self, *, stage: AgentStage, payload: dict) -> ModelDecision:
        return ModelDecision(
            stage=stage,
            message="需要补充信息",
            summary="需求初步明确，但缺少日期、儿童年龄/身高、交通方式和住宿偏好。",
            extracted_request={
                "origin": "上海",
                "destination": "杭州",
                "days": 2,
                "travelers": 2,
                "budget_cny": 3000,
                "interests": ["亲子", "西湖"],
            },
            decision_title="请确认出行关键信息",
            recommended_action="先按周末轻松亲子游规划",
            options=[
                "请补充出行日期，例如：6月15日-6月16日",
                "请补充孩子年龄/身高，例如：6岁，身高110厘米",
                "交通方式：高铁优先 / 自驾 / 都可以",
                "住宿偏好：好点的住宿，靠近景区",
            ],
        )


class RepeatedSemanticDecisionModelClient:
    def __init__(self, *, repeated_title: str, repeated_option: str) -> None:
        self.calls = 0
        self.repeated_title = repeated_title
        self.repeated_option = repeated_option

    async def decide(self, *, stage: AgentStage, payload: dict) -> ModelDecision:
        self.calls += 1
        title = "旅行节奏" if self.calls == 1 else self.repeated_title
        option = "轻松优先" if self.calls == 1 else self.repeated_option
        return ModelDecision(
            stage=stage,
            message="需要确认节奏",
            summary="请确认旅行节奏。",
            extracted_request={
                "origin": "上海",
                "destination": "杭州",
                "days": 2,
                "travelers": 2,
                "budget_cny": 3000,
                "interests": ["亲子"],
            },
            decision_title="请确认旅行节奏",
            recommended_action=option,
            options=[option, "暂不确定"],
            decision_items=[
                {
                    "title": title,
                    "summary": "节奏会影响每天安排。",
                    "recommended_option": option,
                    "options": [option, "暂不确定"],
                    "placeholder": "例如：慢一点，少排队",
                }
            ],
        )


class BlockingModelClient(FakeModelClient):
    def __init__(self) -> None:
        super().__init__()
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def decide(self, *, stage: AgentStage, payload: dict) -> ModelDecision:
        self.started.set()
        await self.release.wait()
        return await super().decide(stage=stage, payload=payload)


class TimeoutFallbackRecordingModelClient:
    def __init__(self) -> None:
        self.primary_started = asyncio.Event()
        self.fallback_calls: list[dict] = []

    async def decide(self, *, stage: AgentStage, payload: dict) -> ModelDecision:
        self.primary_started.set()
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    async def decide_fallback(self, *, stage: AgentStage, payload: dict) -> ModelDecision:
        self.fallback_calls.append({"stage": stage, "payload": payload})
        return ModelDecision(
            stage=stage,
            message="备用模型完成",
            # 以确实未提供的儿童信息暂停，不依赖旧版的低预算强制取舍。
            decision_items=[{"title": "儿童年龄", "options": []}],
            summary="备用模型基于完整上下文完成需求确认。",
            extracted_request={
                "origin": "杭州富阳",
                "destination": "安吉 Hello Kitty 乐园",
                "days": 2,
                "travelers": 3,
                "budget_cny": 800,
                "interests": ["亲子", "主题乐园"],
            },
            decision_required=True,
            decision_title="请确认",
            recommended_action="确认继续",
            options=["确认继续"],
        )


class IntentAwareFakeModelClient:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def decide(self, *, stage: AgentStage, payload: dict) -> ModelDecision:
        self.calls.append({"stage": stage, "payload": payload})
        user_message = payload["user_message"]
        # 首轮故意漏掉第二天，收到纠错指令后补全，并采用服务端已解析的预算。
        repairing = "agent_loop" in payload
        budget = 5000 if "5000" in user_message else payload.get("resolved_request", {}).get("budget_cny", 3000)
        next_stage = stage
        if "确认" in user_message or "继续" in user_message:
            next_stage = {
                "requirements_review": "plan_draft",
                "plan_draft": "budget_tradeoff",
                "budget_tradeoff": "final_confirmation",
                "final_confirmation": "completed",
            }.get(stage, stage)
        return ModelDecision(
            stage=next_stage,
            message=f"已根据输入更新：{user_message}",
            summary=f"预算 {budget} 元的方案摘要",
            extracted_request={
                "origin": "上海",
                "destination": "杭州",
                "days": 2,
                "travelers": 2,
                "budget_cny": budget,
                "interests": ["亲子", "西湖"],
            },
            itinerary=[
                {
                    "day": 1,
                    "title": "杭州第 1 天",
                    "morning": "西湖",
                    "afternoon": "亲子体验",
                    "evening": "本地餐饮",
                }
            ] + ([{"day": 2, "title": "返程", "morning": "博物馆", "afternoon": "返程", "evening": ""}] if repairing else []),
            selected_quote_ids=[] if repairing else ["transport_train_1", "hotel_budget_1", "attraction_pass_1"],
            decision_required=next_stage != "completed",
            decision_title="请确认下一步",
            recommended_action="确认继续",
            options=["确认继续", "调整预算", "补充日期"],
        )


class ConcreteDateModelClient(IntentAwareFakeModelClient):
    async def decide(self, *, stage: AgentStage, payload: dict) -> ModelDecision:
        self.calls.append({"stage": stage, "payload": payload})
        temporal = payload.get("temporal_context") or {}
        date_range = temporal.get("date_range") or {}
        return ModelDecision(
            stage="plan_draft",
            message="已按明确出行时间生成路线。",
            summary=f"按 {date_range.get('start')} 上午到 {date_range.get('end')} 下午规划。",
            extracted_request={
                "origin": "杭州富阳",
                "destination": "安吉 Hello Kitty 乐园",
                "days": 2,
                "travelers": 3,
                "budget_cny": 1800,
                "interests": ["亲子", "主题乐园", "自驾"],
            },
            itinerary=[
                {
                    "day": 1,
                    "title": f"{date_range.get('start')} 上午出发",
                    "morning": "富阳自驾出发，预留服务区休息。",
                    "afternoon": "抵达安吉后入住并在银润小镇轻量活动。",
                    "evening": "酒店周边晚餐，早点休息。",
                },
                {
                    "day": 2,
                    "title": f"{date_range.get('end')} 下午返程",
                    "morning": "早入园游玩热门亲子项目。",
                    "afternoon": "午后补拍城堡并返程。",
                    "evening": "回到富阳。",
                },
            ],
            decision_required=True,
            decision_title="请确认路线",
            recommended_action="确认继续",
            options=["确认继续", "调整节奏"],
        )


class TimeoutAfterFirstDecisionModelClient(IntentAwareFakeModelClient):
    def __init__(self) -> None:
        super().__init__()
        self.blocker = asyncio.Event()

    async def decide(self, *, stage: AgentStage, payload: dict) -> ModelDecision:
        if self.calls:
            self.calls.append({"stage": stage, "payload": payload})
            await self.blocker.wait()
        return await super().decide(stage=stage, payload=payload)


class StubbornFinalConfirmationModelClient(IntentAwareFakeModelClient):
    async def decide(self, *, stage: AgentStage, payload: dict) -> ModelDecision:
        self.calls.append({"stage": stage, "payload": payload})
        next_stage = {
            "requirements_review": "plan_draft",
            "plan_draft": "budget_tradeoff",
            "budget_tradeoff": "final_confirmation",
        }.get(stage, "final_confirmation")
        return ModelDecision(
            stage=next_stage,
            message=f"{next_stage} 阶段确认",
            summary="最终确认摘要",
            extracted_request={
                "origin": "上海",
                "destination": "杭州",
                "days": 2,
                "travelers": 2,
                "budget_cny": payload.get("resolved_request", {}).get("budget_cny", 3000),
                "interests": ["亲子", "西湖"],
            },
            itinerary=[
                {
                    "day": 1,
                    "title": "杭州第 1 天",
                    "morning": "西湖",
                    "afternoon": "亲子体验",
                    "evening": "本地餐饮",
                },
                {"day": 2, "title": "返程", "morning": "博物馆", "afternoon": "返程", "evening": ""},
            ],
            # 此替身只模拟反复要求确认，不伪造工具报价。
            selected_quote_ids=[],
            decision_required=True,
            decision_title="请确认最终方案",
            recommended_action="确认生成最终方案",
            options=["确认生成最终方案", "继续修改"],
        )


class RichRecommendationModelClient(IntentAwareFakeModelClient):
    async def decide(self, *, stage: AgentStage, payload: dict) -> ModelDecision:
        self.calls.append({"stage": stage, "payload": payload})
        return ModelDecision(
            stage="plan_draft",
            message="已生成含餐饮和打卡点的方案",
            summary="亲子两天方案，含三餐和拍照点。",
            extracted_request={
                "origin": "上海",
                "destination": "杭州",
                "days": 2,
                "travelers": 3,
                "budget_cny": 3000,
                "interests": ["亲子", "拍照"],
            },
            itinerary=[
                {
                    "day": 1,
                    "title": "杭州第 1 天",
                    "morning": "西湖",
                    "afternoon": "亲子体验",
                    "evening": "本地餐饮",
                },
                # 这个替身验证餐饮和照片继承，行程自身必须满足声明的两天需求。
                {"day": 2, "title": "杭州第 2 天", "morning": "博物馆", "afternoon": "返程", "evening": ""},
            ],
            meal_recommendations=[
                {
                    "day": 1,
                    "meal_type": "lunch",
                    "name": "湖滨轻食简餐",
                    "area": "西湖湖滨",
                    "why_fit": "出餐快，适合带孩子午间补给。",
                    "price_level": "moderate",
                    "estimated_cny": 180,
                    "kid_friendly": True,
                    "notes": "避开 12 点排队高峰。",
                }
            ],
            photo_spots=[
                {
                    "spot_name": "西湖断桥",
                    "best_time": "上午 9 点前",
                    "pose_idea": "亲子牵手从桥侧走入画面。",
                    "route_hint": "从湖滨步行到断桥后继续去白堤。",
                    "xhs_examples": [
                        {
                            "title": "西湖断桥亲子打卡",
                            "author": "杭州遛娃研究所",
                            "url": "https://www.xiaohongshu.com/explore/test-note",
                            "cover_url": "https://ci.xiaohongshu.com/test-cover",
                            "note_id": "test-note",
                            "source": "xiaohongshu",
                        }
                    ],
                }
            ],
            decision_required=True,
            decision_title="请确认餐饮预算",
            recommended_action="计入总预算",
            options=["计入总预算", "只推荐不计价", "控制人均"],
        )


class FakeTravelResearchProvider:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def search(self, request) -> list[TravelReference]:
        self.calls.append(request.model_dump(mode="json"))
        if "Hello Kitty" in request.destination or "安吉" in request.destination:
            return [
                TravelReference(
                    title="安吉 Hello Kitty 乐园两天一晚亲子攻略",
                    url="https://example.test/anji-hello-kitty-family",
                    platform="agent-reach",
                    query=f"{request.destination} {request.days}天 亲子 自驾 攻略",
                    summary="建议乐园安排 1 天，住宿选择景区周边或递铺镇，周末排队时间更长。",
                ),
                TravelReference(
                    title="湖州安吉亲子短途自驾建议",
                    url="https://example.test/anji-family-drive",
                    platform="agent-reach",
                    query=f"{request.destination} 亲子 自驾",
                    summary="富阳到安吉适合自驾，注意停车、午休和儿童身高门票规则。",
                ),
            ]
        return [
            TravelReference(
                title=f"{request.destination}西湖亲子路线",
                url="https://example.test/west-lake-family",
                platform="agent-reach",
                query=f"{request.destination} {request.days}天 亲子 行程",
                summary="西湖亲子路线适合安排半天，搭配浙江自然博物院和京杭大运河。",
            ),
            TravelReference(
                title=f"{request.destination}浙江自然博物院",
                url="https://example.test/museum",
                platform="agent-reach",
                query=f"{request.destination} 儿童友好 景点",
                summary="浙江自然博物院适合 6-10 岁孩子，雨天也可安排。",
            ),
        ]


class FakeXhsResearchProvider:
    async def search_photo_examples(self, *, request, traveler_profile: str, max_spots: int = 4):
        return [
            {
                "spot_name": "城堡广场",
                "best_time": "开园后",
                "pose_idea": "低机位拍亲子合影",
                "route_hint": "入园先拍主城堡",
                "xhs_examples": [],
            }
        ]


class FailingTravelResearchProvider:
    async def search(self, request) -> list[TravelReference]:
        raise RuntimeError("agent-reach command not found")


class FakeXhsResearchProvider:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def search_photo_examples(self, *, request: TripRequest, traveler_profile: str, max_spots: int = 4):
        self.calls.append(
            {
                "destination": request.destination,
                "traveler_profile": traveler_profile,
                "max_spots": max_spots,
            }
        )
        return [
            {
                "spot_name": f"{request.destination}湖边机位",
                "best_time": "上午 9 点前",
                "pose_idea": "家长和孩子牵手沿湖走，侧身回头。",
                "route_hint": "安排在上午第一个点，避开人流。",
                "xhs_examples": [
                    {
                        "title": f"{request.destination}亲子拍照打卡",
                        "author": "小红书用户",
                        "url": "https://www.xiaohongshu.com/explore/fake-note",
                        "cover_url": "https://ci.xiaohongshu.com/fake-cover",
                        "note_id": "fake-note",
                        "source": "xiaohongshu",
                    }
                ],
            }
        ]


class FailingXhsResearchProvider:
    async def search_photo_examples(self, *, request: TripRequest, traveler_profile: str, max_spots: int = 4):
        raise XhsResearchUnavailableError("xhs mcp unavailable")


class FakeOpenAICompletions:
    def __init__(self, contents: list[str]) -> None:
        self.contents = contents
        self.requests: list[dict] = []

    async def create(self, **request):
        self.requests.append(request)
        content = self.contents.pop(0)

        class Message:
            pass

        class Choice:
            pass

        class Completion:
            pass

        message = Message()
        message.content = content
        choice = Choice()
        choice.message = message
        completion = Completion()
        completion.choices = [choice]
        return completion


class FakeOpenAIClient:
    def __init__(self, contents: list[str]) -> None:
        self.chat = type("Chat", (), {"completions": FakeOpenAICompletions(contents)})()


def test_llm_config_requires_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AIROUTER_API_KEY", raising=False)

    with pytest.raises(MissingLLMConfigError):
        LLMConfig.from_env()


def test_openai_client_uses_config_and_system_prompt() -> None:
    config = LLMConfig(api_key="test-key", base_url="https://example.test/v1", model="gpt-5.5")
    client = OpenAIChatClient(config=config)

    request = client.build_chat_request(stage="requirements_review", payload={"user_message": "去杭州玩"})

    assert request["model"] == "gpt-5.5"
    assert request["messages"][0] == {"role": "system", "content": SYSTEM_PROMPT}
    assert "requirements_review" in request["messages"][1]["content"]
    assert request["response_format"]["type"] == "json_schema"


def test_fallback_model_client_uses_optional_fallback_env(monkeypatch: pytest.MonkeyPatch) -> None:
    # 仅本离线测试验证“未设置”的分支。真实联调会显式设置空串关闭备用渠道。
    monkeypatch.delenv("TRAVEL_AGENT_FALLBACK_API_KEY", raising=False)
    monkeypatch.setenv("AIROUTER_API_KEY", "primary-key")
    monkeypatch.setenv("AIROUTER_BASE_URL", "https://primary.test/v1")
    monkeypatch.setenv("TRAVEL_AGENT_MODEL", "primary-model")
    monkeypatch.setenv("TRAVEL_AGENT_FALLBACK_MODEL", "fallback-model")
    monkeypatch.setenv("TRAVEL_AGENT_FALLBACK_BASE_URL", "https://fallback.test/v1")

    client = FallbackModelClient()

    assert client.has_fallback is True
    assert client.primary.resolved_config.model == "primary-model"
    assert client.fallback is not None
    assert client.fallback.resolved_config.model == "fallback-model"
    assert client.fallback.resolved_config.base_url == "https://fallback.test/v1"


@pytest.mark.asyncio
async def test_fallback_model_client_uses_fallback_when_primary_key_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AIROUTER_API_KEY", raising=False)
    fallback_decision = ModelDecision(
        stage="requirements_review",
        message="备用模型完成",
        summary="已用备用模型生成。",
    )

    class MissingPrimaryClient:
        async def decide(self, *, stage: AgentStage, payload: dict) -> ModelDecision:
            raise MissingLLMConfigError("缺少 AIROUTER_API_KEY，无法调用模型。")

    class RecordingFallbackClient:
        def __init__(self) -> None:
            self.calls: list[dict] = []

        async def decide(self, *, stage: AgentStage, payload: dict) -> ModelDecision:
            self.calls.append({"stage": stage, "payload": payload})
            return fallback_decision

    fallback = RecordingFallbackClient()
    client = FallbackModelClient(primary=MissingPrimaryClient(), fallback=fallback)

    decision = await client.decide(stage="requirements_review", payload={"user_message": "去杭州"})

    assert decision is fallback_decision
    assert fallback.calls == [{"stage": "requirements_review", "payload": {"user_message": "去杭州"}}]


@pytest.mark.asyncio
async def test_openai_client_retries_invalid_model_decision() -> None:
    invalid = {
        "stage": "requirements_review",
        "message": "需要确认",
        "summary": "已提取需求",
        "extracted_request": {
            "origin": "上海",
            "destination": "杭州",
            "days": 2,
            "travelers": 0,
            "budget_cny": 3000,
            "interests": ["亲子"],
        },
    }
    valid = invalid | {
        "extracted_request": {
            "origin": "上海",
            "destination": "杭州",
            "days": 2,
            "travelers": 1,
            "budget_cny": 3000,
            "interests": ["亲子"],
        }
    }
    client = OpenAIChatClient(config=LLMConfig(api_key="test-key"))
    # 前两次确认结构修复，第三次独立检查文本是否包含无依据的推荐。
    client._client = FakeOpenAIClient([json.dumps(invalid), json.dumps(valid), '{"verdict":"无推荐","mentions":[]}'])

    decision = await client.decide(stage="requirements_review", payload={"user_message": "上海到杭州"})

    assert decision.extracted_request is not None
    assert decision.extracted_request.travelers == 1
    assert len(client._client.chat.completions.requests) == 3
    assert "校验错误" in client._client.chat.completions.requests[1]["messages"][-1]["content"]


@pytest.mark.asyncio
async def test_agent_session_starts_with_decision_required() -> None:
    service = AgentService(model_client=FakeModelClient(), research_provider=FakeTravelResearchProvider())

    session = await service.create_session("上海到杭州两天亲子游，预算 3000")
    await service.wait_for_idle()
    session = service.get_session(session.id)

    assert session.stage == "requirements_review"
    assert session.pending_decision is not None
    assert session.pending_decision.stage == "requirements_review"
    assert len(session.pending_decision.decision_items) == 2
    assert session.pending_decision.decision_items[0].title == "出行时间"
    assert session.pending_decision.decision_items[0].input_type == "date_range"
    assert session.messages[-1].role == "assistant"
    assert session.snapshots[-1].stage == "requirements_review"


@pytest.mark.asyncio
async def test_unclear_travel_date_is_required_and_uses_date_range_input() -> None:
    service = AgentService(model_client=FakeModelClient(), research_provider=FakeTravelResearchProvider())

    session = await service.create_session("杭州富阳出发，去 Hello Kitty 乐园，两大一小，两天一晚，预算 800 块。")
    await service.wait_for_idle()
    current = service.get_session(session.id)

    assert current.pending_decision is not None
    date_items = [item for item in current.pending_decision.decision_items if item.title == "出行时间"]
    assert date_items
    assert date_items[0].input_type == "date_range"
    assert current.snapshots[-1].temporal_context is not None
    assert current.snapshots[-1].temporal_context.date_range is None


@pytest.mark.asyncio
async def test_concrete_am_pm_date_range_is_parsed_and_sent_to_model() -> None:
    model = ConcreteDateModelClient()
    service = AgentService(model_client=model, research_provider=FakeTravelResearchProvider())

    session = await service.create_session(
        "杭州富阳出发，2026-06-13 上午 - 2026-06-14 下午，去 Hello Kitty 乐园，两大一小，两天一晚，预算 1800 块。"
    )
    await service.wait_for_idle()
    current = service.get_session(session.id)
    temporal = model.calls[-1]["payload"]["temporal_context"]

    assert temporal["date_range"] == {
        "start": "2026-06-13",
        "end": "2026-06-14",
        "start_period": "morning",
        "end_period": "afternoon",
    }
    assert "2026-06-13" in current.snapshots[-1].itinerary[0].title
    assert "2026-06-14" in current.snapshots[-1].itinerary[1].title


@pytest.mark.asyncio
async def test_legacy_decision_options_are_split_into_batch_items() -> None:
    service = AgentService(model_client=LegacyOptionsModelClient(), research_provider=FakeTravelResearchProvider())

    session = await service.create_session("上海到杭州两天亲子游，预算 3000")
    await service.wait_for_idle()
    session = service.get_session(session.id)

    assert session.pending_decision is not None
    assert [item.title for item in session.pending_decision.decision_items] == [
        "出行时间",
        "儿童信息",
        "交通方式",
        "住宿偏好",
        "旅行节奏",
    ]
    assert session.pending_decision.decision_items[0].placeholder == "例如，周六上午出发，周日下午回来"
    # 旧候选里的“请补充年龄/身高”是问题，不能作为可发送的备选答案。
    assert session.pending_decision.decision_items[1].options == []


@pytest.mark.asyncio
async def test_agent_accepting_key_decisions_advances_to_completed_without_fake_bookings() -> None:
    service = AgentService(model_client=IntentAwareFakeModelClient(), research_provider=FakeTravelResearchProvider())
    session = await service.create_session("上海到杭州两天亲子游，预算 3000")
    await service.wait_for_idle()
    session = service.get_session(session.id)

    # 三个业务取舍后直接交付，不再为生成操作发送第四条消息。
    for _ in range(3):
        session = await service.add_message(
            session.id,
            message="确认继续",
            action=AgentAction.CONFIRM,
            decision_id=session.pending_decision.id if session.pending_decision else None,
        )
        await service.wait_for_idle()
        session = service.get_session(session.id)

    assert session.stage == "completed"
    assert session.pending_decision is None
    assert session.result is not None
    assert session.result.bookings == []


@pytest.mark.asyncio
async def test_final_confirmation_user_confirm_completes_even_if_model_repeats_confirmation() -> None:
    service = AgentService(model_client=StubbornFinalConfirmationModelClient(), research_provider=FakeTravelResearchProvider())
    session = await service.create_session("上海到杭州两天亲子游，预算 3000")
    await service.wait_for_idle()
    mutable = service._require_session(session.id)
    mutable.stage = "final_confirmation"
    mutable.trip_request = TripRequest(
        origin="上海",
        destination="杭州",
        days=2,
        travelers=2,
        budget_cny=3000,
        interests=["亲子", "西湖"],
    )
    mutable.snapshots.append(
        AgentSnapshot(
            stage="final_confirmation",
            summary="最终确认摘要",
            itinerary=[
                {
                    "day": 1,
                    "title": "杭州第 1 天",
                    "morning": "西湖",
                    "afternoon": "亲子体验",
                    "evening": "本地餐饮",
                }
            ],
            selected_quote_ids=["transport_train_1", "hotel_budget_1", "attraction_pass_1"],
        )
    )
    mutable.pending_decision = DecisionCard(
        stage="final_confirmation",
        title="请确认最终方案",
        summary="最终确认摘要",
        recommended_action="确认生成最终方案",
        options=["确认生成最终方案", "继续修改"],
        decision_items=[
            DecisionItem(
                title="最终确认",
                summary="确认后生成最终方案。",
                recommended_option="确认生成最终方案",
                options=["确认生成最终方案", "继续修改"],
            )
        ],
    )

    await service.add_message(session.id, message="确认生成最终方案", decision_id=mutable.pending_decision.id)
    await service.wait_for_idle()
    session = service.get_session(session.id)

    assert session.stage == "completed"
    assert session.pending_decision is None
    assert session.result is not None
    assert session.result.stage == "completed"


@pytest.mark.asyncio
async def test_ready_plan_is_delivered_once_without_booking() -> None:
    model = IntentAwareFakeModelClient()
    service = AgentService(model_client=model, research_provider=FakeTravelResearchProvider())
    session = await service.create_session("上海到杭州两天亲子游，预算 3000")
    await service.wait_for_idle()
    session = service.get_session(session.id)

    for _ in range(3):
        await service.add_message(
            session.id,
            message="确认继续",
            decision_id=session.pending_decision.id if session.pending_decision else None,
        )
        await service.wait_for_idle()
        session = service.get_session(session.id)

    # 不再等待第四次确认，也不能在最新结果之后再次调模型或生成模拟预订。
    completed = session
    assert all(event.data.get("stage") != "final_confirmation" for event in completed.events
               if event.event == "agent.decision_required")
    assert sum(e.event == "agent.completed" for e in completed.events) == 1
    assert completed.stage == "completed"
    assert completed.pending_decision is None
    assert completed.result is not None
    assert completed.result.bookings == []


@pytest.mark.asyncio
async def test_budget_stage_passes_tool_quotes_to_model() -> None:
    model = IntentAwareFakeModelClient()
    service = AgentService(model_client=model, research_provider=FakeTravelResearchProvider())
    session = await service.create_session("上海到杭州两天亲子游，预算 3000")
    await service.wait_for_idle()
    session = service.get_session(session.id)
    await service.add_message(session.id, message="确认需求", action=AgentAction.CONFIRM, decision_id=session.pending_decision.id)
    await service.wait_for_idle()
    await service.add_message(session.id, message="确认行程", action=AgentAction.CONFIRM, decision_id=service.get_session(session.id).pending_decision.id)
    await service.wait_for_idle()

    budget_call = model.calls[-1]
    current = service.get_session(session.id)

    assert current.stage == "budget_tradeoff"
    assert budget_call["payload"]["quotes"]["transport_options"] == []
    assert budget_call["payload"]["quotes"]["hotel_options"] == []
    assert budget_call["payload"]["quotes"]["attraction_options"] == []


@pytest.mark.asyncio
async def test_plan_draft_emits_incremental_plan_blocks() -> None:
    service = AgentService(model_client=RichRecommendationModelClient(), research_provider=FakeTravelResearchProvider())

    session = await service.create_session("上海到杭州两天亲子游，预算 3000")
    await service.wait_for_idle()
    current = service.get_session(session.id)
    blocks = [
        event.data
        for event in current.events
        if event.event == "agent.block" and event.data["stage"] == "plan_draft"
    ]

    # 合成模型自报的餐饮没有商户资料，增量事件也不能提前露出。
    assert [block["kind"] for block in blocks] == ["environment", "itinerary", "photos"]
    assert all(block["status"] == "completed" for block in blocks)
    assert current.snapshots[-1].blocks
    assert {block.kind for block in current.snapshots[-1].blocks} >= {"environment", "itinerary", "photos"}
    assert not any(block.kind == "meals" for block in current.snapshots[-1].blocks)


@pytest.mark.asyncio
async def test_completed_snapshot_keeps_incremental_blocks() -> None:
    service = AgentService(model_client=IntentAwareFakeModelClient(), research_provider=FakeTravelResearchProvider())
    session = await service.create_session("上海到杭州两天亲子游，预算 3000")
    await service.wait_for_idle()
    session = service.get_session(session.id)

    # 三个业务取舍后直接交付，不再为生成操作发送第四条消息。
    for _ in range(3):
        await service.add_message(
            session.id,
            message="确认继续",
            action=AgentAction.CONFIRM,
            decision_id=session.pending_decision.id if session.pending_decision else None,
        )
        await service.wait_for_idle()
        session = service.get_session(session.id)

    assert session.stage == "completed"
    assert session.snapshots[-1].blocks
    assert any(block.kind == "itinerary" for block in session.snapshots[-1].blocks)
    assert any(event.event == "agent.block" for event in session.events)


def test_agent_service_uses_runtime_model_timing_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRAVEL_AGENT_MODEL_TIMEOUT_SECONDS", "120")
    monkeypatch.setenv("TRAVEL_AGENT_PROGRESS_INTERVAL_SECONDS", "3")

    service = AgentService(model_client=IntentAwareFakeModelClient(), research_provider=FakeTravelResearchProvider())

    assert service.model_timeout_seconds == 120
    assert service.progress_interval_seconds == 3


@pytest.mark.asyncio
async def test_agent_emits_public_work_trace_events() -> None:
    service = AgentService(model_client=IntentAwareFakeModelClient(), research_provider=FakeTravelResearchProvider())
    session = await service.create_session("上海到杭州两天亲子游，预算 3000")
    await service.wait_for_idle()
    session = service.get_session(session.id)
    await service.add_message(
        session.id,
        message="确认需求",
        action=AgentAction.CONFIRM,
        decision_id=session.pending_decision.id,
    )
    await service.wait_for_idle()
    session = await service.add_message(
        session.id,
        message="确认行程",
        action=AgentAction.CONFIRM,
        decision_id=service.get_session(session.id).pending_decision.id,
    )
    await service.wait_for_idle()
    session = service.get_session(session.id)

    event_names = [event.event for event in session.events]

    assert "agent.plan" in event_names
    assert "agent.tool" in event_names
    assert "agent.rationale" in event_names
    tool_events = [event for event in session.events if event.event == "agent.tool"]
    assert {event.data["tool"] for event in tool_events} >= {
        "quote_transport",
        "quote_attractions",
        "optimize_budget",
    }
    # 空草案没有向酒店来源发送请求，不应产生一条虚假的酒店失败记录。
    assert not any(event.data["tool"] == "quote_hotels" for event in tool_events)
    thinking_events = [event for event in session.events if event.event == "agent.thinking"]
    assert thinking_events
    assert {event.data["phase"] for event in thinking_events} >= {"stage_start", "tool_result", "model_decision"}
    serialized = json.dumps([event.model_dump(mode="json") for event in thinking_events], ensure_ascii=False)
    assert "AIROUTER_API_KEY" not in serialized
    assert "payload" not in serialized
    assert all("iteration" in event.data for event in thinking_events)
    assert max(event.data["iteration"] for event in thinking_events) <= 3


@pytest.mark.asyncio
async def test_plan_stage_refines_model_decision_after_tool_context() -> None:
    model = IntentAwareFakeModelClient()
    service = AgentService(model_client=model, research_provider=FakeTravelResearchProvider())

    session = await service.create_session("杭州富阳出发，2026-06-13 上午 - 2026-06-14 下午，去 Hello Kitty 乐园，两大一小，两天一晚，预算 1800 块。")
    await service.wait_for_idle()
    session = service.get_session(session.id)
    await service.add_message(session.id, message="确认继续", decision_id=session.pending_decision.id)
    await service.wait_for_idle()
    current = service.get_session(session.id)

    assert any(call["payload"].get("agent_loop", {}).get("iteration") == 2 for call in model.calls)
    thinking_events = [event for event in current.events if event.event == "agent.thinking"]
    assert any(event.data["phase"] == "loop_refine" and event.data["iteration"] == 2 for event in thinking_events)


@pytest.mark.asyncio
async def test_no_fixed_hotel_or_fake_evaluation() -> None:
    model = IntentAwareFakeModelClient()
    service = AgentService(model_client=model, research_provider=FakeTravelResearchProvider())

    session = await service.create_session("杭州富阳出发，去 Hello Kitty 乐园，两大一小，两天一晚，预算 800 块。")
    await service.wait_for_idle()
    session = service.get_session(session.id)
    await service.add_message(session.id, message="确认继续", decision_id=session.pending_decision.id)
    await service.wait_for_idle()
    current = service.get_session(session.id)

    assert current.snapshots[-1].hotel_options == []
    assert not current.snapshots[-1].candidate_plans
    assert current.snapshots[-1].plan_evaluation is None


@pytest.mark.asyncio
async def test_legacy_confirmation_without_quotes_has_unknown_budget_and_no_booking() -> None:
    booking_provider = RecordingBookingProvider()
    service = AgentService(
        model_client=StubbornFinalConfirmationModelClient(),
        research_provider=FakeTravelResearchProvider(),
        booking_provider=booking_provider,
    )

    session = await service.create_session(
        "杭州富阳出发，2026-06-13 上午 - 2026-06-14 下午，去 Hello Kitty 乐园，两大一小，两天一晚，预算 1800 块。"
    )
    await service.wait_for_idle()
    mutable = service._require_session(session.id)
    mutable.stage = "final_confirmation"
    mutable.snapshots[-1] = mutable.snapshots[-1].model_copy(
        update={
            "stage": "final_confirmation",
            "selected_quote_ids": [],
        }
    )
    mutable.pending_decision = service._final_confirmation_card(
        ModelDecision(stage="final_confirmation", message="确认", summary="最终确认摘要")
    )

    await service.add_message(session.id, message="确认生成最终方案", decision_id=mutable.pending_decision.id)
    await service.wait_for_idle()
    completed = service.get_session(session.id)

    assert completed.result is not None
    assert completed.result.budget.total_cny is None
    assert completed.result.budget.status=="unverified"
    assert not completed.result.bookings and not booking_provider.calls


@pytest.mark.asyncio
async def test_final_confirmation_calls_booking_provider_and_emits_booking_trace() -> None:
    booking_provider = RecordingBookingProvider()
    service = AgentService(
        model_client=StubbornFinalConfirmationModelClient(),
        research_provider=FakeTravelResearchProvider(),
        booking_provider=booking_provider,
    )
    session = await service.create_session("杭州富阳出发，去 Hello Kitty 乐园，两大一小，两天一晚，预算 800 块。")
    await service.wait_for_idle()
    mutable = service._require_session(session.id)
    mutable.stage = "final_confirmation"
    mutable.snapshots[-1] = mutable.snapshots[-1].model_copy(
        update={
            "stage": "final_confirmation",
            # 独立注入报价夹具，订单测试不能依赖运行时内置的固定酒店金额。
            "hotel_options": [QuoteOption(id="hotel", name="测试酒店", kind="hotel", provider="fixture", price_cny=600)],
            "selected_quote_ids": ["hotel"],
        }
    )
    mutable.pending_decision = service._final_confirmation_card(
        ModelDecision(stage="final_confirmation", message="确认", summary="最终确认摘要")
    )

    await service.add_message(session.id, message="确认生成最终方案", decision_id=mutable.pending_decision.id)
    await service.wait_for_idle()
    completed = service.get_session(session.id)

    assert booking_provider.calls
    assert booking_provider.calls[-1]["confirmed"] is True
    assert completed.result is not None
    assert completed.result.bookings
    tool_events = [event for event in completed.events if event.event == "agent.tool"]
    assert any(event.data.get("tool") == "booking_mock_mcp" and event.data.get("skill") == "ticket_booking" for event in tool_events)
    thinking_events = [event for event in completed.events if event.event == "agent.thinking"]
    assert any(event.data["phase"] == "booking" and event.data["status"] == "completed" for event in thinking_events)


@pytest.mark.asyncio
async def test_model_failure_returns_error_event_without_mock_fallback() -> None:
    service = AgentService(model_client=FailingModelClient(), research_provider=FakeTravelResearchProvider())

    session = await service.create_session("上海到杭州两天亲子游")
    await service.wait_for_idle()
    session = service.get_session(session.id)

    assert session.stage == "error"
    assert session.result is None
    assert session.pending_decision is None
    error_events = [event for event in session.events if event.event == "agent.error"]
    assert error_events
    assert "model unavailable" in error_events[-1].data["message"]


@pytest.mark.asyncio
async def test_create_session_returns_before_model_decision_finishes() -> None:
    model = BlockingModelClient()
    service = AgentService(model_client=model, research_provider=FakeTravelResearchProvider(), progress_interval_seconds=0.01)

    session = await asyncio.wait_for(
        service.create_session("上海到杭州两天亲子游，预算 3000"),
        timeout=0.2,
    )
    await model.started.wait()

    assert session.pending_decision is None
    assert [message.role for message in session.messages] == ["user"]
    initial_events = service.get_session(session.id).events
    assert [event.event for event in initial_events[:3]] == ["session.created", "agent.stage", "agent.plan"]
    assert {event.data["tool"] for event in initial_events if event.event == "agent.tool"} >= {
        "time_resolve",
        "holiday_check",
        "weather_check",
    }

    await asyncio.sleep(0.03)
    event_names = [event.event for event in service.get_session(session.id).events]
    assert "agent.progress" in event_names

    model.release.set()
    await service.wait_for_idle()
    completed = service.get_session(session.id)
    assert completed.pending_decision is not None
    assert completed.messages[-1].role == "assistant"


@pytest.mark.asyncio
async def test_model_timeout_returns_error_event() -> None:
    model = BlockingModelClient()
    service = AgentService(model_client=model, research_provider=FakeTravelResearchProvider(), progress_interval_seconds=0.01)
    service.model_timeout_seconds = 0.02

    session = await service.create_session("上海到杭州两天亲子游，预算 3000")
    await service.wait_for_idle()
    failed = service.get_session(session.id)

    assert failed.stage == "error"
    error_events = [event for event in failed.events if event.event == "agent.error"]
    assert error_events
    assert "模型调用超时" in error_events[-1].data["message"]


@pytest.mark.asyncio
async def test_model_timeout_switches_to_fallback_with_full_temporal_payload() -> None:
    model = TimeoutFallbackRecordingModelClient()
    service = AgentService(model_client=model, research_provider=FakeTravelResearchProvider(), progress_interval_seconds=0.01)
    service.model_timeout_seconds = 0.02

    session = await service.create_session(
        "杭州富阳出发，2026-06-05 下午 - 2026-06-06 下午，去 Hello Kitty 乐园，两大一小，两天一晚，预算 800 块。"
    )
    await model.primary_started.wait()
    await service.wait_for_idle()
    current = service.get_session(session.id)

    assert model.fallback_calls
    payload = model.fallback_calls[-1]["payload"]
    assert payload["temporal_context"]["date_range"] == {
        "start": "2026-06-05",
        "end": "2026-06-06",
        "start_period": "afternoon",
        "end_period": "afternoon",
    }
    assert payload["messages"][0]["content"].startswith("杭州富阳出发")
    assert payload["current_stage"] == "requirements_review"
    assert current.stage == "requirements_review"
    assert current.pending_decision is not None
    thinking_events = [event for event in current.events if event.event == "agent.thinking"]
    assert any(event.data["phase"] == "model_fallback" and event.data["status"] == "degraded" for event in thinking_events)


@pytest.mark.asyncio
async def test_model_timeout_after_snapshot_keeps_draft_and_reports_failure() -> None:
    model = TimeoutAfterFirstDecisionModelClient()
    service = AgentService(model_client=model, research_provider=FakeTravelResearchProvider(), progress_interval_seconds=0.01)
    service.model_timeout_seconds = 0.02

    session = await service.create_session("上海到杭州两天亲子游，预算 3000")
    await service.wait_for_idle()
    session = service.get_session(session.id)

    await service.add_message(session.id, message="确认继续", decision_id=session.pending_decision.id)
    await service.wait_for_idle()
    recovered = service.get_session(session.id)

    assert recovered.stage == "error"
    assert recovered.result is None and recovered.pending_decision is None
    assert recovered.events[-1].event == "agent.error"
    assert "超时" in recovered.messages[-1].content
    assert recovered.snapshots[-1].stage != "completed"


@pytest.mark.asyncio
async def test_timeout_never_invents_plan_or_prices() -> None:
    model = TimeoutAfterFirstDecisionModelClient()
    service = AgentService(model_client=model, research_provider=FakeTravelResearchProvider(), progress_interval_seconds=0.01)
    service.model_timeout_seconds = 0.02

    session = await service.create_session("杭州富阳出发，去 Hello Kitty 乐园，两大一小，两天一晚，预算 800 块。")
    await service.wait_for_idle()
    session = service.get_session(session.id)

    original = session.snapshots[-1].model_copy(deep=True)
    await service.add_message(session.id, message="确认继续", decision_id=session.pending_decision.id)
    await service.wait_for_idle()
    recovered = service.get_session(session.id)
    assert recovered.stage == "error" and recovered.result is None
    assert recovered.snapshots[-1].itinerary == original.itinerary
    assert recovered.snapshots[-1].meal_recommendations == original.meal_recommendations
    assert recovered.snapshots[-1].photo_spots == original.photo_spots
    assert not any(e.event=="agent.completed" for e in recovered.events)


@pytest.mark.asyncio
async def test_user_budget_change_is_sent_as_natural_language_decision() -> None:
    model = IntentAwareFakeModelClient()
    service = AgentService(model_client=model, research_provider=FakeTravelResearchProvider())
    session = await service.create_session("上海到杭州两天亲子游，预算 3000")
    await service.wait_for_idle()
    session = service.get_session(session.id)

    await service.add_message(
        session.id,
        message="预算改成 5000，酒店可以更舒服一点",
        decision_id=session.pending_decision.id,
    )
    await service.wait_for_idle()
    updated = service.get_session(session.id)

    assert model.calls[-1]["payload"]["user_message"] == "预算改成 5000，酒店可以更舒服一点"
    assert model.calls[-1]["payload"]["pending_decision"]["title"] == session.pending_decision.title
    assert model.calls[-1]["payload"]["next_stage"] == "plan_draft"
    assert updated.trip_request.budget_cny == 5000
    assert updated.snapshots[-1].summary == "预算 5000 元的方案摘要"


@pytest.mark.asyncio
async def test_answered_decisions_are_sent_to_model_payload() -> None:
    model = IntentAwareFakeModelClient()
    service = AgentService(model_client=model, research_provider=FakeTravelResearchProvider())
    session = await service.create_session("上海到杭州两天亲子游，预算 3000")
    await service.wait_for_idle()
    session = service.get_session(session.id)

    await service.add_message(
        session.id,
        message="本轮只确认「出行日期」：周末出行。",
        decision_id=session.pending_decision.id,
    )
    await service.wait_for_idle()

    assert model.calls[-1]["payload"]["answered_decisions"] == {"travel_date": "周末出行"}


@pytest.mark.asyncio
async def test_natural_language_confirmation_can_advance_and_complete() -> None:
    service = AgentService(model_client=IntentAwareFakeModelClient(), research_provider=FakeTravelResearchProvider())
    session = await service.create_session("上海到杭州两天亲子游，预算 3000")
    await service.wait_for_idle()
    session = service.get_session(session.id)

    # 三个业务取舍后直接交付，不再为生成操作发送第四条消息。
    for _ in range(3):
        await service.add_message(
            session.id,
            message="确认继续",
            decision_id=session.pending_decision.id if session.pending_decision else None,
        )
        await service.wait_for_idle()
        session = service.get_session(session.id)

    assert session.stage == "completed"
    assert session.result is not None
    assert session.result.bookings == []


@pytest.mark.asyncio
async def test_plan_draft_continues_when_search_is_unavailable() -> None:
    """复现云端只有模型服务的场景：确认需求时不得因缺少检索命令而中断。"""
    model = IntentAwareFakeModelClient()
    service = AgentService(
        model_client=model,
        research_provider=AgentReachResearchProvider(command="missing-mcporter-for-test"),
        xhs_research_provider=FakeXhsResearchProvider(),
    )
    session = await service.create_session("上海到杭州两天亲子游，预算 3000")
    await service.wait_for_idle()
    decision = service.get_session(session.id).pending_decision
    assert decision is not None
    await service.add_message(session.id, message="确认继续", decision_id=decision.id)
    await service.wait_for_idle()
    current = service.get_session(session.id)
    assert current.stage == "plan_draft"
    assert model.calls[-1]["payload"]["travel_references"] == []
    event = next(e for e in current.events if e.data.get("tool") == "agent_reach_search")
    assert event.data["status"] == "degraded"
    assert "核实" in event.data["output_summary"]
    assert "mcporter" not in event.data["output_summary"]


@pytest.mark.asyncio
async def test_plan_draft_payload_includes_agent_reach_references() -> None:
    model = IntentAwareFakeModelClient()
    research = FakeTravelResearchProvider()
    service = AgentService(model_client=model, research_provider=research)
    session = await service.create_session("上海到杭州两天亲子游，预算 3000")
    await service.wait_for_idle()
    session = service.get_session(session.id)

    await service.add_message(session.id, message="确认继续", decision_id=session.pending_decision.id)
    await service.wait_for_idle()
    current = service.get_session(session.id)
    plan_call = model.calls[-1]
    tool_events = [event for event in current.events if event.event == "agent.tool"]

    assert plan_call["stage"] == "requirements_review"
    assert plan_call["payload"]["next_stage"] == "plan_draft"
    assert plan_call["payload"]["travel_references"][0]["title"] == "杭州西湖亲子路线"
    assert "浙江自然博物院" in plan_call["payload"]["travel_references"][1]["summary"]
    assert any(event.data["tool"] == "agent_reach_search" for event in tool_events)


@pytest.mark.asyncio
async def test_plan_draft_payload_includes_traveler_profile_and_xhs_photo_examples() -> None:
    model = IntentAwareFakeModelClient()
    xhs = FakeXhsResearchProvider()
    service = AgentService(model_client=model, research_provider=FakeTravelResearchProvider(), xhs_research_provider=xhs)
    session = await service.create_session("上海到杭州两天亲子游，要适合孩子拍照，预算 3000")
    await service.wait_for_idle()
    session = service.get_session(session.id)

    await service.add_message(session.id, message="确认继续", decision_id=session.pending_decision.id)
    await service.wait_for_idle()
    current = service.get_session(session.id)
    payload = model.calls[-1]["payload"]
    tool_events = [event for event in current.events if event.event == "agent.tool"]

    assert payload["traveler_profile"] == "family_with_kids"
    assert xhs.calls[-1]["traveler_profile"] == "family_with_kids"
    assert payload["photo_spots"][0]["spot_name"] == "杭州湖边机位"
    assert payload["photo_spots"][0]["xhs_examples"][0]["source"] == "xiaohongshu"
    assert any(event.data["tool"] == "xhs_mcp_search" for event in tool_events)


@pytest.mark.asyncio
async def test_completed_recommendation_refresh_includes_xhs_photo_examples() -> None:
    model = IntentAwareFakeModelClient()
    xhs = FakeXhsResearchProvider()
    service = AgentService(
        model_client=model,
        research_provider=FakeTravelResearchProvider(),
        xhs_research_provider=xhs,
    )
    session = await service.create_session("上海到杭州两天亲子游，要小红书打卡，预算 3000")
    await service.wait_for_idle()
    session = service.get_session(session.id)

    for _ in range(3):
        await service.add_message(
            session.id,
            message="确认继续",
            decision_id=session.pending_decision.id if session.pending_decision else None,
        )
        await service.wait_for_idle()
        session = service.get_session(session.id)

    await service.add_message(
        session.id,
        message="重新推荐一下小红书打卡拍照方案",
        decision_id=None,
    )
    await service.wait_for_idle()

    payload = model.calls[-1]["payload"]
    assert model.calls[-1]["stage"] == "plan_draft"
    assert payload["photo_spots"][0]["xhs_examples"][0]["source"] == "xiaohongshu"
    assert xhs.calls[-1]["destination"] == "杭州"


@pytest.mark.asyncio
async def test_xhs_failure_degrades_to_empty_photo_examples_without_blocking_plan() -> None:
    model = IntentAwareFakeModelClient()
    service = AgentService(
        model_client=model,
        research_provider=FakeTravelResearchProvider(),
        xhs_research_provider=FailingXhsResearchProvider(),
    )
    session = await service.create_session("上海到杭州两天亲子游，要小红书打卡照，预算 3000")
    await service.wait_for_idle()
    session = service.get_session(session.id)

    await service.add_message(session.id, message="确认继续", decision_id=session.pending_decision.id)
    await service.wait_for_idle()
    current = service.get_session(session.id)
    payload = model.calls[-1]["payload"]
    xhs_events = [event for event in current.events if event.event == "agent.tool" and event.data["tool"] == "xhs_mcp_search"]

    assert current.stage != "error"
    assert payload["photo_spots"] == [] and xhs_events[-1].data["photo_spots"] == []
    assert xhs_events[-1].data["status"] == "degraded"


@pytest.mark.asyncio
async def test_snapshot_rejects_unsourced_meals_and_photo_examples() -> None:
    service = AgentService(
        model_client=RichRecommendationModelClient(),
        research_provider=FakeTravelResearchProvider(),
        xhs_research_provider=FakeXhsResearchProvider(),
    )

    session = await service.create_session("上海到杭州两天亲子游，要餐饮和打卡，预算 3000")
    await service.wait_for_idle()
    current = service.get_session(session.id)

    # 合成模型返回的菜名不来自任何商户工具，不能进入新快照。
    assert current.snapshots[-1].meal_recommendations == []
    assert current.snapshots[-1].photo_spots[0].xhs_examples == []  # 模型自报的引文没有工具依据


@pytest.mark.asyncio
async def test_snapshot_keeps_photo_spots_without_reviving_unsourced_meals() -> None:
    service = AgentService(
        model_client=RichRecommendationModelClient(),
        research_provider=FakeTravelResearchProvider(),
        xhs_research_provider=FakeXhsResearchProvider(),
    )
    session = await service.create_session("上海到杭州两天亲子游，要餐饮和打卡，预算 3000")
    await service.wait_for_idle()
    first = service.get_session(session.id).snapshots[-1]

    empty_decision = ModelDecision(
        stage="budget_tradeoff",
        message="预算确认",
        summary="继续沿用上一版推荐。",
        extracted_request=service.get_session(session.id).trip_request,
    )
    inherited = service._snapshot_from_decision(service.get_session(session.id), empty_decision)

    assert inherited.meal_recommendations == first.meal_recommendations
    assert inherited.photo_spots == first.photo_spots


@pytest.mark.asyncio
async def test_destination_change_refreshes_agent_reach_references() -> None:
    model = IntentAwareFakeModelClient()
    research = FakeTravelResearchProvider()
    service = AgentService(model_client=model, research_provider=research)
    session = await service.create_session("上海到杭州两天亲子游，预算 3000")
    await service.wait_for_idle()
    session = service.get_session(session.id)

    await service.add_message(session.id, message="目的地改成苏州，保留亲子主题", decision_id=session.pending_decision.id)
    await service.wait_for_idle()

    assert research.calls[-1]["destination"] == "苏州"
    assert model.calls[-1]["payload"]["travel_references"][0]["title"] == "苏州西湖亲子路线"


@pytest.mark.asyncio
async def test_agent_reach_failure_returns_error_without_mock_only_plan() -> None:
    service = AgentService(model_client=IntentAwareFakeModelClient(), research_provider=FailingTravelResearchProvider())
    session = await service.create_session("上海到杭州两天亲子游，预算 3000")
    await service.wait_for_idle()
    session = service.get_session(session.id)

    await service.add_message(session.id, message="确认继续", decision_id=session.pending_decision.id)
    await service.wait_for_idle()
    failed = service.get_session(session.id)

    assert failed.stage == "error"
    assert failed.snapshots[-1].stage == "requirements_review"
    error_events = [event for event in failed.events if event.event == "agent.error"]
    assert error_events
    assert "agent-reach command not found" in error_events[-1].data["message"]


def test_model_decision_validates_meals_and_photo_spots() -> None:
    decision = ModelDecision(
        stage="plan_draft",
        message="已生成",
        summary="含餐饮和打卡",
        meal_recommendations=[
            {
                "day": 1,
                "meal_type": "breakfast",
                "name": "酒店早餐",
                "area": "酒店",
                "why_fit": "省时间，适合亲子出发前补给。",
                "price_level": "budget",
                "estimated_cny": 80,
                "kid_friendly": True,
                "notes": "优先选择有儿童餐具的酒店。",
            }
        ],
        photo_spots=[
            {
                "spot_name": "白堤",
                "best_time": "清晨",
                "pose_idea": "沿堤慢走抓拍。",
                "route_hint": "从断桥顺路进入。",
                "xhs_examples": [
                    {
                        "title": "白堤亲子照",
                        "author": "小红书用户",
                        "url": "https://www.xiaohongshu.com/explore/white",
                        "cover_url": "https://ci.xiaohongshu.com/white",
                        "note_id": "white",
                        "source": "xiaohongshu",
                    }
                ],
            }
        ],
    )

    assert decision.meal_recommendations[0].meal_type == "breakfast"
    assert decision.photo_spots[0].xhs_examples[0].note_id == "white"


def test_agent_reach_provider_parses_mcporter_exa_output() -> None:
    provider = AgentReachResearchProvider(max_results=2)
    output = {
        "content": [
            {
                "type": "text",
                "text": (
                    "Title: 杭州亲子游两天全攻略\n"
                    "URL: https://example.test/hangzhou-family\n"
                    "Published: N/A\n"
                    "Author: N/A\n"
                    "Highlights:\n"
                    "Day 1：西湖文化漫游 + 浙江自然博物院。\n"
                    "[...]\n"
                    "\n---\n\n"
                    "Title: 京杭大运河亲子路线\n"
                    "URL: https://example.test/canal\n"
                    "Highlights:\n"
                    "适合傍晚安排拱宸桥和小河直街。\n"
                ),
            }
        ]
    }

    references = provider._parse_references(json.dumps(output), "杭州 2天 亲子 行程")

    assert references[0].title == "杭州亲子游两天全攻略"
    assert references[0].url == "https://example.test/hangzhou-family"
    assert references[0].platform == "agent-reach/exa"
    assert "浙江自然博物院" in references[0].summary
    assert references[1].title == "京杭大运河亲子路线"


@pytest.mark.asyncio
async def test_agent_reach_provider_reports_missing_mcporter() -> None:
    provider = AgentReachResearchProvider(command="missing-mcporter-for-test")

    with pytest.raises(AgentReachUnavailableError, match="mcporter"):
        await provider.search(
            TripRequest(
                origin="上海",
                destination="杭州",
                days=2,
                travelers=2,
                budget_cny=3000,
                interests=["亲子"],
            )
        )


def test_xhs_mcp_provider_parses_go_mcp_search_response() -> None:
    provider = XhsMcpResearchProvider(endpoint="http://127.0.0.1:18080", max_results=2)
    raw = {
        "content": [
            {
                "type": "text",
                "text": json.dumps(
                    {
                        "notes": [
                            {
                                "id": "note-1",
                                "title": "西湖亲子打卡",
                                "author": {"nickname": "杭州妈妈"},
                                "url": "https://www.xiaohongshu.com/explore/note-1",
                                "images": ["https://ci.xiaohongshu.com/note-1-cover"],
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
            }
        ]
    }

    examples = provider._parse_note_examples(raw)

    assert examples[0].title == "西湖亲子打卡"
    assert examples[0].author == "杭州妈妈"
    assert examples[0].cover_url == "https://ci.xiaohongshu.com/note-1-cover"
    assert examples[0].source == "xiaohongshu"


def test_default_xhs_provider_prefers_mcp_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XHS_MCP_ENDPOINT", "http://127.0.0.1:18080/mcp")
    monkeypatch.setenv("MEDIA_CRAWLER_XHS_COMMAND", "uv run main.py")
    monkeypatch.setenv("XHS_COOKIES", "a1=a1-1; web_session=session-1")

    provider = default_xhs_research_provider()

    assert isinstance(provider, XhsMcpResearchProvider)


def test_default_xhs_provider_uses_cli_when_no_mcp_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("XHS_MCP_ENDPOINT", raising=False)
    monkeypatch.setenv("XHS_COOKIES", "a1=a1-1; web_session=session-1; webId=web-1")
    monkeypatch.setenv("MEDIA_CRAWLER_XHS_COMMAND", "uv run main.py")

    provider = default_xhs_research_provider()

    assert isinstance(provider, XhsCliResearchProvider)


def test_default_xhs_provider_ignores_legacy_cookie_for_cli_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("XHS_MCP_ENDPOINT", raising=False)
    monkeypatch.delenv("XHS_COOKIES", raising=False)
    monkeypatch.setenv("MEDIA_CRAWLER_XHS_COOKIES", "a1=a1-legacy; web_session=session-legacy")

    provider = default_xhs_research_provider()

    assert isinstance(provider, XhsCliResearchProvider)


def test_default_xhs_provider_does_not_auto_start_media_crawler_when_root_configured(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("XHS_MCP_ENDPOINT", raising=False)
    monkeypatch.delenv("XHS_COOKIES", raising=False)
    monkeypatch.delenv("MEDIA_CRAWLER_XHS_COOKIES", raising=False)
    monkeypatch.delenv("MEDIA_CRAWLER_XHS_COMMAND", raising=False)
    monkeypatch.setenv("MEDIA_CRAWLER_XHS_ROOT", str(tmp_path))

    provider = default_xhs_research_provider()

    assert isinstance(provider, XhsCliResearchProvider)


def test_xhshow_provider_generates_media_crawler_style_search_id() -> None:
    search_id = XhshowXhsSearchProvider(cookies="a1=a1-1")._search_id("杭州 西湖")

    assert search_id
    assert search_id != "杭州 西湖"
    assert all(char in "0123456789abcdefghijklmnopqrstuvwxyz" for char in search_id)


@pytest.mark.asyncio
async def test_xhs_mcp_provider_sends_json_rpc_search_payload(monkeypatch: pytest.MonkeyPatch) -> None:
    sent_payloads: list[dict] = []

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"result": {"notes": []}}

    class FakeAsyncClient:
        def __init__(self, *, timeout: float, trust_env: bool) -> None:
            self.timeout = timeout
            self.trust_env = trust_env

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb) -> None:
            return None

        async def post(self, endpoint: str, json: dict) -> FakeResponse:
            sent_payloads.append({"endpoint": endpoint, "json": json, "timeout": self.timeout, "trust_env": self.trust_env})
            return FakeResponse()

    import httpx

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)
    provider = XhsMcpResearchProvider(endpoint="http://127.0.0.1:18080/mcp", timeout_seconds=7, max_results=2)

    await provider._call_mcp("search", {"keyword": "杭州 西湖 亲子 打卡 拍照", "limit": 2})

    assert sent_payloads == [
        {
            "endpoint": "http://127.0.0.1:18080/mcp",
            "json": {
                "jsonrpc": "2.0",
                "id": sent_payloads[0]["json"]["id"],
                "method": "search",
                "params": {"keyword": "杭州 西湖 亲子 打卡 拍照", "limit": 2},
            },
            "timeout": 7,
            "trust_env": False,
        }
    ]


@pytest.mark.asyncio
async def test_xhs_mcp_provider_no_notes_no_generated_spots(monkeypatch) -> None:
    provider = XhsMcpResearchProvider(endpoint="http://127.0.0.1:18080", max_results=2)
    async def empty(method, params):
        assert "城堡广场" not in params["keyword"]
        return {"notes":[]}
    monkeypatch.setattr(provider,"_call_mcp",empty)
    spots = await provider.search_photo_examples(
        request=TripRequest(origin="杭州", destination="安吉 Hello Kitty 乐园", days=2),
        traveler_profile="family_with_kids")
    assert spots == []


@pytest.mark.asyncio
async def test_xhshow_provider_sends_signed_search_payload(monkeypatch: pytest.MonkeyPatch) -> None:
    sent_payloads: list[dict] = []

    class FakeResponse:
        status_code = 200

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {
                "success": True,
                "data": {
                    "items": [
                        {
                            "id": "note-1",
                            "model_type": "note",
                            "note_card": {
                                "display_title": "安吉 Hello Kitty 城堡拍照",
                                "user": {"nickname": "亲子旅行家"},
                                "cover": {"url_default": "https://ci.xiaohongshu.com/note-1-cover"},
                            },
                            "xsec_source": "pc_search",
                            "xsec_token": "token-1",
                        }
                    ],
                    "has_more": False,
                },
            }

    class FakeAsyncClient:
        def __init__(self, *, timeout: float, trust_env: bool) -> None:
            self.timeout = timeout
            self.trust_env = trust_env

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb) -> None:
            return None

        async def post(self, url: str, data: str, headers: dict) -> FakeResponse:
            sent_payloads.append(
                {
                    "url": url,
                    "data": json.loads(data),
                    "headers": headers,
                    "timeout": self.timeout,
                    "trust_env": self.trust_env,
                }
            )
            return FakeResponse()

    def fake_sign_headers(*, uri: str, cookies: str, payload: dict) -> dict:
        sent_payloads.append({"sign_uri": uri, "sign_cookies": cookies, "sign_payload": payload})
        return {"x-s": "XYS_test", "x-s-common": "common", "x-t": "1", "x-b3-traceid": "trace"}

    import httpx

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr("travel_agent.xhs._sign_xhshow_headers_post", fake_sign_headers)
    provider = XhshowXhsSearchProvider(cookies="a1=a1-1; web_session=session-1", timeout_seconds=5, max_results=2)

    spots = await provider.search_photo_examples(
        request=TripRequest(
            origin="杭州富阳",
            destination="安吉 Hello Kitty 乐园",
            days=2,
            travelers=3,
            budget_cny=1300,
            interests=["亲子"],
        ),
        traveler_profile="family_with_kids",
    )

    assert sent_payloads[0] == {
        "sign_uri": "/api/sns/web/v1/search/notes",
        "sign_cookies": "a1=a1-1; web_session=session-1",
        "sign_payload": sent_payloads[0]["sign_payload"],
    }
    assert sent_payloads[0]["sign_payload"]["keyword"] == "安吉 Hello Kitty 乐园 亲子 打卡 拍照"
    assert sent_payloads[0]["sign_payload"]["page_size"] == 2
    assert sent_payloads[1]["url"] == "https://edith.xiaohongshu.com/api/sns/web/v1/search/notes"
    assert sent_payloads[1]["headers"]["Cookie"] == "a1=a1-1; web_session=session-1"
    assert sent_payloads[1]["headers"]["X-S"] == "XYS_test"
    assert sent_payloads[1]["timeout"] == 5
    assert sent_payloads[1]["trust_env"] is False
    assert spots[0].spot_name == "安吉 Hello Kitty 城堡拍照" and not spots[0].best_time
    assert spots[0].xhs_examples[0].title == "安吉 Hello Kitty 城堡拍照"
    assert spots[0].xhs_examples[0].url == "https://www.xiaohongshu.com/explore/note-1?xsec_token=token-1&xsec_source=pc_search"
    assert spots[0].xhs_examples[0].cover_url == "https://ci.xiaohongshu.com/note-1-cover"


@pytest.mark.asyncio
async def test_xhshow_provider_failure_degrades_quickly(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeAsyncClient:
        def __init__(self, *, timeout: float, trust_env: bool) -> None:
            self.timeout = timeout
            self.trust_env = trust_env

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb) -> None:
            return None

        async def post(self, url: str, data: str, headers: dict):
            raise RuntimeError("xhs rejected")

    import httpx

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(
        "travel_agent.xhs._sign_xhshow_headers_post",
        lambda *, uri, cookies, payload: {"x-s": "x", "x-s-common": "c", "x-t": "1", "x-b3-traceid": "t"},
    )
    provider = XhshowXhsSearchProvider(cookies="a1=a1-1", timeout_seconds=1, max_results=2)

    with pytest.raises(XhsResearchUnavailableError, match="小红书 xhshow 搜索失败"):
        await provider.search_photo_examples(
            request=TripRequest(
                origin="杭州富阳",
                destination="安吉 Hello Kitty 乐园",
                days=2,
                travelers=3,
                budget_cny=1300,
                interests=["亲子"],
            ),
            traveler_profile="family_with_kids",
        )


@pytest.mark.asyncio
async def test_xhs_cli_provider_checks_status_and_parses_search_json(monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[list[str]] = []

    class FakeProcess:
        def __init__(self, stdout: bytes, returncode: int = 0) -> None:
            self._stdout = stdout
            self.returncode = returncode

        async def communicate(self) -> tuple[bytes, bytes]:
            return self._stdout, b""

    async def fake_create_subprocess_exec(*command, **kwargs) -> FakeProcess:
        commands.append(list(command))
        if command[:3] == ("xhs", "status", "--json"):
            return FakeProcess(
                json.dumps(
                    {
                        "ok": True,
                        "schema_version": "1",
                        "data": {"authenticated": True, "user": {"nickname": "tester"}},
                    },
                    ensure_ascii=False,
                ).encode()
            )
        if command[1] == "read":
            return FakeProcess(json.dumps({"ok": True, "data": {"items": [
                {"note_card": {"desc": "广场适合拍城堡全景。"}}
            ]}}).encode())
        return FakeProcess(
            json.dumps(
                {
                    "ok": True,
                    "schema_version": "1",
                    "data": {
                        "items": [
                            {
                                "id": "note-1",
                                "xsec_token": "token-1",
                                "note_card": {
                                    "display_title": "安吉 Hello Kitty 城堡拍照",
                                    "user": {"nickname": "亲子旅行家"},
                                    "cover": {"url_default": "https://ci.xiaohongshu.com/note-1-cover"},
                                },
                            }
                        ]
                    },
                },
                ensure_ascii=False,
            ).encode()
        )

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_create_subprocess_exec)
    provider = XhsCliResearchProvider(command=["xhs"], timeout_seconds=3, max_results=2)

    spots = await provider.search_photo_examples(
        request=TripRequest(
            origin="杭州富阳",
            destination="安吉 Hello Kitty 乐园",
            days=2,
            travelers=3,
            budget_cny=1300,
            interests=["亲子"],
        ),
        traveler_profile="family_with_kids",
    )

    assert commands == [
        ["xhs", "status", "--json"],
        ["xhs", "search", "安吉 Hello Kitty 乐园 亲子", "--sort", "popular", "--type", "all", "--page", "1", "--json"],
        ["xhs", "read", "https://www.xiaohongshu.com/search_result/note-1?xsec_token=token-1&xsec_source=pc_search", "--json"],
    ]
    assert spots[0].spot_name == "安吉 Hello Kitty 城堡拍照"
    assert spots[0].xhs_examples[0].excerpt == "广场适合拍城堡全景。"
    assert spots[0].xhs_examples[0].title == "安吉 Hello Kitty 城堡拍照"
    assert spots[0].xhs_examples[0].author == "亲子旅行家"
    assert spots[0].xhs_examples[0].url == "https://www.xiaohongshu.com/search_result/note-1?xsec_token=token-1&xsec_source=pc_search"
    assert spots[0].xhs_examples[0].cover_url == "https://ci.xiaohongshu.com/note-1-cover"


@pytest.mark.asyncio
async def test_xhs_cli_provider_degrades_when_status_is_not_authenticated(monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[list[str]] = []

    class FakeProcess:
        returncode = 0

        async def communicate(self) -> tuple[bytes, bytes]:
            return (
                json.dumps(
                    {"ok": True, "schema_version": "1", "data": {"authenticated": False}},
                    ensure_ascii=False,
                ).encode(),
                b"",
            )

    async def fake_create_subprocess_exec(*command, **kwargs) -> FakeProcess:
        commands.append(list(command))
        return FakeProcess()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_create_subprocess_exec)
    provider = XhsCliResearchProvider(command=["xhs"], timeout_seconds=3, max_results=2)

    spots = await provider.search_photo_examples(
        request=TripRequest(
            origin="杭州富阳",
            destination="安吉 Hello Kitty 乐园",
            days=2,
            travelers=3,
            budget_cny=1300,
            interests=["亲子"],
        ),
        traveler_profile="family_with_kids",
    )

    assert spots == []
    assert commands == [["xhs", "status", "--json"]]


def test_xhs_cli_provider_builds_subprocess_env_without_no_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NO_PROXY", "::1/128,localhost")
    monkeypatch.setenv("no_proxy", "::1/128,localhost")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example:8080")
    provider = XhsCliResearchProvider(command=["xhs"])

    env = provider._subprocess_env()

    assert "NO_PROXY" not in env
    assert "no_proxy" not in env
    assert env["HTTPS_PROXY"] == "http://proxy.example:8080"


def test_xhs_cli_provider_defaults_to_current_python_environment_command() -> None:
    provider = XhsCliResearchProvider()

    assert provider.command[0].endswith("/xhs") or provider.command == ["xhs"]


def test_runtime_env_loader_reads_dotenv_without_overriding_existing_values(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text(
        "XHS_MCP_ENDPOINT=http://127.0.0.1:18080/mcp\n"
        "XHS_MCP_MAX_RESULTS=5\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("XHS_MCP_MAX_RESULTS", "9")
    monkeypatch.delenv("XHS_MCP_ENDPOINT", raising=False)

    load_runtime_env(tmp_path)

    assert load_runtime_env(tmp_path) is True
    assert __import__("os").environ["XHS_MCP_ENDPOINT"] == "http://127.0.0.1:18080/mcp"
    assert __import__("os").environ["XHS_MCP_MAX_RESULTS"] == "9"


def test_runtime_env_loader_reads_local_secrets_after_dotenv_without_overriding_existing_values(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dotenv = tmp_path / ".env"
    local_dotenv = tmp_path / ".env.local"
    dotenv.write_text("MEDIA_CRAWLER_XHS_ROOT=/tmp/MediaCrawler\n", encoding="utf-8")
    local_dotenv.write_text("MEDIA_CRAWLER_XHS_COOKIES=web_session=local-session\n", encoding="utf-8")
    monkeypatch.delenv("MEDIA_CRAWLER_XHS_ROOT", raising=False)
    monkeypatch.delenv("MEDIA_CRAWLER_XHS_COOKIES", raising=False)

    assert load_runtime_env(tmp_path) is True

    assert __import__("os").environ["MEDIA_CRAWLER_XHS_ROOT"] == "/tmp/MediaCrawler"
    assert __import__("os").environ["MEDIA_CRAWLER_XHS_COOKIES"] == "web_session=local-session"


@pytest.mark.asyncio
async def test_xhs_mcp_provider_reports_missing_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("XHS_MCP_ENDPOINT", raising=False)
    provider = XhsMcpResearchProvider(endpoint="")

    with pytest.raises(XhsResearchUnavailableError, match="XHS_MCP_ENDPOINT"):
        await provider.search_photo_examples(
            request=TripRequest(
                origin="上海",
                destination="杭州",
                days=2,
                travelers=2,
                budget_cny=3000,
                interests=["亲子"],
            ),
            traveler_profile="family_with_kids",
        )


def test_media_crawler_provider_parses_jsonl_output(tmp_path: Path) -> None:
    output = tmp_path / "xhs.jsonl"
    output.write_text(
        json.dumps(
            {
                "note_id": "note-1",
                "title": "安吉 Hello Kitty 城堡打卡",
                "nickname": "亲子旅行家",
                "note_url": "https://www.xiaohongshu.com/explore/note-1",
                "image_list": ["https://ci.xiaohongshu.com/note-1-cover"],
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    provider = MediaCrawlerXhsResearchProvider(command=["mediacrawler"], output_path=output, max_results=2)

    examples = provider._parse_jsonl_output(output)

    assert examples[0].title == "安吉 Hello Kitty 城堡打卡"
    assert examples[0].author == "亲子旅行家"
    assert examples[0].url == "https://www.xiaohongshu.com/explore/note-1"
    assert examples[0].cover_url == "https://ci.xiaohongshu.com/note-1-cover"
    assert examples[0].note_id == "note-1"


def test_media_crawler_provider_reads_latest_search_jsonl_from_output_directory(tmp_path: Path) -> None:
    output_dir = tmp_path / "xhs-output"
    jsonl_dir = output_dir / "xhs" / "jsonl"
    jsonl_dir.mkdir(parents=True)
    old_file = jsonl_dir / "search_contents_2026-06-03.jsonl"
    new_file = jsonl_dir / "search_contents_2026-06-04.jsonl"
    old_file.write_text(
        json.dumps({"note_id": "old", "title": "旧数据", "note_url": "https://www.xiaohongshu.com/explore/old"}, ensure_ascii=False)
        + "\n",
        encoding="utf-8",
    )
    new_file.write_text(
        json.dumps({"note_id": "new", "title": "新数据", "note_url": "https://www.xiaohongshu.com/explore/new"}, ensure_ascii=False)
        + "\n",
        encoding="utf-8",
    )
    provider = MediaCrawlerXhsResearchProvider(command=["true"], output_path=output_dir, max_results=2)

    examples = provider._parse_output_examples(output_dir)

    assert [example.note_id for example in examples] == ["new"]


def test_media_crawler_provider_renders_configured_command_template(tmp_path: Path) -> None:
    output = tmp_path / "xhs.jsonl"
    provider = MediaCrawlerXhsResearchProvider(
        command=["uv", "run", "main.py", "--keyword={keyword}", "--out", "{output_path}", "--limit", "{limit}"],
        output_path=output,
        max_results=2,
    )

    command = provider._render_command(keyword="杭州 亲子 打卡", output_path=output)

    assert command == [
        "uv",
        "run",
        "main.py",
        "--keyword=杭州 亲子 打卡",
        "--out",
        str(output),
        "--limit",
        "2",
    ]


def test_media_crawler_provider_builds_default_command_from_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "MediaCrawler"
    root.mkdir()
    output = tmp_path / "xhs-output"
    monkeypatch.delenv("MEDIA_CRAWLER_XHS_COOKIES", raising=False)
    provider = MediaCrawlerXhsResearchProvider(root_path=root, output_path=output, max_results=2)

    command = provider._render_command(keyword="安吉 Hello Kitty 乐园 亲子 打卡 拍照", output_path=output)

    assert provider.root_path == root
    assert command == [
        "uv",
        "run",
        "main.py",
        "--platform",
        "xhs",
        "--lt",
        "qrcode",
        "--type",
        "search",
        "--keywords",
        "安吉 Hello Kitty 乐园 亲子 打卡 拍照",
        "--save_data_option",
        "jsonl",
        "--save_data_path",
        str(output),
        "--crawler_max_notes_count",
        "2",
        "--get_comment",
        "false",
    ]


def test_media_crawler_provider_uses_cookie_login_when_cookie_configured(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "MediaCrawler"
    root.mkdir()
    output = tmp_path / "xhs-output"
    monkeypatch.setenv("MEDIA_CRAWLER_XHS_COOKIES", "web_session=session-1; a1=a1-1")
    provider = MediaCrawlerXhsResearchProvider(root_path=root, output_path=output, max_results=2)

    command = provider._render_command(keyword="安吉 Hello Kitty 乐园 亲子 打卡 拍照", output_path=output)

    assert "--lt" in command
    assert command[command.index("--lt") + 1] == "cookie"
    assert "--cookies" in command
    assert command[command.index("--cookies") + 1] == "web_session=session-1; a1=a1-1"
    assert "--headless" in command
    assert command[command.index("--headless") + 1] == "true"


@pytest.mark.asyncio
async def test_media_crawler_provider_failure_degrades_to_empty_photo_spots(tmp_path: Path) -> None:
    provider = MediaCrawlerXhsResearchProvider(
        command=["missing-mediacrawler-for-test"],
        output_path=tmp_path / "missing.jsonl",
        max_results=2,
    )

    spots = await provider.search_photo_examples(
        request=TripRequest(
            origin="上海",
            destination="杭州",
            days=2,
            travelers=2,
            budget_cny=3000,
            interests=["亲子"],
        ),
        traveler_profile="family_with_kids",
    )

    assert spots == []


@pytest.mark.asyncio
async def test_hello_kitty_trip_resolves_to_anji_destination_context() -> None:
    model = IntentAwareFakeModelClient()
    service = AgentService(model_client=model, research_provider=FakeTravelResearchProvider())

    session = await service.create_session("杭州富阳出发，去 Hello Kitty 乐园，两大一小，两天一晚，预算 800 块。")
    await service.wait_for_idle()
    current = service.get_session(session.id)

    payload = model.calls[-1]["payload"]
    context = payload["destination_context"]
    tool_events = [event for event in current.events if event.event == "agent.tool"]

    assert context["poi_name"] == "安吉 Hello Kitty 乐园"
    assert context["city"] == "湖州安吉"
    assert context["origin"] == "杭州富阳"
    assert context["trip_type"] == "亲子周边短途"
    assert any(event.data["tool"] == "poi_resolve" for event in tool_events)


@pytest.mark.asyncio
async def test_plan_payload_includes_domain_knowledge_references_without_fake_evaluation() -> None:
    model = IntentAwareFakeModelClient()
    service = AgentService(model_client=model, research_provider=FakeTravelResearchProvider())
    session = await service.create_session("杭州富阳出发，去 Hello Kitty 乐园，两大一小，两天一晚，预算 800 块。")
    await service.wait_for_idle()
    session = service.get_session(session.id)

    await service.add_message(session.id, message="确认继续", decision_id=session.pending_decision.id)
    await service.wait_for_idle()
    current = service.get_session(session.id)
    payload = model.calls[-1]["payload"]
    tool_names = {event.data["tool"] for event in current.events if event.event == "agent.tool"}

    assert payload["domain_knowledge"]["poi_name"] == "安吉 Hello Kitty 乐园"
    assert "儿童身高" in " ".join(payload["domain_knowledge"]["risks"])
    assert payload["travel_references"][0]["title"] == "安吉 Hello Kitty 乐园两天一晚亲子攻略"
    assert payload["candidate_plans"] == []
    assert "plan_evaluation" not in payload
    assert {"domain_knowledge", "agent_reach_search"} <= tool_names
    assert "plan_evaluate" not in tool_names


@pytest.mark.asyncio
async def test_small_budget_alone_does_not_prove_shortage() -> None:
    service = AgentService(model_client=LegacyOptionsModelClient(), research_provider=FakeTravelResearchProvider())

    session = await service.create_session("杭州富阳出发，去 Hello Kitty 乐园，两大一小，两天一晚，预算 800 块。")
    await service.wait_for_idle()
    current = service.get_session(session.id)

    assert current.pending_decision is not None
    budget_items = [item for item in current.pending_decision.decision_items if item.title == "预算取舍"]
    # 即使明确给出较低预算，未查到可比报价也不能强迫用户加钱或缩短行程。
    assert not budget_items


@pytest.mark.asyncio
async def test_answered_single_decision_item_is_not_repeated() -> None:
    service = AgentService(model_client=LegacyOptionsModelClient(), research_provider=FakeTravelResearchProvider())

    session = await service.create_session("杭州富阳出发，去 Hello Kitty 乐园，两大一小，两天一晚，预算 800 块。")
    await service.wait_for_idle()
    session = service.get_session(session.id)

    assert session.pending_decision is not None
    assert any(item.title == "交通方式" for item in session.pending_decision.decision_items)

    await service.add_message(
        session.id,
        message="本轮只确认「交通方式」：自驾。",
        decision_id=session.pending_decision.id,
    )
    await service.wait_for_idle()
    current = service.get_session(session.id)

    assert current.pending_decision is not None
    assert all(item.title != "交通方式" for item in current.pending_decision.decision_items)


@pytest.mark.asyncio
async def test_answered_pace_decision_is_not_repeated_with_synonym_title() -> None:
    service = AgentService(
        model_client=RepeatedSemanticDecisionModelClient(repeated_title="游玩强度", repeated_option="轻松优先"),
        research_provider=FakeTravelResearchProvider(),
    )

    session = await service.create_session("上海到杭州两天亲子游，预算 3000")
    await service.wait_for_idle()
    session = service.get_session(session.id)

    assert session.pending_decision is not None
    assert any(item.title == "旅行节奏" for item in session.pending_decision.decision_items)

    await service.add_message(
        session.id,
        message="本轮只确认「旅行节奏」：轻松优先。",
        decision_id=session.pending_decision.id,
    )
    await service.wait_for_idle()
    current = service.get_session(session.id)

    assert current.answered_decisions["pace"] == "轻松优先"
    assert current.pending_decision is None or all(
        item.title != "游玩强度" for item in current.pending_decision.decision_items
    )


@pytest.mark.asyncio
async def test_answered_travel_date_is_not_repeated_from_legacy_options() -> None:
    service = AgentService(model_client=LegacyOptionsModelClient(), research_provider=FakeTravelResearchProvider())

    session = await service.create_session("上海到杭州两天亲子游，预算 3000")
    await service.wait_for_idle()
    session = service.get_session(session.id)

    assert session.pending_decision is not None
    assert any(item.title == "出行时间" for item in session.pending_decision.decision_items)

    await service.add_message(
        session.id,
        message="本轮只确认「出行时间」：2026-06-15 上午 - 2026-06-16 下午。",
        decision_id=session.pending_decision.id,
    )
    await service.wait_for_idle()
    current = service.get_session(session.id)

    assert current.answered_decisions["travel_date"] == "2026-06-15 上午 - 2026-06-16 下午"
    assert current.pending_decision is not None
    assert all(item.title != "出行时间" for item in current.pending_decision.decision_items)


@pytest.mark.asyncio
async def test_answered_budget_preference_without_quotes_does_not_require_tradeoff() -> None:
    service = AgentService(model_client=LegacyOptionsModelClient(), research_provider=FakeTravelResearchProvider())

    session = await service.create_session("杭州富阳出发，去 Hello Kitty 乐园，两大一小，两天一晚，预算 800 块。")
    await service.wait_for_idle()
    session = service.get_session(session.id)

    assert session.pending_decision is not None
    assert all(item.title != "预算取舍" for item in session.pending_decision.decision_items)

    await service.add_message(
        session.id,
        message="本轮只确认「预算偏好」：预算维持 800。",
        decision_id=session.pending_decision.id,
    )
    await service.wait_for_idle()
    current = service.get_session(session.id)

    assert current.answered_decisions["budget"] == "预算维持 800"
    assert current.pending_decision is not None
    titles = [item.title for item in current.pending_decision.decision_items]
    assert "预算偏好" not in titles
    assert "预算取舍" not in titles


@pytest.mark.asyncio
async def test_meal_request_without_prices_does_not_inject_budget_question() -> None:
    service = AgentService(model_client=LegacyOptionsModelClient(), research_provider=FakeTravelResearchProvider())

    session = await service.create_session("上海到杭州两天亲子游，想要三餐推荐和小红书打卡，预算 3000")
    await service.wait_for_idle()
    current = service.get_session(session.id)

    assert current.pending_decision is not None
    meal_items = [item for item in current.pending_decision.decision_items if item.title == "餐饮预算"]
    # 仅要求推荐三餐不会改变总预算，不得因此自动追加必答题。
    assert not meal_items


@pytest.mark.asyncio
async def test_steering_discards_late_model_response(tmp_path):
    """旧客户端即使在收到取消后仍返回，归档与最终可见的快照也只能来自新日期。"""
    from travel_agent.plan_store import JsonPlanStore

    started, cancelled, release = asyncio.Event(), asyncio.Event(), asyncio.Event()

    class DelayedModel(FakeModelClient):
        async def decide(self, *, stage, payload):
            if payload["user_message"] == "本周六杭州去安吉":
                started.set()
                try:
                    await release.wait()
                except asyncio.CancelledError:
                    cancelled.set()
                    await release.wait()
                result = await super().decide(stage=stage, payload=payload)
                return result.model_copy(update={"summary": "过期规划"})
            return await super().decide(stage=stage, payload=payload)

    service = AgentService(model_client=DelayedModel(), plan_store=JsonPlanStore(tmp_path/"plans.json"),
                           research_provider=FakeTravelResearchProvider(), xhs_research_provider=FakeXhsResearchProvider())
    session = await service.create_session("本周六杭州去安吉")
    await asyncio.wait_for(started.wait(), 10)
    await service.add_message(session.id, message="改成周日")
    await asyncio.wait_for(cancelled.wait(), 10)
    release.set()
    await asyncio.wait_for(service.wait_for_idle(), 15)
    final = service.plan_store.get(session.id).session
    assert final.snapshots and all(s.summary != "过期规划" for s in final.snapshots)
    assert final.snapshots[-1].temporal_context.date_range.start.weekday() == 6
