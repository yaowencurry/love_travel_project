"""在模型请求前生成可验证的事实和待核实提示。当前输入不完整时不阻断其他维度。"""

from .core import PlanBasis, Signal, normalize
from .registry import areas


def build_basis(messages: list[str]) -> PlanBasis:
    context = normalize(messages)
    result = PlanBasis()
    for area in areas:
        for rule in area.rules:
            try:
                detail = rule.fn(context)
            except (ValueError, OverflowError):
                # 非法日期、金额或时刻只影响当前条目；部分输入不应导致整轮会话丢失。
                continue
            if detail:
                result.signals.append(
                    Signal(title=rule.title, section=area.label, kind=rule.kind, detail=detail[:950])
                )
    return result
