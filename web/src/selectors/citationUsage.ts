import type { AgentSession, DayPlan } from "../types";

const periods = { morning: "上午", afternoon: "下午", evening: "晚上" } as const;

/** 按原文链接、引句、引用位置分层去重，保留同一句在不同时段的不同用途。 */
export function citationUsage(days: DayPlan[], imported: AgentSession["imported_stops"]) {
  // 保留原时段键，不从本地化的标签反推编辑位置。全天引文无法定位某个时段。
  type Uses = Map<string, string | null>;
  const sources = new Map<string, Map<string, Uses>>();
  function add(url: string, quote: string, context: string, slot: string | null) {
    if (!url.startsWith("https://www.xiaohongshu.com/")) return;
    const quotes = sources.get(url) ?? new Map<string, Uses>();
    const uses = quotes.get(quote) ?? new Map<string, string | null>();
    uses.set(context, slot);
    quotes.set(quote, uses);
    sources.set(url, quotes);
  }
  for (const day of days) {
    const prefix = "第 " + day.day + " 天 · ";
    for (const citation of day.citations ?? []) {
      const period = citation.period;
      // 全天依据在任一时段修改后也需重新核对，口径与日程及离线导出一致。
      const revised = period ? day.revised_periods?.includes(period) : day.revised_periods?.length;
      add(citation.url, citation.quote, prefix + (period ? periods[period] : "全天") + (revised ? " · 调整前" : ""),
        period ? `${day.day}/${period}` : null);
    }
    for (const period of ["morning", "afternoon", "evening"] as const) {
      for (const stop of imported?.[day.day + "/" + period] ?? []) {
        add(stop.url, stop.quote, prefix + periods[period] + " · 追加地点", `${day.day}/${period}`);
      }
    }
  }
  return sources;
}
