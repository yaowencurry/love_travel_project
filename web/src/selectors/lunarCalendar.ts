import solarLunar from "solarlunar";
import dayjs, { type Dayjs } from "dayjs";

// 这里只标节日当天，不把农历日期当作放假、补班或票价规则。
// 日期键按月、日组成，公历和农历分开匹配，同一天可以有两个节日。
const solarFestivals = new Map([
  ["1-1", "元旦"], ["2-14", "情人节"], ["3-8", "妇女节"], ["4-1", "愚人节"],
  ["5-1", "劳动节"], ["5-4", "青年节"], ["6-1", "儿童节"], ["9-10", "教师节"],
  ["10-1", "国庆"], ["12-24", "平安夜"], ["12-25", "圣诞节"],
]);
const lunarFestivals = new Map([
  ["1-1", "春节"], ["1-15", "元宵"], ["2-2", "龙抬头"], ["5-5", "端午"],
  ["7-7", "七夕"], ["7-15", "中元"], ["8-15", "中秋"], ["9-9", "重阳"], ["12-8", "腊八"],
]);

/** 按本地日历年月日转换，避免先转 UTC 造成跨日。库的有效范围外回退到公历。 */
export function lunarCell(date: Dayjs) {
  const year = date.year(), month = date.month() + 1, day = date.date();
  if (year < 1900 || year > 2100 || (year === 1900 && month === 1 && day < 31)) return;
  const lunar = solarLunar.solar2lunar(year, month, day);
  if (!lunar || typeof lunar !== "object") return;
  // 闰月不重复过节。除夕可能是廿九或三十，检查次日是否正月初一。
  let traditional = lunar.isLeap ? undefined : lunarFestivals.get(`${lunar.lMonth}-${lunar.lDay}`);
  if (lunar.lMonth === 12 && lunar.lDay >= 29 && month <= 2) {
    const next = date.add(1, "day");
    const tomorrow = solarLunar.solar2lunar(next.year(), next.month() + 1, next.date());
    if (typeof tomorrow === "object" && tomorrow.lMonth === 1 && tomorrow.lDay === 1) traditional = "除夕";
  }
  const solar = solarFestivals.get(`${month}-${day}`);
  const term = lunar.term === "清明" || lunar.term === "冬至" ? lunar.term : undefined;
  const festivals = [traditional, solar, term].filter((name): name is string => !!name);
  const festival = festivals.join("·");
  // 普通初一显示月份，便于识别换月。春节单独保留“初一”，方便按过年习惯选出发日。
  const label = lunar.lDay === 1 && !traditional ? lunar.monthCn : lunar.dayCn;
  const full = [date.format("YYYY年M月D日"), "农历" + lunar.monthCn + lunar.dayCn, festival].filter(Boolean).join(" ");
  return {label, festivals, full};
}

/** 快捷日期和日历标注使用同一套农历数据，避免不同设备的 Intl 农历版本产生一天偏差。 */
export function firstOfLunarYear(year: number) {
  if (year < 1901 || year > 2100) return;
  const date = solarLunar.lunar2solar(year, 1, 1);
  if (typeof date === "object") return dayjs(new Date(year, date.cMonth - 1, date.cDay)).format("YYYY-MM-DD");
}
