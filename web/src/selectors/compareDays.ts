import type { AgentSession } from "../types";
import { activityLines } from "./dayDownload";
import { bookingKinds } from "./reservationTiming";

/** 按第几天对齐备选方案。日期不同单独展示，不将整段旅行改期误报为每天内容变化。 */
function itineraryRows(session: AgentSession) {
  const snapshot = session.snapshots.at(-1);
  const dates = snapshot?.temporal_context?.date_range;
  const rows = new Map<string, string>();
  rows.set("出行日期", dates ? `${dates.start} 至 ${dates.end}` : "日期待定");
  for (const day of snapshot?.itinerary ?? []) {
    const prefix = `第 ${day.day} 天 · `;
    rows.set(prefix + "标题", day.title);
    const labels = {morning:"上午", afternoon:"下午", evening:"晚上"};
    for (const period of ["morning","afternoon","evening"] as const) {
      rows.set(prefix + labels[period], activityLines(session, day, period).join("\n"));
    }
  }
  return rows;
}

/** 同一天可能有多张票，按类型归组再按票面日期和时间排序，避免只因录入顺序不同而报差异。 */
function reservationRows(session: AgentSession) {
  const groups = new Map<string,string[]>();
  for (const booking of session.reservations ?? []) {
    const label = `第 ${booking.day} 天 · ${bookingKinds[booking.kind].name}`;
    const lines = groups.get(label) ?? [];
    const cutoff = booking.cancel_by ? `\n取消截止 ${booking.cancel_by.replace("T"," ")}` : "";
    lines.push(`${booking.date} ${booking.deadline.slice(0,5)} · ${booking.name} · 提前 ${booking.buffer_minutes} 分钟\n${booking.place.name}${cutoff}`);
    groups.set(label, lines);
  }
  return new Map(Array.from(groups, ([label, lines]) => [label, lines.sort().join("\n\n")]));
}

function differences(left: Map<string,string>, right: Map<string,string>, missing: string) {
  return [...new Set([...left.keys(), ...right.keys()])].flatMap(label => {
    const before = left.get(label);
    const after = right.get(label);
    return before === after ? [] : [{label, before:before ?? missing, after:after ?? missing}];
  });
}

/** 缺少某类预订并不表示缺少当天的日程。 */
export function compareDays(first: AgentSession, second: AgentSession) {
  return [
    ...differences(itineraryRows(first), itineraryRows(second), "无此日"),
    ...differences(reservationRows(first), reservationRows(second), "未记录"),
  ];
}
