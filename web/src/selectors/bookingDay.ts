import type { DateRange, DayPlan } from "../types";

/** 只按已确定的日期匹配，不把范围内缺少活动的日期默认归入第一天。 */
export function bookingDay(date: string, range: DateRange, days: Pick<DayPlan, "day">[]) {
  if (!date || date < range.start || date > range.end) return undefined;
  // 日期输入为 ISO 年月日，统一按 UTC 零点计算，跨月和夏令时均不影响自然日差。
  const offset = Date.parse(date) - Date.parse(range.start);
  const day = 1 + offset / 86_400_000;
  return days.find(item => item.day === day)?.day;
}
