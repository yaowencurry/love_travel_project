"""同一行程的部分修改。只延续明确事实，绝不延续工具动作、查询授权或推荐。"""
from __future__ import annotations

from .turn_intent import Facts, TurnIntent


def carry_confirmed(current: TurnIntent, previous: TurnIntent | None) -> None:
    """区分缺字段与明确清空。跨行程、查价和咨询没有隐式补全权限。"""
    if not previous or current.reset or current.mode != "plan" or current.lookup_only:
        return
    old, new = previous.facts, current.facts
    given = new.model_fields_set
    # 不给新的儿童或成人构成套旧总人数，也不把新路线解释为旧目的地。
    fields = {"origin", "destination", "travelers", "days", "start"}
    if given.intersection({"adults", "child_ages"}):
        fields.discard("travelers")
    if new.route or (new.city and new.city != old.city):
        fields.discard("destination")
    if new.route:
        fields.discard("days")
    if new.flexible or current.ask_first in {"travel_date", "check_in"}:
        fields.discard("start")
    # 明确的日期区间已由 Facts 换算为天数，不得用旧天数覆盖。结束日始终由
    # 新的出发日和天数重算，不从旧行程直接复制，以免跨月改期出现旧日期。
    updates = {name: getattr(old, name) for name in fields - given
               if getattr(new, name) is None and getattr(old, name) is not None}
    if not updates:
        return
    if "start" in updates and "start_period" not in given:
        updates["start_period"] = old.start_period
    if "start" in updates and "days" in updates and "end_period" not in given:
        updates["end_period"] = old.end_period
    current.facts = Facts.model_validate({**new.model_dump(exclude_unset=True), **updates})
