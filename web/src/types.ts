export type AgentStage =
  | "requirements_review"
  | "plan_draft"
  | "budget_tradeoff"
  | "final_confirmation"
  | "completed"
  | "error";

export type AgentAction = "advise" | "accept" | "revise" | "confirm";
export type ChatRole = "user" | "assistant" | "system";

export interface ChatMessage {
  checks?: import("./harness/Checks").Check[];
  results?: import("./deals/types").Results | null;
  /** 仅由服务端本轮核对的地图地点生成。与历史可订报价分开，不能直接加入预算。 */
  review_links?: import("./deals/hotelLinks").HotelReviewLink[];
  nearby_hotels?: import("./deals/hotelLinks").HotelPlace[];
  suggestions?: { name: string; task: string; tags: string[]; primary?: boolean }[];
  id: string;
  role: ChatRole;
  content: string;
  created_at: string;
}

export interface DecisionCard {
  id: string;
  stage: AgentStage;
  title: string;
  summary: string;
  recommended_action: string;
  options: string[];
  decision_items: DecisionItem[];
  requires_user_input: boolean;
}

export interface DecisionItem {
  topic?: "origin"|"destination"|"travel_date"|"duration"|"travelers"|"child"|"budget"|"budget_tradeoff"|"meal_budget"|"hotel"|"transport"|"pace"|"other"|null;
  id: string;
  title: string;
  summary?: string | null;
  recommended_option: string;
  options: string[];
  placeholder?: string | null;
  input_type?: "text" | "date_range";
  selection_mode?: "single" | "multiple";
}

export interface QuoteOption {
  id: string;
  kind: "transport" | "hotel" | "attraction";
  name: string;
  provider: string;
  price_cny: number;
  refundable: boolean;
  requires_confirmation: boolean;
  metadata: QuoteMetadata;
}

export interface QuoteMetadata {
  vehicle?: string;
  duration_minutes?: number;
  ticket_type?: string;
  nights?: number;
  breakfast?: boolean;
  price_basis?: string;
  includes?: string;
  adults?: number;
  children?: number;
  risk?: string;
  price_label?: string;
  is_estimate?: boolean;
  source?: string;
  confidence?: string;
  price_note?: string;
}

export interface MockBooking {
  id: string;
  quote_id: string;
  kind: "transport" | "hotel" | "attraction";
  status: "mock_confirmed" | "blocked";
  created_at: string;
  note: string;
}

export interface DayPlan {
  // 逐晚的落脚建议与预订登记不同。旧行程和当日返程均可能没有此字段。
  overnight?: { area: string; reason?: string; hotel_quote_id?: string | null } | null;
  revised_periods?: string[];
  // 旧计划缺少引用字段时仍可预览。
  citations?: { period?: "morning" | "afternoon" | "evening" | null; note_id: string; quote: string; url: string }[];
  day: number;
  title: string;
  morning: string;
  afternoon: string;
  evening: string;
}

export interface DestinationContext {
  poi_name: string;
  city: string;
  origin: string;
  trip_type: string;
  transport_suggestion: string;
  confidence: number | null;
  constraint_completeness: string;
}

export interface DomainKnowledge {
  poi_name: string;
  region: string;
  recommended_duration: string;
  tips: string[];
  risks: string[];
  lodging_suggestions: string[];
  pricing_note: string;
  updated_at: string | null;
}

export interface CandidatePlan {
  id: string;
  title: string;
  strategy: string;
  estimated_total_cny: number;
  tradeoff: string;
  summary: string;
}

export interface PlanEvaluation {
  recommended_plan_id: string;
  budget_status: "within_budget" | "over_budget" | string;
  budget_gap_cny: number;
  total_estimate_cny: number;
  recommendation_reason: string;
  risks: string[];
  scores: PlanScores;
}

export interface DateRange {
  start: string;
  end: string;
  start_period?: "morning" | "afternoon" | string | null;
  end_period?: "morning" | "afternoon" | string | null;
}

export interface TemporalContext {
  current_time: string;
  timezone: string;
  resolved_date_label?: string | null;
  date_range?: DateRange | null;
  explanation: string;
}

