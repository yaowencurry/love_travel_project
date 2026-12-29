import dayjs from "dayjs";
import { reversedDateRange, type DateRangeAnswer } from "../decisionMessage";
import type { RecentPlan } from "../types";

/** 前后三天内先比较请假天数，再优先最少改动。保留原半天边界，不推荐已过日期或已知冲突。 */
export function leaveSavingWindow(value:DateRangeAnswer, plans:RecentPlan[], today=dayjs().format("YYYY-MM-DD")) {
  const original = weekdayLeave(value);
  if (!original || !value.startDate) return;
  let best: {range:DateRangeAnswer; leave:number} | undefined;
  for (const delta of [1,-1,2,-2,3,-3]) {
    const start = dayjs(value.startDate).add(delta,"day").format("YYYY-MM-DD");
    if (start<today || start.length!==10) continue;
    const range = changeStart(value,start,true);
    const leave = weekdayLeave(range);
    if (range.endDate?.length===10 && leave!==null && leave<(best?.leave ?? original) && !overlappingTrips(range,plans).length) best={range,leave};
  }
  return best;
}

/** 以设备当地日期为准，周六当天也选择未来的完整周末。按日历加天可跨月和跨年。 */
export function nextWeekend(today = dayjs()): DateRangeAnswer {
  const saturday = today.add(6 - today.day() || 7, "day");
  return {
    startDate: saturday.format("YYYY-MM-DD"), startPeriod: "morning",
    endDate: saturday.add(1, "day").format("YYYY-MM-DD"), endPeriod: "afternoon",
  };
}

/** 按开始日扫描近期已完成的行程。跳至冲突末日之后，继续核对整个旅行区间是否足够长。 */
export function nextTripWindow(value: DateRangeAnswer, plans: RecentPlan[]) {
  if (!tripDuration(value)) return null;
  let candidate = value;
  const ranges = plans.flatMap(plan => plan.stage === "completed" && plan.date_range ? [plan.date_range] : [])
    .sort((left, right) => left.start.localeCompare(right.start));
  for (const range of ranges) {
    if (!candidate.startDate || !candidate.endDate || range.start > candidate.endDate) break;
    if (range.end < candidate.startDate || range.start > range.end) continue;
    const next = dayjs(range.end).add(1, "day").format("YYYY-MM-DD");
    candidate = changeStart(candidate, next, true);
    if (candidate.endDate?.length !== 10 || !tripDuration(candidate)) return null;
  }
  return candidate === value ? null : candidate;
}

/** 仅对照已完成方案的日历日交集，不依据半天标签推断具体时间冲突。 */
export function overlappingTrips(value: DateRangeAnswer, plans: RecentPlan[]) {
  const {startDate, endDate} = value;
  if (!startDate || !endDate || !tripDuration(value)) return [];
  return plans.flatMap(plan => {
    const range = plan.date_range;
    if (plan.stage !== "completed" || !range) return [];
    const first = range.start > startDate ? range.start : startDate;
    const last = range.end < endDate ? range.end : endDate;
    if (last < first) return [];
    return [{id:plan.id, title:plan.title, date:first === last ? first : `${first} 至 ${last}`}];
  });
}

/** 按旅行日历计算含首尾的天数。日期未选全或顺序无效时，仍交由确认卡原有校验提示。 */
export function tripDuration(value: DateRangeAnswer) {
  if (!value.startDate || !value.endDate || reversedDateRange(value)) return null;
  const days = dayjs(value.endDate).diff(dayjs(value.startDate), "day") + 1;
  return Number.isSafeInteger(days) && days > 0 ? days : null;
}

/** 双休制估算。整周直接折算五天，余下最多六天逐日核对，避免长跨度日期拖慢输入。 */
export function weekdayLeave(value?: DateRangeAnswer | null) {
  const days = value && tripDuration(value);
  if (!days || !value?.startDate) return null;
  const first = new Date(`${value.startDate}T00:00:00Z`).getUTCDay();
  if (!Number.isFinite(first)) return null;
  const weekday = (offset: number) => (first + offset) % 7 >= 1 && (first + offset) % 7 <= 5;
  let leave = Math.floor(days / 7) * 5;
  for (let offset = 0; offset < days % 7; offset++) {
    if (weekday(offset)) leave++;
  }
  // 只在工作日扣首尾的空闲半天。倒序时段已由 tripDuration 排除。
  if (weekday(0) && value.startPeriod === "afternoon") leave -= 0.5;
  if (weekday(days - 1) && value.endPeriod === "morning") leave -= 0.5;
  return leave;
}

/** 只平移两端日期，保留上午、下午等用户选项，不更改模型消息格式。 */
export function changeStart(value: DateRangeAnswer, startDate: string, keepDuration: boolean): DateRangeAnswer {
  const days = keepDuration && tripDuration(value);
  if (!days || !startDate) return {...value, startDate};
  const endDate = dayjs(startDate).add(days - 1, "day").format("YYYY-MM-DD");
  return {...value, startDate, endDate};
}
