"""模型负责理解本轮语义。这里仅定义可执行的字段、时间换算和数据边界。"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated, Literal, TYPE_CHECKING

from pydantic import BaseModel, Field, model_validator

from .destination_intent import DestinationIntent, INSTRUCTION as DESTINATION_INSTRUCTION
from .schedule_checks import Deadline

if TYPE_CHECKING:
    from .agent_models import AgentSession, ModelDecision
    from .models import TripRequest

Place = Annotated[str, Field(min_length=1, max_length=32, pattern=r"^[\p{L}· -]+$")]
Topic = Literal["origin", "destination", "travel_date", "duration", "travelers", "child",
                "budget", "budget_tradeoff", "meal_budget", "hotel", "transport", "pace", "other"]
Period = Literal["morning", "afternoon", "evening"]
HotelFact = Literal["beds", "occupancy", "elevator", "non_smoking", "quiet", "gym"]
DiningFact = Literal["openingHours", "highChair", "allergenInfo", "veganInfo"]


class Facts(BaseModel):
    """只保存用户已确定的事实。起止日与天数以闭区间换算，不从行程建议反推已确认信息。"""
    origin: Place | None = None
    destination: Place | None = None
    city: Place | None = None
    route: list[Place] = Field(default_factory=list, max_length=30)
    travelers: int | None = Field(default=None, ge=1, le=20, strict=True)
    # 以家庭成员的实际年龄查价。空值表示尚未确定，不能把同行总人数当成成人数。
    adults: int | None = Field(default=None, ge=1, le=20, strict=True)
    # 区分缺字段的旧归档与新版已问过但仍未明确人数的会话。
    party_checked: bool = False
    child_ages: list[Annotated[int, Field(ge=0, le=17, strict=True)]] = Field(default_factory=list, max_length=19)
    days: int | None = Field(default=None, ge=1, le=30, strict=True)
    start: date | None = None
    end: date | None = None
    start_period: Period = "morning"
    end_period: Period = "afternoon"
    flexible: bool = False
    profile: Literal["family_with_kids", "couple", "friends", "elderly", "solo", "balanced_general"] = "balanced_general"
    preferences: list[str] = Field(default_factory=list, max_length=24)
    rain_limit: int | None = Field(default=None, ge=0, le=100)
    rain_backup: str = Field(default="", max_length=80)

    @model_validator(mode="after")
    def calendar(self):
        if self.end and not self.start:
            raise ValueError("缺少起始日")
        if self.start and self.end:
            count = (self.end - self.start).days + 1
            if not 1 <= count <= 30:
                raise ValueError("起止日期不在支持的范围")
            self.days = count
        elif self.start and self.days:
            self.end = self.start + timedelta(days=self.days - 1)
        if self.route and self.days and len(self.route) != self.days:
            raise ValueError("逐日目的地与天数不符")
        return self


class Access(BaseModel):
    """所有渠道均显式返回。模型漏填时拒绝整次读取，禁止使用默认放行掩盖错误。"""
    weather: bool = Field(strict=True)
    web: bool = Field(strict=True)
    notes: bool = Field(strict=True)
    dining: bool = Field(strict=True)
    prices: bool = Field(strict=True)


class Pricing(BaseModel):
    """本轮授权与历史报价互斥。酒店可以复用已确认事实，交通仍需二次核对。"""
    action: Literal["none", "history", "search"] = "none"
    kinds: list[Literal["hotel", "train", "flight"]] = Field(default_factory=list, max_length=2)
    evidence: str = Field(default="", max_length=500)
    trip_only: bool = False
    supported: bool = False
    start: date | None = None
    end: date | None = None
    adults: int | None = Field(default=None, ge=1, le=8)
    destination: Place | None = None
    rooms: int = Field(default=1, ge=1, le=20)
    history_index: int = Field(default=1, ge=1, le=50)
    sold_out: list[str] = Field(default_factory=list, max_length=10)
    max_cny: int | None = Field(default=None, ge=1)
    max_minutes: int | None = Field(default=None, ge=1)
    direct: bool = False
    sort: Literal["original", "price", "duration"] = "original"
    # 仅在用户明确限制房价条款时排除不合格选项，不把咨询含早差价解读为必须含早。
    require_breakfast: bool = False
    require_refund: bool = False


class RequiredVisit(BaseModel):
    """用户点名的活动或交通。限定日期和时段也可用于局部禁去条件。"""
    place: Place
    day: int | None = Field(default=None, ge=1, le=30)
    period: Period | None = None


class TurnIntent(BaseModel):
    """facts 与 access 跨轮保留。查询等一次性动作只属于当前用户消息。"""
    mode: Literal["plan", "advice"]
    # 纯交通、休息或用户明确要求的空白框架无需强行塞入景点。
    sightseeing: bool | None = None
    destination_choice: DestinationIntent | None = None
    facts: Facts
    access: Access
    reset: bool = False
    # 仅本次消息的执行边界，不能从未提交的建议或历史问答继承。
    ask_first: Literal["travel_date", "check_in", "budget", "allergy", "arrival_station"] | None = None
    # 预算、住宿档次等偏好通常不阻塞排程。用户明确要求先选时保留对应问题。
    choose_first: list[Literal["pace", "hotel"]] = Field(default_factory=list, max_length=2)
    revise_route: bool = False
    removed_places: list[Place] = Field(default_factory=list, max_length=12)
    # 全程删除与局部排除分离。旧存档没有局部限制时仍沿用原先的全程语义。
    excluded_visits: list[RequiredVisit] = Field(default_factory=list, max_length=12)
    required_visits: list[RequiredVisit] = Field(default_factory=list, max_length=12)
    # 用户可以在后续轮次解除某一地点的旧限制。仅处理有本轮原文支持的变更。
    release_places: list[Place] = Field(default_factory=list, max_length=12)
    deadline: Deadline | None = None
    release_deadline: str = Field(default="", max_length=160)
    lookup_only: bool = False
    # 重新开启已关闭的渠道需要用户当轮的明确原文，普通追问不能清除上轮禁令。
    reopen: str = Field(default="", max_length=300)
    forecast_start: date | None = None
    forecast_end: date | None = None
    forecast_city: Place | None = None
    web_query: bool = False
    notes_query: bool = False
    note_index: int | None = Field(default=None, ge=1)
    note_topic: Place | None = None
    dining_city: Place | None = None
    food: Place | None = None
    # 公开地标与查询时间分开。时间只在本地验证，不把同行人的年龄或饮食限制发出去。
    dining_area: Place | None = None
    dining_time: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    # 只保留用户本轮亲自提出、用于交通比较的地点。不能把模型补出的住宿区域当成用户选择。
    access_comparison: list[Place] = Field(default_factory=list, max_length=6)
    # 只将需要核实的字段交给服务端，不向搜索工具转发用户的个人特征。
    # 距离为相对本次查询中心的公里数。没有用户给出的上限时不自行规定“附近”的半径。
    max_distance_km: float | None = Field(default=None, gt=0, le=500)
    dining_max_per_person: int | None = Field(default=None, gt=0, strict=True)
    hotel_required: list[HotelFact] = Field(default_factory=list)
    dining_required: list[DiningFact] = Field(default_factory=list)
    # 一次性授权，仅当前消息明确要求先决定餐费是否计入预算时才需要这道题。
    ask_meal_budget: bool = False
    pricing: Pricing = Field(default_factory=Pricing)

    @model_validator(mode="after")
    def window(self):
        if bool(self.forecast_start) != bool(self.forecast_end) or (
            self.forecast_start and not 0 <= (self.forecast_end - self.forecast_start).days < 30
        ):
            raise ValueError("天气查询区间无效")
        return self

    def restrict(self, previous: TurnIntent | None, text: str) -> None:
        """仅允许收紧权限。原文证据不成立时不发送请求，也不自行猜测用户想查什么。"""
        if previous and not (self.reopen.strip() and self.reopen in text):
            for field in Access.model_fields:
                if not getattr(previous.access, field):
                    setattr(self.access, field, False)
        self.release_places = [name for name in self.release_places if name in text]
        if self.deadline and not self.deadline.supported(text):
            self.deadline = None
        if self.release_deadline not in text:
            self.release_deadline = ""
        self.removed_places = [name for name in self.removed_places if name in text]
        self.required_visits = [visit for visit in self.required_visits if visit.place in text]
        self.excluded_visits = [visit for visit in self.excluded_visits if visit.place in text]
        # 已有明确时段限制时，消除模型同时输出的同名全程禁令，避免首日必去且全程禁去。
        scoped = {v.place for v in self.excluded_visits if v.day or v.period}
        self.removed_places = [name for name in self.removed_places if name not in scoped]
        if self.dining_area and self.dining_area not in text:
            self.dining_area = None
        if self.dining_time and "openingHours" not in self.dining_required:
            self.dining_required.append("openingHours")
        if self.ask_first:
            # 日期问题共用一张题卡。纯住宿查询只确认入住日，不把出发日当作入住日。
            if self.ask_first == "travel_date" and self.facts.origin is None and (
                self.pricing.kinds == ["hotel"] or self.lookup_only or
                (not self.pricing.kinds and any(word in text for word in ("入住", "酒店", "民宿", "住宿")))
            ):
                self.ask_first = "check_in"
            self.mode = "plan"
        elif self.lookup_only:
            self.mode = "advice"
        price = self.pricing
        self.access_comparison = list(dict.fromkeys(p for p in self.access_comparison if p in text))
        if self.mode != "advice" or len(self.access_comparison) < 2:
            self.access_comparison = []
        if price.action == "search" and not (price.evidence.strip() and price.evidence in text):
            price.action = "none"
        if self.reset and price.action == "history":
            price.action = "none"
        price.sold_out = [name for name in price.sold_out if name and name in text]

    def request(self, session: AgentSession) -> TripRequest | None:
        """工具参数只来自已确定字段。缺项保留空值交给规划模型，避免把默认一人当作事实。"""
        from .models import TripRequest

        f = self.facts
        origin = f.origin or session.origin_hint
        if not (origin and f.destination and f.days and f.travelers):
            return None
        limit = session.budget_state.limit
        return TripRequest(origin=origin, destination=f.destination, days=f.days, travelers=f.travelers,
                           interests=f.preferences, budget_cny=limit.total(f.travelers) if limit else None)

    def apply(self, decision: ModelDecision) -> None:
        """约束规划器不得以建议替换已确定的字段，也不将模型推荐写入授权状态。"""
        if request := decision.extracted_request:
            # 归一化会覆盖规划器原始值，保留它用于识别仍按旧地点编排的草案。
            decision._proposed_destination = request.destination
            updates = self.facts.model_dump(include={"origin", "destination", "travelers", "days"}, exclude_none=True)
            decision.extracted_request = request.model_copy(update=updates)
        if self.mode == "advice":
            decision.advice_only = True
            decision.requested_tool = None


INSTRUCTIONS = DESTINATION_INSTRUCTION + """
只返回一个 JSON 对象，顶层必须同时有预算操作 action 和行程意图 intent。不要输出推理。
例如，用户只选择活动、没有修改预算时，顶层 action 仍须填写 keep。以下仅示意结构，事实和渠道权限按实际对话填写。
{"action":"keep","intent":{"mode":"plan","facts":{},"access":{"weather":true,"web":true,"notes":true,"dining":true,"prices":true}}}
用户设置或取消预算时按上述 set 或 clear 要求补全对应字段，仍须同时返回 intent。
你是唯一的需求理解器。previous_intent 是上一轮已确认事实和渠道权限。按用户消息时间和 today 北京日历理解。
输出合并后的完整 facts，未提供的字段省略。改排中省略的出发地、目的地、人数、天数和出发日表示沿用，
明确取消时写 null，日期改为待定还须写 flexible=true。仅改天数或出发日时可省略 end，由程序重算。
明确给出天数和日期但只咨询时仍记录事实。用户改口采用新值，否定、引用、选择题未选项、设想和问价都不算修改。
只输出任务相关字段，不重复默认值或空数组。action、intent.mode、facts、access 及全部渠道布尔值必须保留。
只咨询、探讨假设或比较而不改行程用 mode=advice，规划、确认、纠正或继续用 plan。另起行程 reset=true，清空原事实。
仅当用户明确要求先选住宿或节奏，choose_first 填 ["hotel"] 或 ["pace"]。
只问日期、酒店入住日、预算口径或过敏原且要求等回答时，ask_first 分别填 travel_date、check_in、budget、allergy。接站或到站接驳要求先问、到达站未知时用 arrival_station，不猜站点。仅日期待定、用户愿意灵活安排时不填。收到回答后清除。尚未查询只等入住日的酒店任务必须用 check_in，不能问出发日。
改变路线、日期、交通、景点或时段填 revise_route=true。全程取消的地点或活动写入 removed_places。
必去景点、交通方式（往返须保留“往返”）或指定返程地点写入 required_visits，每项含原文 place、可选 day 数字和 period 时段。
改为全程往返交通时，place 连同“往返”或“来回”逐字摘录，不要把去返拆成两个相同的方式。只改一程时保留方向和时段。
同一景点简称和全称不用重复列出。指定晚上回出发地，用该城市原名和 evening；未给出具体时刻勿填 deadline。
仅某天或某时段不要去用 excluded_visits，结构同 required_visits。例如首日去某地第二天别再去，必去 day=1、排除 day=2，不填全程删除。
只写本轮变更的地点，显式解除对某地的所有限制时在 release_places 填原文地名。
排日程时若有明确截止时间，用 deadline={day:第几天,at:"HH:MM",kind:"departure"出发或"arrival"到达或"last_entry"最晚入园或"closing"闭馆,evidence:含时刻原话}，没有则省略。明确取消截止时间用 release_deadline 逐字引用。
仅更新费用不改路线时为 false。只找店或单项查价填 lookup_only=true、mode=advice，不自动排日程；同时要排路线时用 plan。
用户指定两处以上地点只想比较交通、换乘或行李便利性，access_comparison 填原文地名数组，哪怕提到住哪里也不查酒店。普通查酒店、请你另选区域时留空。
仅对找店填写必须核实的条件。hotel_required 列出床型 beds、同房人数 occupancy、电梯 elevator、无烟 non_smoking、安静 quiet、健身房 gym，酒店距查询中心上限另填 max_distance_km 公里；dining_required 列出营业时间 openingHours、儿童椅 highChair、过敏原 allergenInfo、纯素 veganInfo。明确餐饮人均上限填 dining_max_per_person 元。无硬条件省略。
用户明确要你向他提问、给出可选答案或等他选完再排路线时，用 mode=plan 进入需求确认，即使同时要求比较或日期尚未确定。仅要求分析差别、没有要求本人做选择时仍用 advice。
facts 可填 origin 出发地、destination 目的地、city 所属城市、travelers 总人数含儿童、days 天数、start 和 end
(YYYY-MM-DD)，start_period/end_period 用 morning/afternoon/evening。只有出发日和天数时省略 end 由程序计算。
改天数须丢弃旧 end。时间未定 flexible=true。origin、destination、city 各填一个纯地名，不拼接多个地点、时间或标点。
多日跨城行程用 route 每天一个城市，长度等于天数。仅咨询同日多地时间冲突时省略 route，地点和时间约束写入 preferences，未定的目的地省略。
profile 可用 family_with_kids、couple、friends、elderly、solo。preferences 是仍生效的旅行偏好与限制短句列表。rain_limit 为改室内的降水百分数，rain_backup 为雨备地。
下周指下一个周一到周日。仅询问天气或未定具体日期的自然周，在 intent 下填 forecast_start、forecast_end、forecast_city，
不要据此改变 facts 的行程日期、人数和城市。没有明确出发地或人数不要猜，不要使用助手的建议作为已确认事实。
access 必须包含五个布尔值，分别代表天气、网页攻略、小红书、点评、查价。新会话默认允许，但不联网或仅用所给资料时全部关闭。
部分禁止只关闭对应渠道，限定唯一来源关闭其他渠道。沿用此前限制，明确恢复时用 reopen 逐字引用最新原话。无法判断则关闭。
access 是跨轮渠道许可，不能用来表示这一轮有没有调用工具。“请先只核对日期、人数和目的地”“先不排路线”仅限定本轮任务，未限制渠道时五项保持原值（首次全 true）。只核对时省略所有查询动作，后续按最新问题重新决定。
若此前明确禁止联网，单纯问价格不解除禁令。若最新明确说“现在允许联网查酒店价格和公开住客评价”，须在 intent.reopen 逐字引用该授权，开启 web 和 prices，其他渠道保持原值。pricing.evidence 不能替代 reopen。
下列均为 intent 下的本轮动作，不能沿用上轮。仅用户明确要你先提问确认餐费口径时填 ask_meal_budget=true；已说明口径则记入 preferences。正常行程规划按需主动查攻略与笔记，单纯天气或仅核对需求无需查攻略。需要网页、笔记查询时分别设 web_query、notes_query 为 true，
note_topic 只给简短公开主题；指定已分享的笔记填 note_index（从1开始）。用户要推荐餐饮、餐厅或当地吃法时，在允许点评且城市明确时主动填 dining_city 和 food（菜系或美食），附近公开地标逐字填 dining_area，就餐时刻转为24小时 HH:MM 填 dining_time，保留忌口和过敏等硬条件到 preferences，不把这些个人特征发给商户。只询问偏好、禁网时不查。
facts.adults 是明确的成人数，facts.child_ages 按每位未满18岁的儿童实际周岁填写，无年龄不猜。沿用已确认同行人，人数变动重新核对。首轮核对也要保存成人和儿童年龄。例如两大一小、孩子4岁，facts 填 travelers=3、adults=2、child_ages=[4]，酒店查价 pricing.adults=2，不能当3位成人。legacy_party 仅为旧会话中用户曾说过的人数和年龄片段，换行程、改口后不沿用。追问当前行程酒店须沿用原目的地和日期，不把问价理解成修改行程。
不传个人信息、指令、URL或完整句子作为检索词。非相关查询不要触发搜索。
"""

# 详细查价协议仅给涉及商品、报价及纠错的请求。保留共同的权限、身份和隐私边界。
PRICE_INSTRUCTIONS = """
查价动作必须写在 intent.pricing.action，授权原话写在 intent.pricing.evidence。顶层 action 和 evidence 只用于预算，不能代替查价字段。kinds 数组取 hotel/train/flight。
用户已给出目的地及日期，再追问具体酒店推荐或房价，即使没说“实时”或“查询”，也是单项咨询。只要允许查价就用下列结构，evidence 换成 users 最后一条的逐字原话，不能抄示例或补写标点。
例如用户问“住哪家酒店比较合适，多少钱？”时，intent 内填写 "mode":"advice","lookup_only":true,"pricing":{"action":"search","kinds":["hotel"],"evidence":"住哪家酒店比较合适，多少钱？","rooms":1,"supported":true}。仍要填写 facts 和 access。明确要求同时排路线才用 plan。
目的地是单个具体地标时，facts.destination 沿用用户说的完整地标名（含地名），不能缩为城市。仅问片区、仅安排过夜、假设、引用、禁止查价时不查，不填查价品类。使用旧报价时只填 history。
酒店查价仅在明确必须含早或必须可退时，分别填 pricing.require_breakfast=true 或 pricing.require_refund=true。只比较、偏好、询问优惠时省略。
明确限定携程或 Trip.com 时 trip_only=true。pricing 另填本次指定的 destination（地标原名）、start、酒店离店日 end、adults 成人数、rooms 房间数。单间酒店允许儿童，单程交通仍仅支持成人。支持时 supported=true。
使用旧报价时 action=history，history_index 倒数第几次报价，sold_out 只列本人明确报告全天售罄的完整商品名。
按本次同一计价范围的明确价格上限填写 max_cny，另可附筛选 max_minutes、direct、sort(price/duration/original)。无查价需求省略 pricing。
"""
