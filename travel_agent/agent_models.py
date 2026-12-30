from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, Field, PrivateAttr, ValidationError, field_validator, model_validator

from travel_agent.forecast_text import forecast_text
from travel_agent.review_questions import archived_issues, review_question
from travel_agent.budget_intent import BudgetState
from travel_agent.turn_intent import Topic, TurnIntent
from .trip_references import ResearchScope, TravelReferences
from travel_agent.trip_duration import asks_trip_duration
from travel_agent.harness.models import Check
from travel_agent.deals.models import Results
from travel_agent.deals.hotel_discovery import ReviewLink
from travel_agent.deals.nearby_stays import HotelPlace
from travel_agent.deals.planning import Intent
from travel_agent.coach.models import Hint, Suggestion
from travel_agent.activity_order import UndoMove
from travel_agent.activity_semantics import ActivityMark
from travel_agent.schedule_checks import Connection
from travel_agent.domain import CandidatePlan, DestinationContext, DomainKnowledge, PlanEvaluation
from travel_agent.reservations import Reservation
from travel_agent.map_models import ChargingStop
from travel_agent.meal_budget import MealBudgetLine
from travel_agent.actual_expenses import ActualExpense
from travel_agent.models import verified_quotes, DayPlan, MockBooking, QuoteOption, TripPlanResult, TripRequest
from travel_agent.travel_context import HolidayContext, TemporalContext, WeatherContext


AgentStage = Literal[
    "requirements_review",
    "plan_draft",
    "budget_tradeoff",
    "final_confirmation",
    "completed",
    "error",
]

PlanBlockKind = Literal[
    "environment",
    "itinerary",
    "meals",
    "photos",
    "lodging",
    "budget",
    "risks",
]


class AgentAction(StrEnum):
    ADVISE = "advise"
    ACCEPT = "accept"
    REVISE = "revise"
    CONFIRM = "confirm"


class ChatMessage(BaseModel):
    checks: list[Check] = Field(default_factory=list)
    # 来源报价由服务端附加，不能从模型输出直接填充。
    results: Results | None = None
    # 地图只证明位置，独立于可参与比价的房源和行程推荐。
    nearby_hotels: list[HotelPlace] = Field(default_factory=list, max_length=3)
    # 评论链接只关联本条已核实的酒店，不从旧回复或模型输出推断。
    review_links: list[ReviewLink] = Field(default_factory=list, max_length=3)
    suggestions: list[Suggestion] = Field(default_factory=list, max_length=12)
    id: str = Field(default_factory=lambda: f"msg_{uuid4().hex[:10]}")
    role: Literal["user", "assistant", "system"] = "user"
    content: str

    @field_validator("content")
    @classmethod
    def readable_reply(cls, value, info):
        # 聊天展示和复制共用同一个值，用户输入始终逐字保留。
        return forecast_text(value) if info.data.get("role") == "assistant" else value

    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


# 人数备选描述的是互斥的整组组合；说明里提到景点、房型不改变题意。
PARTY_SIZE_TITLES = ("出行人数", "同行人数", "人数", "出游人数", "几人同行")


# 不把独立的“出发时间”归到起点，避免用户报过城市后跳过日期问题。
ORIGIN_TITLES = ("出发城市", "出发地点", "出发地", "出发位置", "出发站", "出发点",
                 "从哪座城市出发", "从哪个城市出发", "从哪儿出发", "从哪里出发", "从哪出发", "出发的城市", "出发地在哪")
# 只允许城市文字，不接收浏览器坐标、详细地址或自由格式定位对象。
OriginHint = Annotated[str, Field(min_length=2, max_length=24, pattern=r"^[\p{L}· -]+$")]


