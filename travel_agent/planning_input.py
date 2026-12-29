"""缩减请求中的重复信息。保留原始归档、工具权限、用户约束和完整的服务端校验。"""
from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
import json
import re
from typing import Any

from .agent_models import ModelDecision
from .revision import revision_targets

from .turn_intent import INSTRUCTIONS, PRICE_INSTRUCTIONS

# 这里仅选择解释协议的详略，不决定工具调用。续问和有商品语义的输入保留完整说明。
_PRICE_TOPIC = re.compile(r"报价|票|价格|价钱|多少钱|查价|比价|房|酒店|住宿|民宿|预[订定]|机酒|航班|车次|含税|平台|trip|携程", re.I)
_CHANNELS = ("web", "weather", "notes", "prices", "dining")


def _offline(intent: dict) -> bool:
    """只在五项权限都明确关闭时精简。缺字段、只读咨询或单项查询均走完整协议。"""
    access = intent.get("access") or {}
    return intent.get("mode") == "plan" and not intent.get("lookup_only") and all(
        access.get(key) is False for key in _CHANNELS)


def intent_instructions(context: str) -> str:
    """复杂任务或不明上下文使用完整协议。即使简版也要靠当轮原话确认查价。"""
    try:
        data = json.loads(context)
    except json.JSONDecodeError:
        return INSTRUCTIONS + PRICE_INSTRUCTIONS
    users = data.get("users") if isinstance(data, dict) else None
    if (not isinstance(users, list) or len(users) != 1 or not isinstance(users[0], dict)
            or not isinstance(users[0].get("text"), str) or data.get("correction") or data.get("questions")
            or _PRICE_TOPIC.search(users[0]["text"])):
        return INSTRUCTIONS + PRICE_INSTRUCTIONS
    # 仅精简明确继续离线的修改。仍让模型读取原始上下文并判断用户是否改口或重新授权。
    if data.get("previous_intent") or data.get("last_assistant"):
        prior = data.get("previous_intent")
        text = users[0]["text"]
        if (not isinstance(prior, dict) or not _offline({"mode": "plan", **prior})
                or not re.search("离线|不联网|别联网|不查网", text)
                or re.search("查一下|帮查|查查|搜索|上次的|历史|重新查|再查|预估|费用|便宜|贵", text)):
            return INSTRUCTIONS + PRICE_INSTRUCTIONS
    return INSTRUCTIONS + (
        "只有本轮确实要求查询价格且获准时才填 intent.pricing，写 action=search、kinds、"
        "evidence 逐字原文，尊重指定来源。否则不填。"
    )


def planning_input(payload: dict) -> dict:
    """仅在正式规划中去除同一行程的冗余展示块。保持原快照给服务端复核、恢复与增量更新。"""
    intent = payload.get("turn_intent") or {}
    if not intent:
        return payload
    out = payload.copy()
    if previous := payload.get("latest_snapshot"):
        out["latest_snapshot"] = {k: v for k, v in previous.items()
                                  if k not in {"blocks", "weather_context", "holiday_context", "travel_services"} and v is not None}
        if payload.get("requires_revision") and _offline(intent) and payload.get("resolved_request"):
            # 只把旧活动交给模型对照。旧摘要和日历会重复已废止的日期、交通或天数。
            # 对话原文、当前日期、费用、访问权限及新要求仍完整保留。纠错时另有上一稿供修正。
            out["latest_snapshot"] = {"itinerary": previous.get("itinerary", [])}
            if targets := revision_targets(intent):
                out["revision_targets"] = targets
            out["interaction_policy"] = payload.get("interaction_policy", "") + (
                "旧日程只作对照，以本轮事实为准。逐项落实 revision_targets，按当前天数写齐早中晚。"
                "summary 一句话，正文简述变化、关键取舍和费用口径，不重复日程。")
    if payload.get("messages"):
        # 只传递对话角色与实际消息。门店和价格必须从当前工具结果读取。
        out["messages"] = [{"role": m["role"], "content": m["content"]} for m in payload["messages"]]
    out["turn_intent"] = {k: v for k, v in intent.items() if v is not None and v != []}
    return out


