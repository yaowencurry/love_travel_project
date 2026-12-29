import type { DayPlan, WeatherContext } from "./types";

/** 独立的天气版本只替换可移动活动，保持原归档可以随时对照。 */
export interface DepartureReport {
  status: "scheduled" | "paused" | "blocked" | "ended" | "ready" | "partial" | "unavailable";
  enabled: boolean;
  departure: string;
  checked_at?: string | null;
  next_check?: string | null;
  weather?: WeatherContext | null;
  revision: {
    itinerary: DayPlan[];
    changes: { day: number; city: string; period: string; before: string; after: string; reason: string }[];
    notices: string[];
  };
}

export type DepartureAction = "read" | "run" | "pause" | "resume";

/** 状态和改动数分开判断。不能把查不到天气说成天气良好。 */
export function reportTitle(report: DepartureReport) {
  const count = report.revision.changes.length;
  const changed = count ? `已调整 ${count} 个时段` : "保留原安排";
  switch (report.status) {
    case "blocked": return "按要求未联网";
    case "paused": return "未开启自动改排";
    case "scheduled": return "已安排自动复查";
    case "ended": return "已过出发时间";
    case "unavailable": return "未取得预报，保留原安排";
    case "partial": return "部分日期缺少预报，" + changed;
    default: return changed;
  }
}

/** 时间统一转成北京时间，和服务端调度基准一致。 */
export function localTime(value: string) {
  return new Date(value).toLocaleString("zh-CN", {
    timeZone:"Asia/Shanghai", month:"2-digit", day:"2-digit", hour:"2-digit", minute:"2-digit",
  });
}

/** 自动版提供独立的文本导出，原版导出中的预订、坐标、报价及来源不随时段错误迁移。 */
export function departureText(report: DepartureReport) {
  const lines = ["出发前天气版", ...report.revision.itinerary.flatMap(day => [
    `第${day.day}天 · ${day.title}`, "上午 " + day.morning, "下午 " + day.afternoon, "晚上 " + day.evening,
  ]), ...report.revision.notices, ...report.revision.changes.map(c => `第${c.day}天${c.period} · ${c.reason} · ${c.after}`)];
  if (report.weather?.source === "open_meteo") lines.push("预报说明 https://open-meteo.com/en/licence");
  return lines.join("\n");
}