class DecisionItem(BaseModel):
    # 新回复由模型声明题目主题；旧归档缺失时沿用原显示格式。
    topic: Topic | None = None
    id: str = Field(default_factory=lambda: f"item_{uuid4().hex[:10]}")
    title: str
    summary: str | None = None
    recommended_option: str = ""
    options: list[str] = Field(default_factory=list)
    placeholder: str | None = None
    input_type: Literal["text", "date_range"] = "text"
    selection_mode: Literal["single", "multiple"] = "single"
    # 模型标明问题目的，便于在不同问法下复核是否需要用户再次决策。
    budget_purpose: Literal["none", "set_limit", "tradeoff"] = "none"


    @model_validator(mode="after")
    def factual_answer(self):
        """模型生成和老存档回读都经过这里。事实只接受本人提供的值，不替用户预选。"""
        if self.topic:
            if self.topic in {"origin","travelers","child","duration","travel_date","budget"}:
                self.selection_mode = "single"
                self.recommended_option = ""
            if self.topic == "origin":
                self.options = []
                self.placeholder = "请输入出发城市"
            if self.topic == "travel_date":
                self.input_type = "date_range"
            return self
        if asks_trip_duration(self.title):
            # 尚不确定具体日期时可以单问天数，避免同时选择互斥的旅行长度。
            self.selection_mode = "single"
            self.input_type = "text"
            self.placeholder = "例如：玩 4 天，或暂不确定"
        elif any(key in self.title for key in ORIGIN_TITLES):
            self.options = []
            self.recommended_option = ""
            self.placeholder = "请输入出发城市"
            self.selection_mode = "single"
            self.input_type = "text"
        elif any(key in self.title for key in (*PARTY_SIZE_TITLES, "儿童信息", "儿童票档", "年龄", "身高", "几岁", "多大")):
            self.recommended_option = ""
        return self

    @field_validator("selection_mode")
    @classmethod
    def unique_party_size(cls, value, info):
        """读取旧归档也修正人数题；不修改用户消息、原始文件或多选景点。"""
        return "single" if not info.data.get("topic") and info.data.get("title", "").strip() in PARTY_SIZE_TITLES else value


class DecisionCard(BaseModel):
    id: str = Field(default_factory=lambda: f"decision_{uuid4().hex[:10]}")
    stage: AgentStage
    title: str
    summary: str
    recommended_action: str
    options: list[str] = Field(default_factory=list)
    decision_items: list[DecisionItem] = Field(default_factory=list)
    requires_user_input: bool = True

    @model_validator(mode="after")
    def readable_retry(self):
        """仅升级旧版系统重试题，保留题号、决策号、阶段和用户已发出的原话。"""
        if len(self.decision_items) != 1:
            return self
        item = self.decision_items[0]
        if item.title != "重新规划" or item.options != ["按原要求重新规划"]:
            return self
        question = review_question(archived_issues(item.summary or self.summary))
        self.title = item.title = question.title
        self.summary = item.summary = question.summary
        self.options = item.options = list(question.options)
        self.recommended_action = item.recommended_option = question.options[0]
        item.placeholder = question.placeholder
        return self

    @field_validator("decision_items")
    @classmethod
    def omit_redundant_duration(cls, items: list[DecisionItem]) -> list[DecisionItem]:
        """同卡已有往返日历就不再问总天数。旧归档只调整待答题，保留其余题目 ID 和历史回复。"""
        if any(item.input_type == "date_range" for item in items):
            return [item for item in items if not (item.topic == "duration" if item.topic else asks_trip_duration(item.title))]
        return items


class MealRecommendation(BaseModel):
    day: int = Field(ge=1)
    meal_type: Literal["breakfast", "lunch", "dinner", "snack"]
    name: str
    area: str
    why_fit: str
    price_level: Literal["budget", "moderate", "premium"] = "moderate"
    estimated_cny: int | None = Field(default=None, ge=0, description="人民币估价；没有价格时返回 null")
    kid_friendly: bool = False
    notes: str | None = None

    @field_validator("estimated_cny", mode="before")
    @classmethod
    def unknown_estimate(cls, value):
        """部分模型用 -1 表示未知。保留缺价状态，不能把它算作免费餐。"""
        return None if value in (-1, "-1") else value