export interface HolidayContext {
  is_weekend: boolean;
  is_public_holiday: boolean;
  is_adjusted_workday: boolean;
  holiday_name?: string | null;
  crowding_risk: string;
  price_risk: string;
  notes: string[];
}

export interface WeatherWindow {
  period: string;
  condition: string;
  low: number;
  high: number;
  rain_percent?: number | null;
  wind_kmh?: number | null;
  risks: string[];
}

export interface WeatherDay {
  // 单城市历史记录可能不带城市与时区，按整份预报的来源展示。
  city?: string;
  timezone?: string | null;
  fetched_at?: string | null;
  day: string;
  windows: WeatherWindow[];
  advice: string;
}

export interface WeatherContext {
  // 历史行程只有汇总。只有带来源和分时数据的新记录展示为预报。
  fetched_at?: string | null;
  timezone?: string | null;
  days?: WeatherDay[];
  missing_dates?: string[];
  route?: string[];
  destination: string;
  date_range?: DateRange | null;
  summary: string;
  temperature_low_c?: number | null;
  temperature_high_c?: number | null;
  rain_risk: string;
  comfort_level: string;
  family_advice: string;
  source: string;
}

export interface PlanScores {
  [planId: string]: {
    budget?: number;
    route?: number;
    family_fit?: number;
    intensity?: number;
    risk?: number;
    total?: number;
    reason?: string;
  };
}

/** 由服务端按真实来源组装。单价、人均和同一房间的全程价均不代表已选支出。 */
export interface RouteReference {
  name:string;
  detail:string;
  source:string;
  reason?:string;
  url?:string|null;
}
export interface RouteServices {
  checked:string;
  stays:RouteReference[];
  dining:RouteReference[];
  // 旧存档只有全程同城备选，缺少餐次的记录不推测其适用日期。
  meals?:{day:number;meal:"lunch"|"dinner";context:string;options:RouteReference[]}[];
  tickets:{day:number;place:string;offer?:RouteReference|null}[];
  stay_note:string;
  dining_note:string;
  ticket_note:string;
}
export interface AgentSnapshot {
  travel_services?:RouteServices|null;
  stage: AgentStage;
  summary: string;
  itinerary: DayPlan[];
  transport_options: QuoteOption[];
  hotel_options: QuoteOption[];
  attraction_options: QuoteOption[];
  selected_quote_ids: string[];
  bookings: MockBooking[];
  destination_context?: DestinationContext | null;
  domain_knowledge?: DomainKnowledge | null;
  candidate_plans: CandidatePlan[];
  plan_evaluation?: PlanEvaluation | null;
  temporal_context?: TemporalContext | null;
  holiday_context?: HolidayContext | null;
  weather_context?: WeatherContext | null;
  meal_recommendations: MealRecommendation[];
  photo_spots: PhotoSpotRecommendation[];
  blocks?: PlanBlock[];
}

export type PlanBlockKind = "environment" | "itinerary" | "meals" | "photos" | "lodging" | "budget" | "risks";

export interface PlanBlock {
  stage: AgentStage;
  kind: PlanBlockKind;
  title: string;
  status: "running" | "completed" | "degraded" | "error" | string;
  summary: string;
  payload: PlanBlockPayload;
}

export interface PlanBlockPayload {
  itinerary?: DayPlan[];
  meal_recommendations?: MealRecommendation[];
  photo_spots?: PhotoSpotRecommendation[];
  temporal_context?: TemporalContext | null;
  holiday_context?: HolidayContext | null;
  weather_context?: WeatherContext | null;
  destination_context?: DestinationContext | null;
  hotel_options?: QuoteOption[];
  lodging_suggestions?: string[];
  transport_options?: QuoteOption[];
  attraction_options?: QuoteOption[];
  selected_quote_ids?: string[];
  plan_evaluation?: PlanEvaluation | null;
  risks?: string[];
}

export interface MealRecommendation {
  day: number;
  meal_type: "breakfast" | "lunch" | "dinner" | "snack";
  name: string;
  area: string;
  why_fit: string;
  price_level: "budget" | "moderate" | "premium";
  estimated_cny: number | null;
  kid_friendly: boolean;
  notes?: string | null;
}

export interface XhsNoteExample {
  // 仅对读过正文的笔记展示引文，历史计划可能没有该字段。
  excerpt?: string | null;
  title: string;
  author?: string | null;
  url: string;
  cover_url?: string | null;
  note_id?: string | null;
  source: string;
}

