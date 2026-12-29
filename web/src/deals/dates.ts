import type { Search } from "./types";

/** 表单日期是本地日历日。用 UTC 零点做差，夏令时变化不会让一晚变成 23 或 25 小时。 */
export function dateError(query: Search, today = new Date()): string {
  const { kind, start, end } = query;
  const localDay = Date.UTC(today.getFullYear(), today.getMonth(), today.getDate());
  const first = Date.parse(start);
  const label = kind === "hotel" ? "入住日期" : "出发日期";
  if (!Number.isFinite(first)) return "请选择" + label + "。";
  if (first < localDay) return label + "已过，请选择今天或之后的日期。";
  // 列车只查单程。航班不填截止日即查当天，连续七天包含首尾两个日期。
  if (kind === "train" || (kind === "flight" && !end)) return "";
  const last = Date.parse(end ?? "");
  if (!Number.isFinite(last))
    return kind === "hotel" ? "请选择离店日期。" : "请检查最晚出发日。";
  const days = (last - first) / 86_400_000;
  if (kind === "flight") {
    if (days < 0) return "最晚出发日不能早于出发日期。";
    return days > 6 ? "航班最多查连续 7 天，请缩短出发日期范围。" : "";
  }
  if (days < 1) return "离店日期必须晚于入住日期，请至少住 1 晚。";
  return days > 30 ? "单次最多查询 30 晚，请缩短入住时间。" : "";
}
