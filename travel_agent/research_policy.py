"""统一约束联网查询。只查大众点评时不触发网页攻略或笔记检索。"""

from __future__ import annotations

import re

from .research import GuideTarget
from travel_agent.agent_models import AgentSession, AgentStage


# 只识别用户对检索的直接要求。遇到明确禁止时优先关闭查询，直到用户明确要求重新联网。
_BLOCK = re.compile(
    r"(?:无需|不需要|不要|别|不想|不用|禁止|不允许|不可以|不)(?:再|去|帮我|进行)?"
    r"(?:联网|上网|(?:查询|搜索|查|搜|检索)(?:网络|网上|网页|联网)?攻略|网络搜索)|仅用离线资料|只用(?:我贴的|粘贴的|我的)资料|仅参考原文"
)
# “不查小红书”只约束笔记。与“不要联网”分开，避免同时抑制用户明确要求的网页攻略。
_BLOCK_NOTES = re.compile(
    r"(?:无需|不需要|不要|别|不想|不用|禁止|不允许|不可以|不)(?:再|去|帮我|进行)?"
    r"(?:查|搜|查询|搜索|检索|使用|用)小红书"
)
_ALLOW = re.compile(r"(?:现在可以|改为|改成|允许|请|重新开启)(?:联网|上网)(?:查|搜|检索)?")
_ONLY_DIANPING = re.compile(r"(?:只|仅)(?:查|看|用|搜|参考|查询|搜索)大众点评")
_HINTS = (
    "已重新登录",
    "重新检查登录",
    "刷新攻略",
    "刷新笔记",
    "重查笔记",
    "目的地",
    "改成",
    "兴趣",
    "主题",
    "天",
    "景点",
    "确认",
    "继续",
    "推荐",
    "重新",
    "再来",
    "小红书",
    "打卡",
    "拍照",
)


def allows_research(session: AgentSession, current: str) -> bool:
    """保留上次明确要求。普通回答、助手建议与工具结果都不能重新打开查询。"""
    allowed = True
    messages = [m.content for m in session.messages if m.role == "user"]
    if not messages or messages[-1] != current:
        messages.append(current)
    for message in messages:
        for clause in re.split(r"[，。！？；,;\n]", message):
            if _BLOCK.search(clause):
                allowed = False
            elif _ALLOW.search(clause):
                allowed = True
    return allowed


def notes_allowed(history: list[str]) -> bool:
    "只允许网络攻略时，同时屏蔽历史笔记，直到用户明确恢复。"
    allowed = True
    for message in history:
        for clause in re.split(r"[，。！？；,;\n]", message):
            if _ONLY_DIANPING.search(clause) or _BLOCK_NOTES.search(clause) or re.search(r"只查网页|仅查网页|跳过小红书|禁用小红书", clause):
                allowed = False
            elif re.search(r"允许查小红书|恢复小红书|只查小红书|仅查小红书|只读分享链接", clause):
                allowed = True
    return allowed


def web_allowed(history: list[str]) -> bool:
    "明确限定小红书时，预取与模型主动调用都关闭其他网页检索。"
    allowed = True
    for message in history:
        if _ONLY_DIANPING.search(message) or re.search(r"只查小红书|只读分享链接|仅查小红书", message):
            allowed = False
        elif re.search(r"恢复网页|允许查网页|只查网页|仅查网页", message):
            allowed = True
    return allowed


def needs_travel_research(stage: AgentStage, user_message: str, next_stage: AgentStage | None = None) -> bool:
    """允许查询时，按阶段和新需求决定是否预取。"""
    return stage == "plan_draft" or next_stage == "plan_draft" or any(word in user_message for word in _HINTS)


def initial_guide_target(history: list[str], route: list[str]) -> GuideTarget | None:
    """首轮可能直接交付。只有用户明确要求网页攻略、且行程已有可识别的逐日城市才前置查询。"""
    from .weather_route import KNOWN

    if not history or not route or not web_allowed(history):
        return None
    if not re.search(r"(?:查询|搜索|查|搜|检索)(?:网络|网上|网页|联网)?攻略|只查网页|仅查网页", history[-1]):
        return None
    if not all(city and KNOWN.fullmatch(city) for city in route):
        return None
    return GuideTarget(destination="、".join(dict.fromkeys(route)), days=len(route))