class XhsNoteExample(BaseModel):
    title: str
    author: str | None = None
    url: str
    cover_url: str | None = None
    note_id: str | None = None
    source: str = "xiaohongshu"
    # 旧快照仅保留标题；新 CLI 资料附上实际读到的正文片段。
    excerpt: str | None = None


class PhotoSpotRecommendation(BaseModel):
    spot_name: str
    best_time: str
    pose_idea: str
    route_hint: str
    xhs_examples: list[XhsNoteExample] = Field(default_factory=list)


class PlanBlock(BaseModel):
    stage: AgentStage
    kind: PlanBlockKind
    title: str
    status: Literal["running", "completed", "degraded", "error"] = "completed"
    summary: str
    payload: dict = Field(default_factory=dict)


class DestinationUpdate(BaseModel):
    """一次已确认的目的地切换。信息不全时只给出地点，不能虚构人数、日期或出发地。"""
    message_id: str
    # 记录上一次切换时已保存的版本数。只读旧版本不计入新目的地的日程。
    snapshot_count: int = Field(ge=0)
    previous: list[str]
    destination: str | None
    request: TripRequest | None


class AgentSnapshot(BaseModel):
    # 单独保存未选中的行情，防止旧客户端把参考价合计进总预算。
    travel_services: TravelReferences | None = None
    _prices = field_validator("hotel_options", "transport_options", "attraction_options")(verified_quotes)
    _readable = field_validator("summary")(forecast_text)
    stage: AgentStage
    summary: str
    itinerary: list[DayPlan] = Field(default_factory=list)
    transport_options: list[QuoteOption] = Field(default_factory=list)
    hotel_options: list[QuoteOption] = Field(default_factory=list)
    attraction_options: list[QuoteOption] = Field(default_factory=list)
    selected_quote_ids: list[str] = Field(default_factory=list)
    bookings: list[MockBooking] = Field(default_factory=list)
    destination_context: DestinationContext | None = None
    domain_knowledge: DomainKnowledge | None = None
    candidate_plans: list[CandidatePlan] = Field(default_factory=list)
    plan_evaluation: PlanEvaluation | None = None
    temporal_context: TemporalContext | None = None
    holiday_context: HolidayContext | None = None
    weather_context: WeatherContext | None = None
    meal_recommendations: list[MealRecommendation] = Field(default_factory=list)
    photo_spots: list[PhotoSpotRecommendation] = Field(default_factory=list)
    blocks: list[PlanBlock] = Field(default_factory=list)


class AgentEvent(BaseModel):
    event: str
    session_id: str
    data: dict

    @field_validator("data")
    @classmethod
    def readable_history(cls, data, info):
        """重放事件可能绕过当前卡片和消息对象，读取旧记录时也要遵守相同的展示规则。"""
        event = info.data.get("event")
        # 重连时旧事件可能覆盖已修正的 pending_decision。只回读题目列表，
        # 不重写事件的其他字段，也不对已经提交的用户消息做删改。
        if event == "agent.decision_required" and isinstance(data.get("decision_items"), list):
            raw_items = data["decision_items"]
            try:
                items = [DecisionItem.model_validate(raw) for raw in raw_items]
                # 旧版重试题需要同步升级卡片摘要和选项，避免 SSE 重连后又显示纠错指令。
                if len(items) == 1 and items[0].title == "重新规划" and data.get("id"):
                    card = DecisionCard.model_validate(data)
                    return {**data, **card.model_dump(mode="json")}
            except ValidationError:
                # 无法识别的历史事件保持原样，不能因单条旧事件导致整个行程无法读取。
                return data
            kept = DecisionCard.omit_redundant_duration(items)
            return {**data, "decision_items": [
                {**raw, "selection_mode": "single", "placeholder": item.placeholder, "input_type": item.input_type}
                if asks_trip_duration(item.title) else raw
                for item, raw in zip(items, raw_items) if item in kept
            ]}
        if event == "agent.message" and data.get("role") == "assistant" and isinstance(data.get("content"), str):
            return {**data, "content": forecast_text(data["content"])}
        if data.get("tool") != "weather_check" and event != "agent.snapshot":
            return data
        result = data.copy()
        for key in ("summary", "output_summary"):
            if isinstance(result.get(key), str):
                result[key] = forecast_text(result[key])
        weather = result.get("weather_context")
        if isinstance(weather, dict) and isinstance(weather.get("summary"), str):
            result["weather_context"] = {**weather, "summary": forecast_text(weather["summary"])}
        return result

    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ImportedStop(BaseModel):
    """用户从笔记追加的活动，单独保存以保留该时段已有安排和主地点。"""
    note_id: str
    url: str
    quote: str
    name: str
    poi_id: str
    lon: float
    lat: float


