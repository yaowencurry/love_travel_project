import type { RecentPlan } from "../types";

/** 最多只展开所选月。日期区间包含首尾，UTC 只用于日历推算，不改变行程所在地日期。 */
export function archiveMonth(month:string,plans:RecentPlan[]) {
  if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(month)) return [];
  const first=Date.parse(`${month}-01T00:00:00Z`);
  const days=[];
  for (let offset=0;offset<31;offset++) {
    const instant=new Date(first+offset*86400000);
    const date=instant.toISOString().slice(0,10);
    if (!date.startsWith(month)) break;
    days.push({date,weekday:(instant.getUTCDay()+6)%7,plans:plans.filter(({date_range:range})=>range && range.start<=date && range.end>=date)});
  }
  return days;
}

/** 将连续空白日合并，月末单独收尾，避免错过整月无计划的情况。 */
export function openRanges(days:ReturnType<typeof archiveMonth>,minimum:number) {
  const ranges=[];
  let length=0;
  for (let index=0;index<=days.length;index++) {
    if (index<days.length && !days[index].plans.length) {
      length++;
      continue;
    }
    if (length && length>=minimum) ranges.push(`${days[index-length].date} 至 ${days[index-1].date} · ${length} 天`);
    length=0;
  }
  return ranges;
}

/** 导出范围与外部归档筛选一致，日期待定的行程也保留；不带内部编号、摘要或对话。 */
export function planDirectory(plans:RecentPlan[]) {
  return plans.map(({title,date_range:range})=>`${range?`${range.start} 至 ${range.end}`:"日期待定"} · ${title}`).join("\n");
}