def route_policy(intent: dict) -> str:
    """对有行程的任务给出可执行要求，不向纯咨询或查店任务引入行程结构。"""
    if intent.get("mode") != "plan":
        return ""
    rules = (
        "正文只说这次的选择、变化和直接影响。不要罗列未请求的平台、商户、笔记或重复的离线声明。"
        "对必须赶到的节点，从截止时间倒推结束活动、转场和进站余量，说明来不及时先删哪项。"
        "景点须考虑开放及最晚入场；时间无证据就写待核实及备选，不捏造班次、路况或开放时刻。"
        "有明确时刻的接驳按 connections 写 day、finish、deadline（均对应活动正文 HH:MM）、"
        "kind、transfer_minutes（未知填 null）、buffer_minutes；跨午夜用 next_day。无固定时刻省略。"
    )
    if intent.get("sightseeing"):
        rules += (
            "这是游玩行程。每个出游日给出可导航的具体景点全名和玩法，安排建议时段及转场顺序；"
            "交通、休息和用户要求留白的日子不硬塞景点。优先落实选中的代表景点。"
            "若安排短走也需写清具体在哪走，给出下雨或预约失败时可实行的替代活动。"
            "缺攻略可按稳定的地理知识建议景点，注明待核实事项，不得自称已核实。"
            "全程至少一个实际游览地点，每个游玩日用 activity_marks 标注一个主要地点，"
            "含 day、period、place 景点全名、kind=visit、quote 该时段含地名的逐字原句。"
        )
    if intent.get("deadline"):
        rules += "必须在对应日落实用户 deadline，出发与到达不可混淆。"
    if intent.get("required_visits") or intent.get("excluded_visits") or intent.get("removed_places"):
        rules += ("同时为提及受约束的景点写 activity_marks，含 day、period、place 原名、quote 对应活动逐字短句，"
                  "kind 用 visit 游览、transit 路过、cancelled 取消、alternative 备选。交通方式不作为景点标注。")
    return rules


def concise_reply(message: str, payload: dict) -> str:
    """只移除独立的空示例提示。用户询问过笔记、摄影，或需要解释资料缺失时，原话完整保留。"""
    intent = payload.get("turn_intent") or {}
    if (intent.get("mode") != "plan" or intent.get("note_index") or intent.get("note_topic")
            or payload.get("note_sources") or payload.get("photo_spots")):
        return message
    if any(re.search(r"小红书|笔记|示例|拍照|摄影|机位|打卡照", m.get("content", ""))
           for m in payload.get("messages", []) if m.get("role") == "user"):
        return message
    if re.search(r"小红书|笔记|示例|拍照|摄影|机位|打卡照", payload.get("user_message") or ""):
        return message
    cleaned = re.sub(r"(^|(?<=[。！？\n]))[ \t]*(?:本次|目前)?(?:暂未|未能|没有)获取到小红书示例(?:[。！]|$)", "", message)
    return cleaned.strip() or message


def planning_schema(payload: dict | None = None) -> dict[str, Any]:
    """根据已确认的权限裁剪外发结构。缓存键不含任何会话数据，每次返回独立副本。"""
    intent = (payload or {}).get("turn_intent") or {}
    if (payload or {}).get("destination_discovery"):
        # 选址协议只暴露比较所需字段，从源头消除同时提交候选和成品日程的歧义。
        schema = ModelDecision.model_json_schema()
        keys = ("stage", "message", "summary", "destination_options")
        schema["properties"] = {k: schema["properties"][k] for k in keys}
        schema["required"] = list(keys)
        schema["$defs"] = {k: v for k,v in schema["$defs"].items() if k in {"AgentStage", "DestinationOption"}}
        return schema
    offline = _offline(intent)
    activities = not intent or bool(intent.get("sightseeing")) or any(intent.get(key) for key in ("required_visits", "excluded_visits", "removed_places"))
    # 没有笔记、摄影或价格证据的离线改排，不要求模型重复输出空引用和无来源的住宿卡。
    # 携带工具结果或导入证据时保留原协议，开关单独参与缓存键，避免不同会话相互影响。
    plain = offline and bool((payload or {}).get("requires_revision")) and not any(
        payload.get(key) for key in ("photo_spots", "note_sources", "trip_prices", "quotes", "previous_prices"))
    return deepcopy(_schema(offline, activities, plain))


@lru_cache(maxsize=8)
def _schema(offline: bool, activities: bool, plain: bool) -> dict[str, Any]:
    """仅请求模型负责的输出。服务端自己计算的天气、预算和候选不需模型再生成或自证。"""
    schema = ModelDecision.model_json_schema()
    for key in ("destination_options", "domain_knowledge", "candidate_plans", "plan_evaluation", "weather_context",
                "holiday_context", "temporal_context", "destination_context"):
        schema["properties"].pop(key, None)
    # 离线规划不会执行查价或推荐商家。工具关闭时也不能让模型提出查询并消耗纠错轮次。
    if offline:
        for key in ("meal_recommendations", "deal_query", "selected_quote_ids", "requested_tool"):
            schema["properties"].pop(key, None)
    if not activities:
        schema["properties"].pop("activity_marks", None)
    if plain:
        schema["properties"].pop("photo_spots", None)
        day = schema["$defs"]["DayPlan"]["properties"]
        for key in ("overnight", "citations"):
            day.pop(key, None)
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