class PlanningCheckpoint(BaseModel):
    """仅记录去重所需的问题和选项，避免重复保存会话正文或工具输出。"""
    stage: AgentStage
    topics: list[str]
    choices: list[str]
    repair: bool
    # 不能仅凭题名判断重复。阶段前进、补答一项或更改行程条件都可能需要重新选择。
    answered_topics: list[str]
    # 日期调整可能只平移出发日。单独保留日期答案，避免误拦相同天数的改期。
    travel_date: str | None = None
    constraints: tuple[str, str, int, int, int | None] | None


class AgentSession(BaseModel):
    # 换址通知独立于正式版本。失败或暂停仍可查看上一版，不把它当作本次修改结果。
    destination_update: DestinationUpdate | None = None

    @property
    def awaiting_destination_snapshot(self) -> bool:
        return self.destination_update is not None and len(self.snapshots) <= self.destination_update.snapshot_count

    # 新版未通过复核前保留旧版用于回看，但不允许把它当成本轮的新日程。
    requires_revision: bool = False
    # 未迁移的旧行程在下一条消息时从用户原话恢复，不信任旧版自动填入的金额。
    budget_state: BudgetState | None = None

    @property
    def intent(self) -> TurnIntent | None:
        """预算与行程语义共用同一个消息版本，避免部分写回。"""
        return self.budget_state.intent if self.budget_state else None

    # 本次起点只作默认值，不能伪装成用户已确认的回答。
    origin_hint: OriginHint | None = None
    # 旧归档默认没有检查点，首次继续时照常执行。不同会话之间不共享计数。
    planning_checkpoints: list[PlanningCheckpoint] = Field(default_factory=list, max_length=3)
    # 用户命名与目的地分开存储，历史行程继续使用默认路线名。
    display_name: str = ""
    # 自定义物品独立于导出时生成的通用核对项，旧归档默认空列表。
    packing_items: list[str] = Field(default_factory=list)
    # 仅保存自定义物品的打包状态，离线行程单仍给同行人一份空白核对表。
    packed_items: list[str] = Field(default_factory=list)
    undo_move: UndoMove | None = None
    slot_departures: dict[str, str] = Field(default_factory=dict)
    reservations: list[Reservation] = Field(default_factory=list)
    # 未删除过预订的归档仍可按原顺序生成日历编号。首次删除时冻结剩余编号。
    reservation_calendar_numbers: list[int] | None = None
    next_reservation_number: int = Field(default=0, ge=0)
    charging_stops: list[ChargingStop] = Field(default_factory=list)
    imported_stops: dict[str, list[ImportedStop]] = Field(default_factory=dict)
    # 老计划没有分项覆盖或已确认的时段坐标，按空集合读取。
    meal_budget_lines: list[MealBudgetLine] = Field(default_factory=list)
    # 历史归档仅有预算，不从报价推断已经付款。
    actual_expenses: list[ActualExpense] = Field(default_factory=list)
    cost_overrides: dict[str, float] = Field(default_factory=dict)
    slot_places: dict[str, dict[str, float | str]] = Field(default_factory=dict)
    id: str = Field(default_factory=lambda: f"agent_{uuid4().hex[:12]}")
    stage: AgentStage = "requirements_review"
    messages: list[ChatMessage] = Field(default_factory=list)
    pending_decision: DecisionCard | None = None
    answered_decisions: dict[str, str] = Field(default_factory=dict)
    snapshots: list[AgentSnapshot] = Field(default_factory=list)
    result: TripPlanResult | None = None
    trip_request: TripRequest | None = None
    events: list[AgentEvent] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


