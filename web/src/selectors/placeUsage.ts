import type { AgentSession } from "../types";

/** 只以稳定地点编号匹配。主地点和笔记地点都命中时合并为一个时段，不用同名猜测重复。 */
export function placeUsage(session: AgentSession, slot: string, poi?: string) {
  if (!poi) return null;
  const main = session.slot_places?.[slot]?.poi_id === poi;
  const added = session.imported_stops?.[slot]?.some(stop => stop.poi_id === poi);
  if (main && added) return "主地点和追加地点";
  return main ? "主地点" : added ? "追加地点" : null;
}
