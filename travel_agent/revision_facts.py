"""同一行程的部分修改。只延续明确事实，绝不延续工具动作、查询授权或推荐。"""
from __future__ import annotations

from .turn_intent import Facts, TurnIntent
from .activity_semantics import round_trip_mode, transport_mode


def carry_confirmed(current: TurnIntent, previous: TurnIntent | None) -> None:
    """区分缺字段与明确清空。跨行程、查价和咨询没有隐式补全权限。"""
    if not previous or current.reset or current.mode != "plan" or current.lookup_only:
        return
    old, new = previous.facts, current.facts
    # 只换目的地时，旧的逐日城市数组不能使原定天数丢失。真正多城行程仍按本轮完整路线处理。
    if old.destination and new.destination and new.destination != old.destination and set(new.route) == {old.destination}:
        new.route = []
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


def carry_route(current: TurnIntent, previous: TurnIntent | None) -> None:
    """合并已核对的地点限制。先验证本轮原话，再继承旧条件，绝不把旧工具动作或授权复制到本轮。"""
    if not previous or current.reset or current.mode != "plan" or current.lookup_only:
        return
    old, new = previous.facts, current.facts
    if old.destination != new.destination or old.route != new.route and new.route:
        return
    # 模型未回填偏好和明确给出空列表的含义不同。已有偏好在局部改期或改人数后仍有效。
    if "preferences" not in new.model_fields_set and not current.release_places:
        new.preferences = old.preferences.copy()
    released = set(current.release_places)
    required = {visit.place for visit in current.required_visits}
    excluded = {visit.place for visit in current.excluded_visits}
    removed = set(current.removed_places)
    # 换天数时不把已经消失的日序挪到其他日期。全程禁去与无指定日的必去仍然有效。
    def retained(day: int | None) -> bool:
        return day is None or (new.days is not None and day <= new.days)

    # 新的往返交通取代旧的全程交通方式，不能同时要求自驾和高铁。局部接驳不视作全程替换。
    replacements = {mode for v in current.required_visits if not v.day and not v.period
                    and (mode := round_trip_mode(v.place))}
    replace_transport = len(replacements) == 1
    if replace_transport:
        mode = next(iter(replacements))
        # 上轮交通可能只出现在偏好里，也可能与本轮写法不同（“自驾来回”与“乘高铁往返”）。
        # 清理被覆盖的整段方式及同一方式的旧说法，避免要求模型同时满足两个互斥的往返安排。
        # 保留含地名、限定接驳路段的偏好和本轮明示的其他条件。
        new.preferences = [p for p in new.preferences
                           if p not in old.preferences or transport_mode(p) in {None, mode}]
    current.required_visits.extend(v for v in previous.required_visits
        if v.place not in released | required | removed and retained(v.day)
        # 只替换无时段的必选交通，不把旧名称放入全局解除集，以免误删同名的局部禁令。
        and not (replace_transport and not v.day and not v.period and transport_mode(v.place))
        and not any(e.place == v.place and e.day == v.day and (not e.period or e.period == v.period)
                    for e in current.excluded_visits))
    current.excluded_visits.extend(v for v in previous.excluded_visits
        if v.place not in released | excluded | removed and retained(v.day)
        and not any(r.place == v.place and r.day == v.day and (not v.period or v.period == r.period)
                    for r in current.required_visits))
    current.removed_places.extend(name for name in previous.removed_places
                                  if name not in released | required | excluded | removed)
    if (not current.deadline and not current.release_deadline and previous.deadline
            and retained(previous.deadline.day) and old.days == new.days):
        current.deadline = previous.deadline
    # 保存前必须继续符合持久化模型的长度约束，不能截断条件后悄悄发布。
    if any(len(items) > 12 for items in (current.required_visits, current.excluded_visits, current.removed_places)):
        raise ValueError("需要核对的地点过多，请先合并或解除部分地点要求。")
