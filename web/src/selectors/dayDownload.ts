import type { AgentSession, DayPlan } from "../types";

/** 分享和比对都只使用已保存的活动正文、地点名称和离开时间，忽略历史引文。 */
export function activityLines(session: AgentSession, day: DayPlan, period: "morning" | "afternoon" | "evening") {
  const key = `${day.day}/${period}`;
  const place = session.slot_places?.[key];
  const departure = session.slot_departures?.[key];
  const lines = [day[period]];
  if (place) lines.push(`活动地点 · ${place.name}`);
  for (const stop of session.imported_stops?.[key] ?? []) lines.push(`追加地点 · ${stop.name}`);
  if (departure) lines.push(`离开活动时间 · ${departure}`);
  return lines;
}

/** 给当天同行人使用，只取当前日程和已确认地点，避免把预订、笔记和其他天的安排一起转发。 */
export function dayText(session: AgentSession, day: DayPlan, date?: string, periods?:ReadonlySet<string>) {
  const heading = `第 ${day.day} 天`;
  const lines = [[date, heading, day.title].filter(Boolean).join(" · ")];
  const labels = { morning: "上午", afternoon: "下午", evening: "晚上" };
  for (const period of ["morning", "afternoon", "evening"] as const) {
    // 在取活动和关联信息之前筛选，避免未选时段的地点、离开时间进入分享文件。
    if (periods && !periods.has(period)) continue;
    // 日号来自原始行程，日期筛选和关键词过滤都不会改变时段键。
    lines.push("", `${labels[period]} · ${activityLines(session, day, period).join("\n")}`);
  }
  return lines.join("\n") + "\n";
}

/** 使用日期或日号生成文件名，不将用户填写的标题解释为路径。 */
export function dayDownload(session: AgentSession, day: DayPlan, date?: string) {
  return {
    download: `行程-${date ?? `第 ${day.day} 天`}.txt`,
    href: "data:text/plain;charset=utf-8," + encodeURIComponent(dayText(session, day, date)),
  };
}
