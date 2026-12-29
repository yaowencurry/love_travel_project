import type { AgentSession, DayPlan } from "../types";

/** 仅检索当前确认的日程，避免被调整前的笔记引文命中。 */
export function activityMatch(day: DayPlan, session: AgentSession, query: string) {
  const keyword = query.trim().toLowerCase();
  if (!keyword) return { matched: true, names: [] };
  const matches = (text: string) => text.toLowerCase().includes(keyword);
  const names = new Set<string>();
  let matched = matches(day.title);
  for (const period of ["morning", "afternoon", "evening"] as const) {
    const key = `${day.day}/${period}`;
    if (matches(day[period])) matched = true;
    // 地图入口默认不显示完整地址，搜索命中后补充地点名，方便用户核对。
    const point = session.slot_places?.[key];
    if (point && matches(point.name)) names.add(point.name);
    for (const stop of session.imported_stops?.[key] ?? []) {
      if (matches(stop.name)) names.add(stop.name);
    }
  }
  return { matched: matched || names.size > 0, names: [...names] };
}