export interface PhotoSpotRecommendation {
  spot_name: string;
  best_time: string;
  pose_idea: string;
  route_hint: string;
  xhs_examples: XhsNoteExample[];
}

export interface TripRequestSnapshot {
  origin: string;
  destination: string;
  days: number;
  travelers: number;
  /** 用户未设整趟上限时为空，不能当作零元或预设预算。 */
  budget_cny: number | null;
  interests: string[];
  confirmed: boolean;
}

export interface MealBudgetLine {
  poi_id: string;
  name: string;
  address: string;
  per_person: number;
  diners: number;
}

/** 换址时可能还没有完整请求。数量只描述分界前已经归档的版本。 */
export interface DestinationUpdate {
  message_id: string;
  snapshot_count: number;
  previous: string[];
  destination: string | null;
  request: TripRequestSnapshot | null;
}

export interface AgentSession {
  destination_update?: DestinationUpdate | null;
  display_name?: string;
  meal_budget_lines?: MealBudgetLine[];
  /** 金额以分存储，未记账的旧归档可缺省。 */
  actual_expenses?: ActualExpense[];
  // 历史方案会在首次调整时补上地图地点。
  packing_items?: string[];
  packed_items?: string[];
  undo_move?: {source:string;target:string} | null;
  slot_departures?: Record<string,string>;
  reservations?: Reservation[];
  charging_stops?: ChargingStop[];
  imported_stops?: Record<string, { name: string; note_id: string; poi_id: string; lat: number; lon: number; url: string; quote: string }[]>;
  slot_places?: Record<string, { name: string; lat: number; lon: number; crs?: "GCJ02" | "WGS84"; poi_id?: string }>;
  // 历史接口可能不附带事件列表，刷新时允许以空列表恢复。
  events?: AgentEvent[];
  id: string;
  stage: AgentStage;
  messages: ChatMessage[];
  pending_decision: DecisionCard | null;
  answered_decisions: { [key: string]: string };
  snapshots: AgentSnapshot[];
  result: unknown | null;
  trip_request: TripRequestSnapshot | null;
  created_at: string;
  updated_at: string;
}

export interface ActualExpense {
  spent_on?: string | null;
  category: "transport" | "parking" | "charging" | "meal" | "hotel" | "attraction" | "other";
  label: string;
  cents: number;
}

export interface RecentPlan {
  /** 老版本摘要或尚未排期的任务没有出行日期。 */
  date_range?: DateRange | null;
  id: string;
  title: string;
  stage: AgentStage | string;
  summary: string;
  updated_at: string;
}

export interface PlanDetail {
  id: string;
  title: string;
  summary: string;
  session: AgentSession;
}

export type AgentEventName =
  | "session.created"
  | "agent.stage"
  | "agent.control"
  | "agent.message"
  | "agent.decision_required"
  | "agent.destination_changed"
  | "agent.snapshot"
  | "agent.block"
  | "agent.plan"
  | "agent.thinking"
  | "agent.reasoning"
  | "agent.progress"
  | "agent.tool"
  | "agent.rationale"
  | "agent.completed"
  | "agent.error";

export type AgentEvent =
  | SessionCreatedEvent
  | StageEvent
  | ControlEvent
  | MessageEvent
  | DecisionRequiredEvent
  | BaseAgentEvent<"agent.destination_changed", DestinationUpdate>
  | SnapshotEvent
  | BlockEvent
  | PlanEvent
  | ThinkingEvent
  | ReasoningEvent
  | ProgressEvent
  | ToolEvent
  | RationaleEvent
  | CompletedEvent
  | ErrorEvent;

interface BaseAgentEvent<Name extends AgentEventName, Data> {
  event: Name;
  session_id: string;
  data: Data;
  created_at: string;
}

