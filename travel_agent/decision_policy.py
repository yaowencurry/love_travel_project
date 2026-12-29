from __future__ import annotations

import re

from travel_agent.agent_models import ORIGIN_TITLES, AgentSession, DecisionCard, DecisionItem, ModelDecision, PARTY_SIZE_TITLES
from travel_agent.models import TripRequest
from travel_agent.trip_duration import asks_trip_duration
from travel_agent.date_preferences import defers_dates, flexible_window


# 出发地点和出发时间是两个独立问题。“出发”本身不能作为日期证据。
DECISION_KEYWORDS: dict[str, tuple[str, ...]] = {
    "origin": ORIGIN_TITLES,
    "travel_date": ("出行时间", "出行日期", "出发时间", "日期偏好", "日期", "周末", "工作日", "哪天", "时间"),
    "route_preference": ("目的地路线", "路线偏好", "路线", "景点组合", "景点", "玩法组合", "游玩组合", "目的地", "打卡点"),
    "child_info": ("儿童信息", "儿童票档", "儿童身高", "孩子年龄", "孩子身高", "儿童", "孩子", "年龄", "身高", "小学生", "初中生"),
    "transport": ("交通方式", "交通", "高铁", "自驾", "火车", "开车", "打车", "包车", "公共交通"),
    "hotel": ("住宿偏好", "住宿档位", "酒店位置", "酒店等级", "酒店", "住宿", "民宿", "景区", "舒适", "近乐园"),
    "budget_tradeoff": ("预算取舍", "预算缺口", "超预算", "提高预算", "改一日游", "低价住宿", "只保留门票"),
    "budget": ("预算偏好", "预算范围", "预算金额", "预算", "价格", "费用", "省钱"),
    "pace": ("旅行节奏", "游玩强度", "节奏", "轻松", "紧凑", "慢", "赶", "尽量省钱"),
    "meal_budget": ("餐饮预算", "餐饮", "吃饭", "三餐", "早餐", "午餐", "晚餐", "人均"),
}


DECISION_ITEM_SPECS = [
    (
        "出行时间",
        ("日期", "出发时间", "周末", "工作日"),
        "选好出发和返回的日期，再分别选上午或下午。",
        "请补充具体出行时间",
        "例如，周六上午出发，周日下午回来",
    ),
    (
        "儿童信息",
        ("儿童", "孩子", "年龄", "身高", "小学生", "初中生"),
        "知道年龄和身高后，我可以帮你核对儿童票和游玩限制。",
        "请补充儿童年龄/身高",
        "例如：孩子 6 岁，身高 110 厘米",
    ),
    (
        "交通方式",
        ("交通", "高铁", "自驾", "火车", "开车"),
        "我会按路上花的时间安排第一天和最后一天的活动。",
        "高铁优先",
        "例如：自驾，停车方便优先",
    ),
    (
        "住宿偏好",
        ("住宿", "酒店", "民宿", "景区", "舒适"),
        "住得近可以少赶路，住得远一些可能更便宜。",
        "舒适酒店优先",
        "例如：好点的住宿，靠近景区",
    ),
    (
        "预算偏好",
        ("预算", "价格", "费用", "省钱"),
        "请注明是每人的预算，还是所有人的总预算。",
        "控制在当前预算内",
        "例如，所有人合计 5000 元",
    ),
    (
        "旅行节奏",
        ("节奏", "轻松", "紧凑", "慢", "赶"),
        "想多休息，可以少排几个景点。",
        "轻松优先",
        "例如：节奏放松，少排队",
    ),
]


