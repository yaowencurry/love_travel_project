"""需求理解的纠错协议。日志与反馈只用受控字段，绝不转发模型原文或用户输入。"""
from __future__ import annotations

import logging
from .run_metrics import count
import re
from typing import Literal

from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)


class TurnIssue(BaseModel):
    """校验失败的位置、稳定原因码和给模型的修正要求。"""
    field: str
    code: str
    hint: str


class Correction(BaseModel):
    attempt: int
    issues: list[TurnIssue]


def validation_issues(error: ValidationError, model: type[BaseModel]) -> list[TurnIssue]:
    """只保留协议内的字段名。错误消息、非法 JSON、动态键和异常上下文都可能含隐私。"""
    schema = model.model_json_schema()
    fields = {name for obj in [schema, *schema.get("$defs", {}).values()]
              for name in obj.get("properties", {})}
    issues = []
    for item in error.errors(include_input=False, include_context=False, include_url=False)[:6]:
        field = ".".join(part for part in item["loc"] if part in fields) or "root"
        code = item["type"]
        hint = "按给定结构修正字段类型和取值，未知的可选项直接省略。"
        if code == "json_invalid":
            hint = "只返回一个完整 JSON 对象，不要附加代码围栏或解释。"
        elif field.startswith("intent.access"):
            hint = "完整填写五个布尔权限，保留用户对资料渠道的限制。"
        elif field in {"intent.facts.origin", "intent.facts.destination", "intent.facts.city", "intent.facts.route"}:
            # 不把原始错误值放入提示。多地点咨询最容易在修正标点后再次给出错误的路线长度。
            hint = "只填单个纯地名，不拼接时间、符号或多个地点。逐日路线每天一个城市。同日跨城咨询省略 route，地点时间放入 preferences。"
        elif field == "intent.facts":
            hint = "核对起止日期和天数，逐日路线长度应等于天数，单城或同日多地咨询省略 route。"
        elif field == "intent":
            hint = "补全 mode、facts、access，天气起止日必须成对且范围为 1 至 30 天。"
        issues.append(TurnIssue(field=field, code=code, hint=hint))
    return issues


def log_attempt(session_id: str, message_id: str, attempt: int,
                outcome: Literal["retry", "failed", "recovered", "timeout"],
                issues: list[TurnIssue]) -> None:
    """通过会话和消息 ID 关联两次尝试。外部导入的非标准标识不进入日志。"""
    sid = session_id if re.fullmatch(r"agent_[0-9a-f]{12}", session_id) else "unknown"
    mid = message_id if re.fullmatch(r"msg_[0-9a-f]{10}", message_id) else "unknown"
    reasons = ",".join(f"{issue.field}:{issue.code}" for issue in issues) or "-"
    count("intent." + outcome)
    for issue in issues:
        count("issue." + issue.field + "." + issue.code)
    logger.log(logging.INFO if outcome == "recovered" else logging.WARNING,
               "turn_reading session=%s message=%s attempt=%d outcome=%s issues=%s",
               sid, mid, attempt, outcome, reasons)