export type SessionCreatedEvent = BaseAgentEvent<"session.created", { session_id: string }>;
export type StageEvent = BaseAgentEvent<"agent.stage", { stage: AgentStage; control_id?: string; restored?: boolean }>;
/** 同一阶段内的暂停和恢复都沿用原任务，令牌随每次操作轮换。 */
export type ControlEvent = BaseAgentEvent<"agent.control", {state:"paused" | "running"; token:string}>;
export type MessageEvent = BaseAgentEvent<"agent.message", ChatMessage>;
export type DecisionRequiredEvent = BaseAgentEvent<"agent.decision_required", DecisionCard>;
export type SnapshotEvent = BaseAgentEvent<"agent.snapshot", AgentSnapshot>;
export type BlockEvent = BaseAgentEvent<"agent.block", PlanBlock>;
export type PlanEvent = BaseAgentEvent<"agent.plan", { stage: AgentStage; goal: string; current_plan: string; next_step: string }>;
export type ThinkingEvent = BaseAgentEvent<"agent.thinking", ThinkingEventData>;
/** 每次模型请求单独编号，片段可能为空（表示结束），与结构化规划结果完全分开。 */
export type ReasoningEvent = BaseAgentEvent<"agent.reasoning", {
  stage: AgentStage;
  run_id: string;
  text: string;
  state: "streaming" | "finished" | "truncated";
}>;
export type ProgressEvent = BaseAgentEvent<"agent.progress", { stage: AgentStage; status: string; message: string; retry_id?: string; tick: number }>;
export type ToolEvent = BaseAgentEvent<"agent.tool", ToolEventData>;
export type RationaleEvent = BaseAgentEvent<"agent.rationale", { stage: AgentStage; summary: string; basis: string; selected_quote_ids: string[]; risk: string }>;
/** 只声明界面需要读取的交付字段。兼容没有结构化日程的旧版完成事件。 */
export type CompletedEvent = BaseAgentEvent<"agent.completed", {
  itinerary?: { destination?: string | null } | null;
}>;
export type ErrorEvent = BaseAgentEvent<"agent.error", { stage: AgentStage; message: string }>;

/** 仅接收后端校验过的公开门店信息。旧归档以及未查询点评的会话没有此字段。 */
export interface DiningResult {
  query: {city: string; keyword: string};
  state: "found" | "login_required" | "verification_required" | "unavailable" | "empty" | "unsupported" | "disconnected";
  shops: Array<{
    name: string; url: string; category?: string; region?: string; address?: string;
    rating?: string; averagePrice?: string; reviewCount?: string; openingHours?: string; dishes?: string[];
    /** 未返回表示未知，不能当作已核实或明确不提供。 */
    highChair?: boolean; allergenInfo?: string; veganInfo?: string;
  }>;
}

export interface ToolEventData {
  dianping?: DiningResult;
  tool: string;
  skill?: string;
  status: "completed" | "degraded" | string;
  input_summary: string;
  output_summary: string;
  // 旧会话可能只保存网页摘要；仅带原文地址的资料可供用户打开。
  references?: { title: string; url: string; summary?: string }[];
  notes?: XhsNoteExample[];
  outcome?: "found" | "empty" | "not_authenticated" | "failed" | "partial";
  searched?: boolean;
  cached?: boolean;
  candidate_count?: number;
  read_count?: number;
  photo_spots?: PhotoSpotRecommendation[];
  destination_context?: DestinationContext;
  domain_knowledge?: DomainKnowledge;
  plan_evaluation?: PlanEvaluation;
  temporal_context?: TemporalContext;
  holiday_context?: HolidayContext;
  weather_context?: WeatherContext;
}

export interface ThinkingEventData {
  stage: AgentStage;
  phase: string;
  title: string;
  summary: string;
  evidence: string[];
  status: "running" | "completed" | "degraded" | "error" | string;
  iteration?: number;
}

// 路网查询与归档共用同一组起点、终点和经停分段。
export type MapPoint = {name: string; lon: number; lat: number; crs?: "GCJ02" | "WGS84"; poi_id?: string};
/** 地图没有返回路桥费时保留缺失值，零代表明确免费。 */
type ChargingLeg = {start: MapPoint; end: MapPoint; km: number; minutes: number; tolls_cny?: number | null};
export type ChargingStop = {direct: ChargingLeg; arrival: ChargingLeg; onward: ChargingLeg};

export type Reservation = {kind:"train"|"hotel"|"admission"|"flight"; name:string; day:number; date:string; deadline:string; place:MapPoint; buffer_minutes:number; cancel_by?:string|null};