PlanningTool = Literal["travel_references", "quotes"]


class DestinationOption(BaseModel):
    """供选址阶段比较的公开信息。动态价格和预订信息不属于候选地。"""
    name: str = Field(min_length=1, max_length=24)
    highlight: str = Field(min_length=2, max_length=48)
    reason: str = Field(min_length=5, max_length=200)
    tradeoff: str = Field(min_length=3, max_length=150)


class ModelDecision(BaseModel):
    # 仅供复核原始目的地，不把规划器的错误提议写入正式需求或模型协议。
    _proposed_destination: str | None = PrivateAttr(default=None)
    # 私有字段不进入模型 schema，只有实际工具能提供门店和票价。
    _services: TravelReferences | None = PrivateAttr(default=None)
    destination_options: list[DestinationOption] = Field(default_factory=list, max_length=4)
    # 只供本次提交前交叉检查。不会把内部标记写进日程、导出或用户消息。
    activity_marks: list[ActivityMark] = Field(default_factory=list, max_length=60)
    connections: list[Connection] = Field(default_factory=list, max_length=60)
    # 只由本地证据审核赋值，不进入模型 schema。改写拒绝文案时仍能在归档里准确计数。
    _evidence_refused: bool = PrivateAttr(default=False)
    _readable = field_validator("message", "summary")(forecast_text)
    deal_query: Intent | None = None
    # 只抽取正文中实际推荐的地点，便于下一次自然语言反馈定位对象。
    suggestions: list[Suggestion] = Field(default_factory=list, max_length=12)
    # 模型只能选择只读工具，参数由服务端从当前行程提取，不能指定外部地址或下单。
    requested_tool: PlanningTool | None = None
    stage: AgentStage
    message: str
    summary: str
    extracted_request: TripRequest | None = None
    itinerary: list[DayPlan] = Field(default_factory=list)
    selected_quote_ids: list[str] = Field(default_factory=list)
    destination_context: DestinationContext | None = None
    domain_knowledge: DomainKnowledge | None = None
    candidate_plans: list[CandidatePlan] = Field(default_factory=list)
    plan_evaluation: PlanEvaluation | None = None
    temporal_context: TemporalContext | None = None
    holiday_context: HolidayContext | None = None
    weather_context: WeatherContext | None = None
    meal_recommendations: list[MealRecommendation] = Field(default_factory=list)
    photo_spots: list[PhotoSpotRecommendation] = Field(default_factory=list)
    # 咨询已答完时等待用户明确继续。与“缺少必填信息”分开，旧响应默认沿用原推进策略。
    advice_only: bool = False
    decision_required: bool = True
    decision_title: str = "需要确认"
    recommended_action: str = "确认继续"
    options: list[str] = Field(default_factory=lambda: ["确认继续", "补充建议"])
    decision_items: list[DecisionItem] = Field(default_factory=list)


class CreateSessionRequest(BaseModel):
    research_scope: ResearchScope | None = None
    origin_hint: OriginHint | None = None
    travel_hints: Hint | None = None
    message: str = Field(min_length=1)


class AddMessageRequest(BaseModel):
    research_scope: ResearchScope | None = None
    travel_hints: Hint | None = None
    message: str = Field(default="")
    decision_id: str | None = None
    action: AgentAction | None = None