class DecisionPolicy:
    @staticmethod
    def final_confirmation_card(decision: ModelDecision) -> DecisionCard:
        """最终确认的动作由服务端固定，模型只提供摘要。"""
        options = ["确认生成最终方案", "继续修改"]
        return DecisionCard(
            stage="final_confirmation", title=decision.decision_title or "请确认最终方案",
            summary=decision.summary, recommended_action=options[0], options=options,
            decision_items=[DecisionItem(
                title="最终确认", summary="确认后会生成行程和模拟订单，不会实际预订或扣款。",
                recommended_option=options[0], options=options,
                placeholder="例如，第二天上午想晚一点出发",
            )],
        )

    DECISION_KEYS = {
        "出行日期": "travel_date",
        "出行时间": "travel_date",
        "日期": "travel_date",
        "目的地路线": "route_preference",
        "路线偏好": "route_preference",
        "景点组合": "route_preference",
        "儿童信息": "child_info",
        "儿童票档": "child_info",
        "交通方式": "transport",
        "住宿偏好": "hotel",
        "预算偏好": "budget",
        "预算取舍": "budget_tradeoff",
        "旅行节奏": "pace",
        "游玩强度": "pace",
        "餐饮预算": "meal_budget",
    }

    KEY_ALIASES = {
        "travel_date": {"出行时间", "出行日期", "日期", "出发时间", "日期偏好"},
        "route_preference": {"目的地路线", "路线偏好", "景点组合", "玩法组合", "游玩组合"},
        "child_info": {"儿童信息", "儿童票档", "儿童身高", "孩子年龄", "孩子身高"},
        "transport": {"交通方式"},
        "hotel": {"住宿偏好", "住宿档位", "酒店位置", "酒店等级"},
        "budget": {"预算偏好"},
        "budget_tradeoff": {"预算取舍"},
        "pace": {"旅行节奏", "游玩强度"},
        "meal_budget": {"餐饮预算"},
    }

    @staticmethod
    def looks_like_final_confirmation(message: str) -> bool:
        """最终确认与修改要求共用输入框，先判断用户是否还要求修改。"""
        # 只接受完整肯定答复。否定、问句和夹带新要求的文本交回模型重新规划。
        normalized = message.strip().rstrip("。！! ")
        # 页面统一提交整张卡片。仅拆出唯一的最终确认项，附带其他要求时仍需重新规划。
        if len(normalized.splitlines()) == 2 and normalized.splitlines()[0] == "确认当前卡片全部问题：":
            answers = DecisionPolicy.parse_decision_message(normalized)
            if len(answers) == 1 and answers[0][0] == "最终确认":
                normalized = answers[0][1]
        return bool(re.fullmatch(
            r"(?:本轮只确认「最终确认」[：:]\s*)?(?:确认(?:生成最终方案|最终方案|继续)?|生成最终方案|"
            r"完成|可以|采纳(?:推荐)?|同意|就按这个方案)", normalized))

    def record_user_decision(self, session: AgentSession, message: str) -> None:
        # 旧归档可能把“出发城市”写进日期。只在消息可证明误写时修正，并恢复此前明确的日期。
        if "travel_date" in session.answered_decisions:
            previous_date = None
            for prior in session.messages:
                if prior.role != "user":
                    continue
                for title, value in self.parse_decision_message(prior.content):
                    key = self.decision_key(title)
                    if key == "travel_date":
                        previous_date = value
                    if key == "origin" and session.answered_decisions.get("travel_date") == value:
                        session.answered_decisions.pop("travel_date")
                        session.answered_decisions.setdefault("origin", value)
                        if previous_date:
                            session.answered_decisions["travel_date"] = previous_date
        for title, value in self.parse_decision_message(message):
            key = self.decision_key(title)
            if key:
                session.answered_decisions[key] = value

    @staticmethod
    def parse_single_decision_message(message: str) -> tuple[str, str] | None:
        match = re.search(r"本轮只确认「(.+?)」：(.+?)。?$", message.strip())
        if not match:
            return None
        return match.group(1).strip(), match.group(2).strip()

    @staticmethod
    def parse_decision_message(message: str) -> list[tuple[str, str]]:
        single = DecisionPolicy.parse_single_decision_message(message)
        if single is not None:
            return [single]
        if not message.strip().startswith("确认当前卡片全部问题："):
            return []
        decisions: list[tuple[str, str]] = []
        for line in message.splitlines()[1:]:
            match = re.match(r"\s*-\s*(.+?)：(.+?)\s*$", line)
            if match:
                decisions.append((match.group(1).strip(), match.group(2).strip()))
        return decisions

    @staticmethod
    def topic(title: str) -> str:
        """有明确业务含义的同义题名共用一个主题。未知问题只做空白、标点归一化。"""
        return DecisionPolicy._decision_key_from_title(title) or re.sub(r"[\s？?：:]+", "", title)

    def decision_key(self, title: str) -> str | None:
        if asks_trip_duration(title):
            return "trip_duration"
        return self.DECISION_KEYS.get(title) or self._decision_key_from_text(title)

    def decision_card(self, decision: ModelDecision, session: AgentSession) -> DecisionCard | None:
        decision_items = self.decision_items_from_decision(decision, session)
        if not decision_items:
            return None
        # 多题经语义策略过滤成单题时，兼容旧客户端的卡片字段也只能来自保留下来的问题。
        # 否则界面可能仍引导用户选择已隐藏的选项，甚至误把推荐偏好提交为事实。
        if session.intent and len(decision_items) == 1 and len(decision.decision_items) > 1:
            item = decision_items[0]
            return DecisionCard(stage=decision.stage, title=item.title, summary=item.summary or "",
                                recommended_action=item.recommended_option, options=item.options,
                                decision_items=decision_items)
        return DecisionCard(
            stage=decision.stage,
            title=decision.decision_title,
            summary=decision.summary,
            recommended_action=decision.recommended_action,
            options=decision.options,
            decision_items=decision_items,
        )

    def decision_items_from_decision(
        self,
        decision: ModelDecision,
        session: AgentSession | None = None,
    ) -> list[DecisionItem]:
        if session and session.intent:
            from .semantic_context import questions
            return questions(session, decision)
        items = self._mark_multiple_choice_items(self._deduplicate_decision_items(list(decision.decision_items) if decision.decision_items else []))
        # 用户明确希望先咨询时，仅保留模型实际提出的问题，不能把建议里出现的
        # “预算、餐饮、酒店”等词再扩成一组必答题。正式规划与最终确认仍执行原策略。
        # 已解析的行程日期和本轮将展示的日历都能确定总天数。天气预报范围
        # 不是行程日期，日期待定时也仍允许用户只选旅行长度。
        has_dates = bool(decision.temporal_context and decision.temporal_context.date_range)
        # 原始金额已在语义理解阶段确认，卡片不得再拿旧上限要求用户重填。
        if session and session.budget_state:
            items = self._budget_questions(items, decision, session)
        if has_dates:
            items = [item for item in items if item.input_type != "date_range" and not asks_trip_duration(item.title)]
        if decision.stage == "requirements_review" and defers_dates(session):
            advisory = self._filter_answered_decision_items(items, session)
            return [
                flexible_window() if item.input_type == "date_range" or self._decision_key_from_title(item.title) == "travel_date"
                else item for item in advisory
            ] or [flexible_window()]
        needs_concrete_time = self._needs_concrete_travel_time(decision, session)
        if needs_concrete_time:
            items = [self._date_range_item(item) if self._decision_key_for_item(item) == "travel_date" else item for item in items]
        if needs_concrete_time and not self._has_decision_key(items, "travel_date"):
            items.insert(
                0,
                DecisionItem(
                    title="出行时间",
                    summary="选好出发和返回的日期，再分别选上午或下午。",
                    recommended_option="请选择出行时间",
                    options=[],
                    placeholder="例如，周六上午出发，周日下午回来",
                    input_type="date_range",
                ),
            )
        candidates = [decision.recommended_action, *decision.options]
        for title, keywords, summary, fallback_recommendation, placeholder in DECISION_ITEM_SPECS:
            matched = [text for text in candidates if any(keyword in text for keyword in keywords)]
            if not matched:
                continue
            spec_key = self._decision_key_from_text(title)
            if spec_key and any(self._decision_key_from_text(item.title) == spec_key for item in items):
                continue
            # 旧回复有时把整条提问放在候选里。不能让用户点选“请补充身高”作为自己的答案。
            if spec_key in {"child_info", "travel_date"}:
                recommended, options = "", []
            else:
                recommended = matched[0] or fallback_recommendation
                options = matched if len(matched) > 1 else [recommended, fallback_recommendation, "暂不确定"]
            items.append(
                DecisionItem(
                    title=title,
                    summary=summary,
                    recommended_option=recommended,
                    options=options,
                    placeholder=placeholder,
                    input_type="date_range" if self._decision_key_from_text(title) == "travel_date" else "text",
                )
            )
        if self._needs_budget_tradeoff_item(decision, items):
            budget = self._decision_budget_label(decision)
            items.append(
                DecisionItem(
                    title="预算取舍",
                    summary=f"已核实的费用合计 {decision.plan_evaluation.total_estimate_cny} 元，超过了 {budget} 元的预算。",
                    recommended_option="",
                    options=["换便宜些的住宿", "减少收费景点", "提高预算"],
                    placeholder="可补充你的预算底线或必须保留的体验",
                )
            )
        # 旧适配器只保留主动返回的问题。餐饮资料不足并不代表缺少用户决策。
        # 只跳过已经明确给出的同一字段。预算上限与超支时如何取舍是两件事。
        user_text = " ".join(msg.content for msg in session.messages if msg.role == "user") if session else ""
        known_titles = set()
        if decision.temporal_context and decision.temporal_context.date_range:
            known_titles.update(("出行日期", "日期", "出行时间"))
        # 有本轮模型结论时，旧消息出现过数字也不能把已撤销的上限恢复成“已答”。
        known_limit = (session.budget_state.limit if session and session.budget_state else
                       re.search(r"(?:总?预算|经费)\s*(?:约|为|是|不超过)?\s*[¥￥]?\s*\d+", user_text))
        if known_limit:
            known_titles.update(("预算金额", "总预算", "预算上限"))
        if re.search(r"\d+\s*(?:名成人|人同行|人出行|人自驾|人旅行)|[两二三四五六七八九]人", user_text):
            known_titles.update(("出行人数", "同行人数", "人数"))
        if re.search(r"预算含餐|含餐|餐饮计入总预算|餐饮不计入预算", user_text):
            known_titles.add("餐饮预算")
        items = [item for item in items if item.title.strip() not in known_titles]
        items = self._filter_answered_decision_items(self._mark_multiple_choice_items(self._deduplicate_decision_items(items)), session)
        if session and session.budget_state:
            # 旧格式的模型也可能通过推荐操作补入问题，因此合并后再做一次检查。
            items = self._budget_questions(items, decision, session)
        return DecisionCard.omit_redundant_duration(items)

    @staticmethod
    def _budget_questions(items: list[DecisionItem], decision: ModelDecision, session: AgentSession) -> list[DecisionItem]:
        """只校验模型输出的题型与报价依据。旧输出用原有题名分类，不用于理解用户输入。"""
        allowed = []
        evaluation = decision.plan_evaluation
        limit = session.budget_state and session.budget_state.limit
        for item in items:
            topic = DecisionPolicy._decision_key_from_title(item.title)
            if item.budget_purpose == "tradeoff" or topic == "budget_tradeoff":
                if not (limit and evaluation and evaluation.budget_status == "over_budget"):
                    continue
            elif item.budget_purpose == "set_limit" or topic == "budget":
                if limit:
                    continue
            elif topic == "meal_budget" and not limit:
                continue
            allowed.append(item)
        return allowed

    def normalize_decision_request(self, session: AgentSession, decision: ModelDecision) -> TripRequest:
        request = decision.extracted_request
        if request is None:
            raise RuntimeError("缺少模型结构化需求。")
        # 模型漏填默认起点时补齐，不能覆盖用户通过对话修改的具体城市。
        if session.origin_hint and request.origin.strip() in {"待确认", "待定", "未知", "未指定", "未提供", "不详"}:
            request = request.model_copy(update={"origin": session.answered_decisions.get("origin") or session.origin_hint})
        if session.intent:
            return request
        context = decision.destination_context
        if not context:
            return request
        poi_name = context.poi_name
        if poi_name != "安吉 Hello Kitty 乐园":
            return request
        previous = session.trip_request
        if previous and previous.destination == poi_name and request.destination != poi_name:
            return previous.model_copy(update={"confirmed": request.confirmed})
        interests = list(dict.fromkeys([*request.interests, "主题乐园"]))
        return request.model_copy(
            update={
                "origin": context.origin or request.origin,
                "destination": poi_name,
                "interests": interests,
            }
        )

    def attach_payload_context(self, decision: ModelDecision, payload: dict) -> None:
        from travel_agent.domain import CandidatePlan, DestinationContext, DomainKnowledge, PlanEvaluation

        if decision.destination_context is None and payload.get("destination_context"):
            decision.destination_context = DestinationContext.model_validate(payload["destination_context"])
        if decision.domain_knowledge is None and payload.get("domain_knowledge"):
            decision.domain_knowledge = DomainKnowledge.model_validate(payload["domain_knowledge"])
        # 结构化价格、评分和差额只能由本轮工具计算。模型可以给出定性建议，不能生成报价。
        decision.candidate_plans = [CandidatePlan.model_validate(item) for item in payload.get("candidate_plans", [])]
        evaluation = payload.get("plan_evaluation")
        decision.plan_evaluation = PlanEvaluation.model_validate(evaluation) if evaluation else None
        # 快照可以由恢复流程独立构造，沿用实时回复的同一商户来源限制。
        from .recommendation_policy import Sources, bind_recommendations
        bind_recommendations(decision, Sources.from_context(payload))
        # 需求确认阶段模型可能仍沿用上一轮的默认天数。只有服务端已解析出
        # 起止日期时才同步天数，不把整周天气或未确认的推荐天数当作用户选择。
        if decision.extracted_request and (payload.get("temporal_context") or {}).get("date_range"):
            from travel_agent.travel_context import DateRange

            dates = DateRange.model_validate(payload["temporal_context"]["date_range"])
            days = (dates.end - dates.start).days + 1
            if 1 <= days <= 30:
                decision.extracted_request = decision.extracted_request.model_copy(update={"days": days})
        if (payload.get("turn_intent") or decision.temporal_context is None) and payload.get("temporal_context"):
            from travel_agent.travel_context import TemporalContext

            decision.temporal_context = TemporalContext.model_validate(payload["temporal_context"])
        if decision.holiday_context is None and payload.get("holiday_context"):
            from travel_agent.travel_context import HolidayContext

            decision.holiday_context = HolidayContext.model_validate(payload["holiday_context"])
        # 真实预报、未查询状态和缺失日期都由后端决定，模型不得回填虚构的天气。
        if payload.get("weather_context"):
            from travel_agent.travel_context import WeatherContext

            decision.weather_context = WeatherContext.model_validate(payload["weather_context"])
        # 外部地址只采用本轮实际读取的笔记；逐字引文必须能在同一篇正文中找到。
        notes_by_id = {note["note_id"]: note for note in payload.get("note_sources", [])
                       if note.get("note_id") and note.get("excerpt")}
        for day in decision.itinerary:
            day.citations = [citation.model_copy(update={"url": note["url"]})
                             for citation in day.citations
                             if (note := notes_by_id.get(citation.note_id))
                             and citation.quote.strip() and citation.quote in note["excerpt"]]
        # 包含旧适配器：模型只能引用实际返回的笔记，不能在缺少来源字段时自行补写。
        from travel_agent.agent_models import PhotoSpotRecommendation, XhsNoteExample
        spots = [PhotoSpotRecommendation.model_validate(raw) for raw in payload.get("photo_spots", [])]
        verified = {note.url: note for spot in spots for note in spot.xhs_examples}
        verified.update({note.url: note for raw in payload.get("note_sources", [])
                         if (note := XhsNoteExample.model_validate(raw)).excerpt})
        for spot in decision.photo_spots:
            spot.xhs_examples = [verified[item.url] for item in spot.xhs_examples if item.url in verified]
        if not decision.photo_spots:
            decision.photo_spots = spots
        if not payload.get("turn_intent") and payload.get("destination_context") and payload.get("resolved_request"):
            context = payload["destination_context"]
            poi_name = context.get("poi_name") if isinstance(context, dict) else getattr(context, "poi_name", None)
            if poi_name == "安吉 Hello Kitty 乐园":
                decision.extracted_request = TripRequest.model_validate(payload["resolved_request"])

    @staticmethod
    def _needs_budget_tradeoff_item(decision: ModelDecision, items: list[DecisionItem]) -> bool:
        if DecisionPolicy._has_explicit_decision_key(items, "budget_tradeoff"):
            return False
        if decision.plan_evaluation and decision.plan_evaluation.budget_status == "over_budget":
            return True
        # 目的地、人数、价格档位均无法单独证明超支。
        return False

    @staticmethod
    def _needs_concrete_travel_time(decision: ModelDecision, session: AgentSession | None) -> bool:
        if session and session.answered_decisions.get("travel_date"):
            return False
        if decision.temporal_context and decision.temporal_context.date_range is not None:
            return False
        return decision.stage == "requirements_review"

    @staticmethod
    def _date_range_item(item: DecisionItem) -> DecisionItem:
        return item.model_copy(
            update={
                "title": "出行时间",
                "selection_mode": "single",
                "summary": "选好出发和返回的日期，再分别选上午或下午。",
                "recommended_option": "请选择出行时间",
                "options": [],
                "placeholder": "例如，周六上午出发，周日下午回来",
                "input_type": "date_range",
            }
        )

    @staticmethod
    def _decision_budget_label(decision: ModelDecision) -> int:
        if decision.extracted_request and decision.extracted_request.budget_cny:
            return decision.extracted_request.budget_cny
        if decision.plan_evaluation:
            total = decision.plan_evaluation.total_estimate_cny
            gap = decision.plan_evaluation.budget_gap_cny
            if total > gap:
                return total - gap
        return 0

    @staticmethod
    def _filter_answered_decision_items(items: list[DecisionItem], session: AgentSession | None) -> list[DecisionItem]:
        if session is None:
            return items
        answered_keys = set(session.answered_decisions)
        if session.origin_hint:
            # 只剔除直接询问城市的题目。交通、预算的说明也可能写到“出发地”。
            items = [item for item in items if DecisionPolicy._decision_key_from_title(item.title) != "origin"]
        for message in session.messages:
            if message.role != "user":
                continue
            parsed = re.search(r"本轮只确认「(.+?)」：", message.content)
            if parsed:
                key = DecisionPolicy._decision_key_from_text(parsed.group(1).strip())
                if key:
                    answered_keys.add(key)
            for title, _value in DecisionPolicy.parse_decision_message(message.content):
                key = DecisionPolicy._decision_key_from_text(title)
                if key:
                    answered_keys.add(key)
        if "travel_date" in answered_keys:
            answered_keys.add("trip_duration")
        if not answered_keys:
            return items
        return [item for item in items if DecisionPolicy._decision_key_for_item(item) not in answered_keys]

    @staticmethod
    def _deduplicate_decision_items(items: list[DecisionItem]) -> list[DecisionItem]:
        seen_keys: set[str] = set()
        deduplicated: list[DecisionItem] = []
        for item in items:
            key = DecisionPolicy._decision_key_for_item(item)
            if key and key in seen_keys:
                continue
            if key:
                seen_keys.add(key)
            deduplicated.append(item)
        return deduplicated

    @staticmethod
    def _has_decision_key(items: list[DecisionItem], key: str | None) -> bool:
        if key is None:
            return False
        return any(DecisionPolicy._decision_key_for_item(item) == key for item in items)

    @staticmethod
    def _has_explicit_decision_key(items: list[DecisionItem], key: str | None) -> bool:
        if key is None:
            return False
        return any(DecisionPolicy._decision_key_from_text(f"{item.title} {item.summary or ''}") == key for item in items)

    @staticmethod
    def _decision_key_for_item(item: DecisionItem) -> str | None:
        if item.input_type == "date_range":
            return "travel_date"
        return (
            DecisionPolicy._decision_key_from_title(item.title)
            or DecisionPolicy._decision_key_from_text(" ".join([item.summary or "", item.recommended_option]))
            or DecisionPolicy._decision_key_from_text(" ".join(item.options))
        )

    @staticmethod
    def _decision_key_from_title(title: str) -> str | None:
        # 优先按明确题名分类，避免依据说明中的景点误判路线，导致同时丢失真正的路线题。
        if asks_trip_duration(title):
            return "trip_duration"
        if title.strip() in PARTY_SIZE_TITLES:
            return "party_size"
        title_keywords = {
            "origin": ORIGIN_TITLES,
            "travel_date": ("出行时间", "出行日期", "出发时间", "日期偏好", "日期"),
            "route_preference": ("目的地路线", "路线偏好", "景点组合", "玩法组合", "游玩组合"),
            "child_info": ("儿童信息", "儿童票档", "儿童身高", "孩子年龄", "孩子身高"),
            "transport": ("交通方式",),
            "hotel": ("住宿偏好", "住宿档位", "酒店位置", "酒店等级"),
            "budget_tradeoff": ("预算取舍", "预算缺口", "超预算"),
            "budget": ("预算偏好", "预算范围", "预算金额", "总预算", "预算上限"),
            "pace": ("旅行节奏", "游玩强度"),
            "meal_budget": ("餐饮预算",),
        }
        return DecisionPolicy._decision_key_from_keywords(title, title_keywords)

    @staticmethod
    def _decision_key_from_text(text: str) -> str | None:
        return DecisionPolicy._decision_key_from_keywords(text, DECISION_KEYWORDS)

    @staticmethod
    def _decision_key_from_keywords(text: str, keyword_map: dict[str, tuple[str, ...]]) -> str | None:
        normalized = text.strip()
        if not normalized:
            return None
        for key, keywords in keyword_map.items():
            if any(keyword in normalized for keyword in keywords):
                return key
        return None

    @staticmethod
    def _mark_multiple_choice_items(items: list[DecisionItem]) -> list[DecisionItem]:
        return [
            item.model_copy(update={"selection_mode": "multiple"})
            if DecisionPolicy._decision_key_for_item(item) == "route_preference" and item.input_type == "text"
            else item
            for item in items
        ]
